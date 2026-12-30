import { execFileSync, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs, { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { cp } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, it, vi } from 'vitest'
import { parse, stringify } from 'yaml'
import { ensureGlobalSkillLink, ensureInstallRoot, getDefaultInstallPaths, projectHostById } from '../../../scripts/lib/install.js'
import { composeProject } from '../../../scripts/lib/project-install.js'
import { resolveRoleInheritance } from '../../../scripts/lib/roles.js'
import { resolveToolPaths, syncToHosts, uninstallProject, verifyHosts } from '../../../scripts/lib/tool.js'
import { copyStagedAsset, rebuildVendorAssets } from '../../../scripts/lib/vendor-staging.js'
import * as vendorSync from '../../../scripts/lib/vendor-sync.js'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'
import { verifyGlobalAgentSkills, verifyHost, verifyInstalledRole } from '../../../scripts/lib/verify.js'
import { python, pythonIdentity, regressionName, regressionTimeout, runRegression } from './role-regressions.js'
import { external, stageShared } from './vendor-fixture.js'

const bundle = 'lite-workflow'
const flowSkill = 'requirement-flow'
const localSkills = readdirSync(fileURLToPath(new URL('../skills/', import.meta.url)), { withFileTypes: true })
  .filter(entry => entry.isDirectory())
  .map(entry => entry.name)
const checks = localSkills.filter(key => !['lite-workflow', 'lw-glossary', 'lw-rephrase', flowSkill, 'requirement-task'].includes(key))
const shared = ['split-tasks', 'create-verification-skill', 'review-architecture', 'retro']
const skills = [...localSkills, ...shared, 'compose-agents', ...Object.values(external).flatMap(group => Object.values(group).flat())].sort()
const tests = fileURLToPath(new URL('.', import.meta.url))
const bundleDirectory = path.resolve(tests, '..')
const repo = path.resolve(bundleDirectory, '../..')
const skill = path.join('.agents', 'skills', flowSkill)
const leadFiles = {
  'lw-lead.md': 'lw/lead.md',
  'flow.md': 'lw/flow.md',
  'workflows.md': 'lw/workflows.md',
  'parallel.md': 'lw/parallel.md',
}
const orcaGuide = readFileSync(path.join(bundleDirectory, 'ORCA.md'), 'utf8')
const orcaRoles = [...orcaGuide.matchAll(/^\| (LW [^|]+?) \| \[(lw-[a-z-]+)\]\(agents\/\2\.toml\)/gmu)]

function distributedSkill(file: string) {
  const original = readFileSync(file, 'utf8')
  expect(original).toContain('x-lw:')
  const [header, ...body] = original.slice(4).split('\n---\n')
  const meta = parse(header!)
  delete meta['x-lw']
  return `---\n${stringify(meta, { lineWidth: 0 })}---\n${body.join('\n---\n')}`
}

it('keeps the Orca team aligned with the local LW roles and review steps', () => {
  const names = ['LW 项目负责人', ...orcaRoles.map(match => match[1])]
  expect(names).toHaveLength(10)
  expect(new Set(names).size).toBe(names.length)
  expect(orcaRoles.map(match => `${match[2]}.toml`).sort()).toEqual(readdirSync(path.join(bundleDirectory, 'agents')).sort())
  const souls = [...orcaGuide.matchAll(/^```markdown\n([\s\S]*?)\n```$/gmu)].map(match => match[1]!)
  expect(souls).toHaveLength(2)
  const links = (text: string) => [...text.matchAll(/\]\(([^)]+)\)/gu)].map(match => match[1])
  expect(links(souls[0]!)).toEqual(['lw/lead.md', 'lw/handoff.md', 'lw/flow.md', 'lw/workflows.md', 'lw/parallel.md'])
  expect(links(souls[1]!)).toEqual(['lw/role.md', 'lw/handoff.md'])
  // Both decisions must be visible before the bot chooses which reference to open.
  expect(souls[0]).toMatch(/找人.*评估方案.*分析问题.*主动点名/u)
  expect(souls[0]).toMatch(/追问.*关键条件.*重新点名/u)
  expect(souls[0]).not.toContain('咨询直接答')
  expect(souls[1]).toMatch(/负责人点名.*交接规则.*公开讨论.*交回负责人/u)
  expect(souls[1]).toContain('skills/<技能名>/SKILL.md')
  for (const soul of souls) {
    expect(soul).toContain('全新独立会话')
    expect(soul).not.toMatch(/@LW |orca orchestration|本版角色职责|report\.tdd|，使用 `/u)
  }
  const templates = [...orcaGuide.matchAll(/^```text\n([\s\S]*?)\n```$/gmu)].map(match => match[1]!)
  expect(templates).toHaveLength(3)
  const [dispatch, work, group] = templates
  const reference = (file: string) => readFileSync(path.join(bundleDirectory, 'skills/lite-workflow/references', file), 'utf8')
  const lead = reference('lw-lead.md')
  const flow = reference('flow.md')
  const titles = new Map([...flow.matchAll(/(\p{Script=Han}+)（`(lw-[a-z-]+)`）/gu)].map(([, title, slug]) => [slug, title]))
  for (const [, name, slug] of orcaRoles)
    expect(titles.get(slug)).toContain(name.slice('LW '.length))
  // Orca treats a job title with an extra suffix as plain text, so nobody receives the handoff.
  const mentions = (text: string) => [...new Set([...text.matchAll(/@(LW [\p{L}\p{N}-]+)/gu)].map(match => match[1]))].sort()
  expect(mentions(dispatch!)).toEqual(names.slice(1).sort())
  expect(dispatch).toContain('代码审核员 → @LW 代码审核')
  const [discussion, formalAndResults] = dispatch!.split('## 正式委派')
  const [formal, results] = formalAndResults!.split('## 收回执')
  expect(lead).toMatch(/评估技术方案请架构师.*需求审核.*已有实现或联调证据.*代码审核/u)
  expect(lead).toMatch(/容量变化.*架构师.*开发工程师.*并发.*沙箱/u)
  expect(orcaGuide).toMatch(/首轮核对架构师和需求审核.*第二轮核对架构师和开发工程师/u)
  expect(flow).toMatch(/架构师.*交稿.*全新架构师.*只读评审/u)
  expect(discussion).toContain('不用后台任务代替群成员发言')
  expect(discussion).not.toContain('orchestration send')
  expect(formal).toContain('全新隔离会话')
  expect(formal).toMatch(/确认未创建.*实际执行者.*职责来源.*实际读取的 Skill.*待审/u)
  expect(results).toMatch(/未收齐.*不重复点名.*收齐后汇总/u)
  expect(mentions(group!)).toEqual(['LW 项目负责人'])
  for (const step of ['复述一次', '等待本人答复', '独立只读评审', '交付即停', 'grilling', '"tdd":true', '单端', '独立复测'])
    expect(flow).toContain(step)
  expect(work).toContain('本版角色职责')
  expect(group).toContain('最终答复')
  expect(group).toContain('消息 ID')
  expect(group).toContain('不签发正式审核结论')
  for (const text of [...souls, ...templates, lead, flow])
    expect(text).not.toMatch(/\.(?:agents|codex|claude)\/skills\/|\.local\/share\/airules\//u)
})

function mockVendorCheckout(upstream: string) {
  return vi.spyOn(vendorSync, 'ensureVendorRepo').mockImplementation((scratch, vendor) => {
    const clone = path.join(scratch, vendor.cloneDir)
    cpSync(path.join(upstream, vendor.cloneDir), clone, { recursive: true, filter: () => true })
    return clone
  })
}

async function stageProject(upstream: string, manifest: Awaited<ReturnType<typeof loadVendorManifest>>) {
  await stageShared(upstream, manifest)
  const source = path.join(upstream, manifest.vendors['requirement-flow-role'].cloneDir, 'bundles', bundle)
  for (const name of ['role.yaml', 'skills', 'agents', 'commands', 'authoring/external', 'scripts/compose.mjs'])
    await cp(path.join(bundleDirectory, name), path.join(source, name), { recursive: true })
  return source
}

// These fixtures simulate a pre-project installation for reading existing
// roles. The current bootstrap must never enter the user-level installer.
function legacyFixture(checkout: string, manifest: Awaited<ReturnType<typeof loadVendorManifest>>) {
  const file = path.join(checkout, 'role.yaml')
  const legacy = parse(readFileSync(file, 'utf8'))
  delete legacy.installation.project
  writeFileSync(file, stringify(legacy))
  delete manifest.project
}

function snapshot(root: string): Record<string, string> {
  const files: Record<string, string> = {}
  function walk(directory: string) {
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
      const target = path.join(directory, entry.name)
      if (entry.isDirectory())
        walk(target)
      else
        files[path.relative(root, target)] = readFileSync(target).toString('base64')
    }
  }
  walk(root)
  return files
}

it.concurrent('loads roles from the projected --home even when the default bundle has another version', async () => {
  const sandbox = realpathSync(mkdtempSync(path.join(os.tmpdir(), 'airules-lw-home-')))
  try {
    const userHome = path.join(sandbox, 'user')
    const { moluoHome: homeDir, manifestPath } = resolveToolPaths(repo, path.join(sandbox, '自定义 home'), userHome, bundle)
    const manifest = await loadVendorManifest(manifestPath)
    await stageShared(homeDir, manifest)
    const checkout = path.join(homeDir, manifest.vendors['requirement-flow-role'].cloneDir, 'bundles', bundle)
    // Prepare the checkout independently of the synchronous installer. Native
    // recursive cpSync on Windows with Node 22 can corrupt a Chinese path.
    for (const name of ['role.yaml', 'skills', 'agents', 'commands'])
      await cp(path.join(bundleDirectory, name), path.join(checkout, name), { recursive: true })
    legacyFixture(checkout, manifest)
    const review = path.join('skills', 'backend-review', 'SKILL.md')
    const original = readFileSync(path.join(bundleDirectory, review))
    expect(readFileSync(path.join(checkout, review))).toEqual(original)
    const install = () => rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })
    await install()
    expect(readFileSync(path.join(homeDir, 'vendor', review), 'utf8')).toBe(distributedSkill(path.join(bundleDirectory, review)))
    expect(readFileSync(path.join(homeDir, 'vendor/skills/review-architecture/SKILL.md'), 'utf8')).not.toContain('x-lw:')
    const paths = { ...getDefaultInstallPaths(userHome), moluoHome: homeDir }
    ensureInstallRoot(paths)
    ensureGlobalSkillLink(paths)
    const py = python()
    // Exercise the pinned path even in standalone Vitest runs. A broken pin
    // must never select another Python via PATH or the Windows launcher.
    const [executable, version] = JSON.parse(execFileSync(py.command, [...py.prefix, '-B', '-c', pythonIdentity], { encoding: 'utf8' }))
    const binding = { RF_COMPAT_PYTHON: executable, RF_COMPAT_PYTHON_VERSION: version }
    expect(python(binding)).toEqual({ command: executable, prefix: [] })
    expect(() => python({ ...binding, RF_COMPAT_PYTHON: 'python3' })).toThrow(/absolute Python path/u)
    expect(() => python({ ...binding, RF_COMPAT_PYTHON: path.join(sandbox, 'missing.exe') })).toThrow(/Cannot run matrix Python/u)
    expect(() => python({ ...binding, RF_COMPAT_PYTHON_VERSION: '3.999' })).toThrow(/Expected matrix Python/u)
    const role = path.join(homeDir, 'roles', bundle, 'agents', 'lw-pm.toml')
    const entry = path.join(userHome, '.agents', 'skills', bundle, 'scripts', 'role.py')
    const resolve = () => spawnSync(py.command, [...py.prefix, '-B', entry, '--project', sandbox, '--request', 'R1', '--version', 'v1', 'lw-pm'], {
      encoding: 'utf8',
      env: { ...process.env, HOME: userHome, USERPROFILE: userHome, PYTHONUTF8: '1' },
    })
    const expected = { source: role, role_toml: readFileSync(role, 'utf8'), request: 'R1', version: 'v1' }
    const first = resolve()
    expect(first.status, first.stderr).toBe(0)
    expect(JSON.parse(first.stdout)).toMatchObject(expected)
    // A fresh checkout must be byte-identical across hosts. For a previous
    // Windows copy the instructions still use LF, but its digest binds the
    // actual installed bytes, not a normalized substitute.
    expect(expected.role_toml).not.toContain('\r')
    const windowsCopy = expected.role_toml.replaceAll('\n', '\r\n')
    writeFileSync(role, windowsCopy)
    const legacy = resolve()
    expect(legacy.status, legacy.stderr).toBe(0)
    expect(JSON.parse(legacy.stdout)).toMatchObject({
      ...expected,
      sha256: createHash('sha256').update(windowsCopy).digest('hex'),
    })
    writeFileSync(role, expected.role_toml)
    const other = path.join(userHome, '.moluoxixi', 'roles', bundle)
    await cp(path.join(homeDir, 'roles', bundle), other, { recursive: true })
    const otherManifest = path.join(other, 'role.yaml')
    writeFileSync(otherManifest, stringify({ ...parse(readFileSync(otherManifest, 'utf8')), role_version: '0.17.0' }))
    writeFileSync(path.join(other, 'agents', 'lw-pm.toml'), expected.role_toml.replace('description = "', 'description = "older '))
    expect(JSON.parse(resolve().stdout)).toMatchObject(expected)
    appendFileSync(path.join(homeDir, 'roles', bundle, 'skills', bundle, 'SKILL.md'), '\nchanged\n')
    const mismatch = resolve()
    expect(mismatch.status).toBe(2)
    expect(mismatch.stderr).toContain('套装版本不一致')
    await install()
    expect(JSON.parse(resolve().stdout)).toMatchObject(expected)
    expect(readFileSync(path.join(homeDir, 'vendor', review), 'utf8')).toBe(distributedSkill(path.join(bundleDirectory, review)))
  }
  finally {
    rmSync(sandbox, { recursive: true, force: true })
  }
}, 60_000)

it.concurrent('checks compatibility of legacy projections for the LW entry and Codex skills without changing project documentation or instructions', async () => {
  const sandbox = mkdtempSync(path.join(os.tmpdir(), 'airules-flow-role-'))
  try {
    const userHome = path.join(sandbox, 'user')
    const homeDir = path.join(userHome, '.moluoxixi')
    mkdirSync(path.join(userHome, '.codex'), { recursive: true })
    const projects = ['first project', '第二项目'].map(name => path.join(sandbox, name))
    for (const project of projects) {
      mkdirSync(path.join(project, 'docs', 'business'), { recursive: true })
      mkdirSync(path.join(project, 'docs', 'changes'), { recursive: true })
      writeFileSync(path.join(project, 'AGENTS.md'), '# Existing project rules\n')
      writeFileSync(path.join(project, 'docs', 'business', 'index.md'), '# Current business\n')
      writeFileSync(path.join(project, 'docs', 'changes', 'check.md'), '# Proposed change\nVerification pending.\n')
    }
    const before = projects.map(snapshot)
    const roles = await resolveRoleInheritance(repo, bundle)
    expect(roles.map(item => item.role)).toEqual([bundle])
    const manifestPath = roles[0].manifestPath
    const manifest = await loadVendorManifest(manifestPath)
    expect(manifest.hosts).toEqual(['codex', 'claude'])
    expect(manifest.packages).toEqual([])
    expect(Object.keys(manifest.vendors)).toEqual(['requirement-flow-role', ...Object.keys(external)])
    await stageShared(homeDir, manifest)
    expect(Object.values(manifest.vendors).every(vendor => vendor.setup === undefined)).toBe(true)
    const vendor = manifest.vendors['requirement-flow-role']
    const checkout = path.join(homeDir, vendor.cloneDir, 'bundles', bundle)
    mkdirSync(path.dirname(checkout), { recursive: true })
    for (const name of ['role.yaml', 'skills', 'agents', 'commands'])
      await cp(path.join(bundleDirectory, name), path.join(checkout, name), { recursive: true })
    legacyFixture(checkout, manifest)
    const installPaths = { ...getDefaultInstallPaths(userHome), moluoHome: homeDir }
    async function projectRole() {
      const inventory = await rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })
      expect(inventory.skills).toEqual(skills)
      expect(inventory.commands).toEqual(['lw-evolution', 'lw-experience'])
      expect(manifest.optionalSetup).toBeUndefined()
      // LW supplies project-scoped definitions. Installing the bundle must not
      // register them as global Codex roles or drop them on refresh.
      const agents = path.join(homeDir, 'roles', bundle, 'agents')
      expect(snapshot(agents)).toEqual(snapshot(path.join(checkout, 'agents')))
      expect(readdirSync(agents).sort()).toEqual([
        'lw-architect.toml',
        'lw-bugfix.toml',
        'lw-code-reviewer.toml',
        'lw-developer.toml',
        'lw-pm-review.toml',
        'lw-pm.toml',
        'lw-test-designer.toml',
        'lw-tester.toml',
        'lw-ui.toml',
      ])
      ensureInstallRoot(installPaths)
      ensureGlobalSkillLink(installPaths)
      expect(await verifyGlobalAgentSkills(homeDir, userHome)).toBe(true)
      expect(projectHostById('codex', userHome, homeDir, bundle).success).toBe(true)
      expect(await verifyHost('codex', homeDir, userHome, bundle)).toBe(true)
      expect(existsSync(path.join(userHome, '.codex', 'agents'))).toBe(false)
    }
    await projectRole()
    expect(readdirSync(path.join(userHome, '.agents', 'skills')).sort()).toEqual(skills)
    for (const name of checks) {
      const metadata = path.join(userHome, '.agents', 'skills', name, 'agents', 'openai.yaml')
      expect(parse(readFileSync(metadata, 'utf8')).policy.allow_implicit_invocation).toBe(false)
    }
    const command = path.join(userHome, '.codex', 'skills', 'lw-experience')
    expect(parse(readFileSync(path.join(command, 'agents', 'openai.yaml'), 'utf8')).policy.allow_implicit_invocation).toBe(false)
    expect(readFileSync(path.join(command, 'SKILL.md'), 'utf8')).toContain('description:')
    const entry = path.join(userHome, '.agents', 'skills', bundle)
    const entrySource = path.join(checkout, 'skills', bundle)
    expect(snapshot(entry)).toEqual(snapshot(entrySource))
    const py = python()
    function resolveAgent(name: string, project = projects[0]) {
      return JSON.parse(execFileSync(py.command, [
        ...py.prefix,
        '-B',
        path.join(entry, 'scripts', 'role.py'),
        '--project',
        project,
        name,
      ], { encoding: 'utf8', env: { ...process.env, HOME: userHome, USERPROFILE: userHome, PYTHONUTF8: '1' } }))
    }
    // Use the actual installation layout for role lookup, including the host's
    // flattened skill copy. No user-level or project-level agent is required.
    const source = path.join(homeDir, 'roles', bundle)
    const ownership = (...args: string[]) => spawnSync(py.command, [
      ...py.prefix,
      '-B',
      path.join(entry, 'scripts', 'role.py'),
      '--project',
      projects[0],
      '--ownership',
      ...args,
    ], { encoding: 'utf8', env: { ...process.env, HOME: userHome, USERPROFILE: userHome, PYTHONUTF8: '1' } })
    const first = ownership('lw-pm')
    expect(first.status, first.stderr).toBe(0)
    expect(JSON.parse(first.stdout).assignment).toMatchObject({
      stage: 'ownership',
      choices: ['补充已有需求', '新建需求', '独立任务'],
    })
    expect(ownership('lw-developer').status).toBe(2)
    expect(ownership('lw-pm', '--request', 'R1', '--version', 'v1').status).toBe(2)
    expect(resolveAgent('lw-pm')).not.toHaveProperty('assignment')
    for (const filename of readdirSync(path.join(source, 'agents'))) {
      const name = filename.slice(0, -5)
      expect(resolveAgent(name)).toMatchObject({
        name,
        project_file_matches: false,
        role_toml: readFileSync(path.join(source, 'agents', filename), 'utf8'),
      })
    }
    const native = path.join(sandbox, 'trusted')
    const agents = path.join(native, '.codex', 'agents')
    cpSync(path.join(source, 'agents'), agents, { recursive: true })
    expect(resolveAgent('lw-pm', native)).toMatchObject({
      project_file_matches: true,
      role_toml: readFileSync(path.join(source, 'agents', 'lw-pm.toml'), 'utf8'),
    })
    writeFileSync(path.join(agents, 'lw-pm.toml'), 'name = "lw-pm"\n')
    expect(resolveAgent('lw-pm', native)).toMatchObject({
      project_file_matches: false,
      role_toml: readFileSync(path.join(source, 'agents', 'lw-pm.toml'), 'utf8'),
    })
    const taskSkill = path.join('skills', 'requirement-task')
    expect(snapshot(path.join(userHome, '.agents', taskSkill))).toEqual(snapshot(path.join(checkout, taskSkill)))
    const assets = [
      'SKILL.md',
      path.join('scripts', 'evidence.py'),
      ...['atlas.py', 'atlas_assertion.py', 'atlas_facts.py', 'atlas_sources.py', 'cli_output.py', 'codex_host.py', 'dispatch.py', 'intent.py', 'lifecycle.py', 'ponytail_source.py', 'project.py', 'project_view.py', 'solutions.py', 'feature_scan.py', 'task_dispatch.py', 'verification.py'].map(name => path.join('scripts', name)),
      path.join('scripts', 'panorama.py'),
      path.join('scripts', 'panorama.html'),
      path.join('scripts', 'ponytail.py'),
      path.join('assets', 'ponytail.json'),
      path.join('scripts', 'reader.py'),
      path.join('scripts', 'workflow_conflicts.py'),
      path.join('scripts', 'worktrees.py'),
      path.join('reader', 'index.html'),
      path.join('reader', 'atlas.html'),
      path.join('reader', 'metadata.mjs'),
      ...['ink-landscape-light.jpg', 'ink-landscape-dark.jpg'].map(name => path.join('reader', 'assets', name)),
      ...['atlas.js', 'atlas.css', 'reader.js', 'reader.css', 'search.js', 'vendor/marked.umd.js', 'vendor/purify.min.js', 'vendor/mermaid.tiny.js', 'vendor/minisearch.umd.js', 'vendor/parse5.cjs'].map(name => path.join('reader', 'assets', name)),
      ...['atlas', 'ponytail', 'project', 'solutions', 'business', 'work', 'verification', 'reader', 'workflow-conflicts'].map(name => path.join('references', `${name}.md`)),
    ]
    for (const relative of assets) {
      expect(readFileSync(path.join(userHome, skill, relative))).toEqual(readFileSync(path.join(checkout, 'skills', flowSkill, relative)))
    }
    const runtimeFiles = assets.filter(name => name !== 'SKILL.md').map(name => name.split(path.sep).join('/'))
    expect(new Set(manifest.requiredSkillFiles?.[flowSkill])).toEqual(new Set(runtimeFiles))

    const upstreamManifest = path.join(checkout, 'role.yaml')
    const originalManifest = readFileSync(upstreamManifest)
    const upstream = parse(originalManifest.toString())
    // An older source cannot drop requirements declared by the locally installed bootstrap.
    delete upstream.installation.distribution.required_skill_files
    writeFileSync(upstreamManifest, stringify(upstream))
    for (const name of ['scripts/project.py', 'scripts/solutions.py', 'scripts/verification.py', 'references/solutions.md', 'scripts/cli_output.py', 'scripts/panorama.html', 'reader/assets/vendor/parse5.cjs']) {
      const entry = path.join(checkout, 'skills', flowSkill, name)
      const original = readFileSync(entry)
      rmSync(entry)
      await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow(name)
      expect(() => verifyInstalledRole(manifest, homeDir, userHome, bundle)).toThrow(name)
      expect(readFileSync(path.join(userHome, skill, name))).toEqual(original)
      writeFileSync(entry, original)
    }
    // A newer source may introduce a required runtime asset before the local bootstrap lists it.
    upstream.installation.distribution.required_skill_files = { [flowSkill]: ['scripts/future.py'] }
    writeFileSync(upstreamManifest, stringify(upstream))
    await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow('scripts/future.py')
    expect(() => verifyInstalledRole(manifest, homeDir, userHome, bundle)).toThrow('scripts/future.py')
    writeFileSync(upstreamManifest, originalManifest)

    for (const name of localSkills) {
      const entry = path.join(checkout, 'skills', name, 'SKILL.md')
      const original = readFileSync(entry)
      rmSync(entry)
      await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow(/SKILL.md/u)
      expect(() => verifyInstalledRole(manifest, homeDir, userHome, bundle)).toThrow(/SKILL.md/u)
      writeFileSync(entry, original)
    }

    const tdd = path.join(homeDir, manifest.vendors.mattpocock.cloneDir, 'skills/engineering/tdd')
    for (const file of ['tests.md', 'mocking.md']) {
      rmSync(path.join(tdd, file))
      await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow(file)
      expect(readFileSync(path.join(userHome, '.agents/skills/tdd', file), 'utf8')).toBe(file)
      writeFileSync(path.join(tdd, file), file)
    }

    // Losing a manual entry's policy or a shared helper must not replace a healthy installation.
    for (const name of shared) {
      const root = path.join(homeDir, vendor.cloneDir, 'capabilities/workflow-tools/skills')
      const asset = path.join(name, 'agents', 'openai.yaml')
      const upstream = path.join(root, asset)
      const original = readFileSync(upstream)
      rmSync(upstream)
      await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow('openai.yaml')
      expect(readFileSync(path.join(userHome, '.agents/skills', asset))).toEqual(original)
      writeFileSync(upstream, original)
    }

    const changed = path.join(checkout, 'skills', flowSkill, 'SKILL.md')
    appendFileSync(changed, '\nUpdated guidance for the projection test.\n')
    appendFileSync(path.join(entrySource, 'SKILL.md'), '\nUpdated LW entry.\n')
    await projectRole()
    await projectRole()
    expect(readFileSync(path.join(userHome, skill, 'SKILL.md'))).toEqual(readFileSync(changed))
    expect(snapshot(entry)).toEqual(snapshot(entrySource))
    for (const [index, project] of projects.entries()) {
      expect(snapshot(project)).toEqual(before[index])
      expect(readdirSync(project).sort()).toEqual(['AGENTS.md', 'docs'])
    }
    expect(existsSync(path.join(userHome, '.requirements'))).toBe(false)
  }
  finally {
    rmSync(sandbox, { recursive: true, force: true })
  }
}, 60_000)

// Keep the two temporary projections alongside the small, isolated suites.
// On Windows the two readers compete for filesystem and process resources.
it.concurrent.each(['test_codex_host.py', 'test_evidence.py', 'test_panorama.py', 'test_ponytail.py', 'test_lw_connect.py'])(regressionName, runRegression, regressionTimeout)
it.sequential.each(['test_second_projects.py', 'test_workflow_conflicts.py'])(regressionName, runRegression, regressionTimeout)

it('keeps the current project separate from the legacy user installer', async () => {
  const sandbox = mkdtempSync(path.join(os.tmpdir(), 'lw-scope-'))
  try {
    const options = {
      repoRoot: repo,
      home: path.join(sandbox, 'global'),
      userHome: path.join(sandbox, 'user'),
      role: bundle,
      host: 'codex',
      skipVendors: true,
      verify: true,
    }
    await expect(syncToHosts(options)).rejects.toThrow(/--skip-vendors/u)
    await expect(verifyHosts(options)).rejects.toThrow(/Missing project installation/u)
    await expect(uninstallProject(options)).rejects.toThrow(/Missing project installation/u)
    const manifestPath = path.join(bundleDirectory, 'role.yaml')
    const manifest = await loadVendorManifest(manifestPath)
    await expect(rebuildVendorAssets({ homeDir: options.home, role: bundle, manifestPath, manifest })).rejects.toThrow(/--project/u)
    expect(() => verifyInstalledRole(manifest, options.home, options.userHome, bundle)).toThrow(/--project/u)
    expect(readdirSync(sandbox)).toEqual([])
  }
  finally {
    rmSync(sandbox, { recursive: true, force: true })
  }
})

it('plans and verifies Orca from the same project references without calling a live bot', async ({ skip }) => {
  const py = python()
  const [, version] = JSON.parse(execFileSync(py.command, [...py.prefix, '-B', '-c', pythonIdentity], { encoding: 'utf8' }))
  if (Number(version.split('.')[1]) < 11)
    skip('The Orca installer requires Python 3.11 or later')
  const stage = realpathSync(mkdtempSync(path.join(os.tmpdir(), 'lw-orca-')))
  const project = path.join(stage, 'default')
  const userHome = path.join(stage, 'user')
  const upstream = path.join(stage, 'remote')
  const remote = mockVendorCheckout(upstream)
  try {
    const manifest = await loadVendorManifest(path.join(bundleDirectory, 'role.yaml'))
    await stageProject(upstream, manifest)
    mkdirSync(project)
    await syncToHosts({ repoRoot: repo, home: path.join(stage, 'airules'), userHome, host: 'codex', role: bundle, project, skipVendors: false, verify: true })

    const home = (id: string) => path.join(userHome, '.orca/bots', id)
    const bots = [['LW 项目负责人', 'lead'], ...orcaRoles.map(([, name, slug]) => [name, slug])]
      .map(([name, id]) => ({ id, name, agent: 'codex', paused: false }))
    for (const bot of bots) {
      const root = home(bot.id)
      mkdirSync(path.join(root, '.agents'), { recursive: true })
      mkdirSync(path.join(root, 'skills'))
      try {
        symlinkSync(path.join(root, 'skills'), path.join(root, '.agents/skills'), 'junction')
      }
      catch (error) {
        if (['EPERM', 'ENOSYS', 'ENOTSUP'].includes((error as NodeJS.ErrnoException).code ?? ''))
          skip('The Orca skill layout requires directory links')
        throw error
      }
      writeFileSync(path.join(root, 'bot.json'), JSON.stringify(bot))
    }
    // Execute the actual appendix, replacing only its read-only roster call.
    const script = path.join(stage, 'orca.py')
    writeFileSync(script, /^```python\n([\s\S]*?)\n```$/mu.exec(orcaGuide)![1]!)
    const runner = `import runpy, sys
from unittest.mock import patch
with patch("subprocess.Popen", side_effect=AssertionError("unexpected process")), patch("subprocess.check_output", return_value=sys.stdin.buffer.read()) as roster:
    runpy.run_path(sys.argv.pop(1), run_name="__main__")
    roster.assert_called_once_with(["orca", "bot", "list", "--environment", "local", "--json"])`
    const run = (mode: string) => spawnSync(py.command, [...py.prefix, '-B', '-c', runner, script, mode], {
      cwd: bundleDirectory,
      env: { ...process.env, HOME: userHome, USERPROFILE: userHome, PYTHONUTF8: '1', LW_STAGE: stage, LW_PROJECT: project },
      input: JSON.stringify({ result: { bots } }),
      encoding: 'utf8',
    })
    const receipt = path.join(project, '.airules/lite-workflow.json')
    const bytes = readFileSync(receipt)
    const state = JSON.parse(bytes.toString())
    writeFileSync(receipt, JSON.stringify({ ...state, version: '0.0.0' }))
    expect(run('--plan')).toMatchObject({ status: 1, stderr: expect.stringContaining('套装或默认配置不符') })
    // A valid project digest alone cannot prove that the local guide and installed bundle agree.
    const key = '.agents/skills/lite-workflow/references/lw-lead.md'
    const lead = path.join(project, key)
    const originalLead = readFileSync(lead)
    appendFileSync(lead, '\nother revision')
    state.files[key] = createHash('sha256').update(readFileSync(lead)).digest('hex')
    writeFileSync(receipt, JSON.stringify(state))
    expect(run('--plan')).toMatchObject({ status: 1, stderr: expect.stringContaining('负责人文件与本地套装不符') })
    expect(existsSync(path.join(stage, 'plan'))).toBe(false)
    writeFileSync(lead, originalLead)
    writeFileSync(receipt, bytes)
    const plan = run('--plan')
    expect(plan.status, plan.stderr).toBe(0)
    for (const { id } of bots) {
      const folder = path.join(stage, 'plan', id)
      const body = readFileSync(path.join(folder, 'body.md'), 'utf8')
      writeFileSync(path.join(home(id), 'SOUL.md'), `# ${id}\n\n${body}\n`)
      for (const file of readdirSync(folder).filter(file => file !== 'body.md'))
        cpSync(path.join(folder, file), path.join(home(id), file), { recursive: true })
      if (id !== 'lead')
        expect(readdirSync(path.join(home(id), 'lw')).sort()).toEqual(['handoff.md', 'role.md'])
    }
    const checked = run('--check')
    expect(checked.status, checked.stderr).toBe(0)
    const record = JSON.parse(readFileSync(path.join(home('lead'), '.lw-orca.json'), 'utf8'))
    expect(record.files).toEqual({})
    for (const [source, target] of Object.entries(leadFiles)) {
      const installed = path.join(project, '.agents/skills/lite-workflow/references', source)
      const original = readFileSync(installed)
      const copy = path.join(home('lead'), target)
      expect(readFileSync(copy)).toEqual(original)
      expect(record.references[target]).toBe(createHash('sha256').update(original).digest('hex'))
      appendFileSync(copy, '\nchanged')
      expect(run('--check')).toMatchObject({ status: 1, stderr: expect.stringContaining(target) })
      writeFileSync(copy, original)
      appendFileSync(installed, '\nchanged')
      expect(run('--check')).toMatchObject({ status: 1, stderr: expect.stringContaining(`文件与安装清单不符 .agents/skills/lite-workflow/references/${source}`) })
      writeFileSync(installed, original)
    }
  }
  finally {
    remote.mockRestore()
    rmSync(stage, { recursive: true, force: true })
  }
}, 60_000)

// Reader runs in its own Python process and does not see this install's vendor mock.
it.concurrent.each(['test_reader.py'])(regressionName, runRegression, regressionTimeout)
it.concurrent('installs all LW assets per project and binds each role to that installation', async () => {
  const sandbox = realpathSync(mkdtempSync(path.join(os.tmpdir(), 'lw-project-')))
  const userHome = path.join(sandbox, 'user')
  const home = path.join(userHome, '.moluoxixi')
  const upstream = path.join(sandbox, 'remote')
  // Exercise both adapters and repeat updates under a non-ASCII Windows path.
  const [first, second] = ['第一项目 demo', 'second project'].map(name => path.join(sandbox, name))
  const options = { repoRoot: repo, home, userHome, host: 'codex', role: bundle, project: first, skipVendors: false, verify: true }
  const fetch = mockVendorCheckout(upstream)
  try {
    const manifest = await loadVendorManifest(path.join(bundleDirectory, 'role.yaml'))
    expect(Object.keys(manifest.requiredSkillFiles!).sort()).toEqual(skills)
    const installedSkills = [...skills, ...Object.values(manifest.common!.hindsight.spec.groups).flat()].sort()
    expect(installedSkills).toHaveLength(45)
    expect(manifest.project?.commands).toEqual(['lw-evolution', 'lw-experience'])
    expect(manifest.optionalSetup).toBeUndefined()
    const source = await stageProject(upstream, manifest)

    mkdirSync(path.join(userHome, '.agents/skills/grilling'), { recursive: true })
    writeFileSync(path.join(userHome, '.agents/skills/grilling/SKILL.md'), 'another bundle')
    const userBefore = snapshot(userHome)
    for (const project of [first, second]) {
      mkdirSync(path.join(project, '.codex'), { recursive: true })
      mkdirSync(path.join(project, '.requirements'))
      writeFileSync(path.join(project, '.requirements/tasks.json'), '[]')
      writeFileSync(path.join(project, '.codex/config.toml'), '# keep')
      writeFileSync(path.join(project, 'AGENTS.md'), '# rules')
    }
    const before = snapshot(first)
    for (const project of [first, second]) {
      const result = await syncToHosts({ ...options, project })
      expect(result.project).toBe(project)
      expect(await verifyHosts({ ...options, project })).toEqual(['codex'])
      expect(readdirSync(path.join(project, '.agents/skills')).sort()).toEqual([...installedSkills, 'lw-evolution', 'lw-experience'].sort())
      for (const name of manifest.project!.agents) {
        const template = readFileSync(path.join(source, 'agents', `${name}.toml`), 'utf8')
        const rendered = readFileSync(path.join(project, '.codex/agents', `${name}.toml`), 'utf8')
        expect(template).not.toContain('，使用 `')
        expect(rendered.startsWith(template.slice(0, -4))).toBe(true)
        expect(rendered).toContain('，使用 `')
      }
      for (const name of ['lw-evolution', 'lw-experience', 'reframe', 'sharpen']) {
        const policy = path.join(project, '.agents/skills', name, 'agents/openai.yaml')
        expect(parse(readFileSync(policy, 'utf8')).policy.allow_implicit_invocation).toBe(false)
      }
      const flowPolicy = 'skills/requirement-flow/agents/openai.yaml'
      expect(readFileSync(path.join(project, '.agents', flowPolicy))).toEqual(readFileSync(path.join(source, flowPolicy)))
      expect(readFileSync(path.join(project, '.agents/skills/tdd/agents/openai.yaml'), 'utf8')).toBe('interface: {}\n')
      expect(existsSync(path.join(project, '.codex/skills'))).toBe(false)
      expect(readdirSync(path.join(project, '.airules')).sort()).toEqual(['.gitignore', 'bundles', 'common', 'common.json', 'config.yaml', 'lite-workflow.json', 'lite-workflow.runtime', 'shared'])
      expect(snapshot(userHome)).toEqual(userBefore)
    }

    const py = python()
    const invoke = (project: string, name: string, installed = project) => spawnSync(py.command, [
      ...py.prefix,
      '-B',
      path.join(installed, '.agents/skills/lite-workflow/scripts/role.py'),
      '--project',
      project,
      name,
    ], { encoding: 'utf8', env: { ...process.env, HOME: userHome, USERPROFILE: userHome, PYTHONUTF8: '1' } })
    for (const name of manifest.project!.agents) {
      const loaded = invoke(first, name)
      expect(loaded.status, loaded.stderr).toBe(0)
      expect(JSON.parse(loaded.stdout)).toMatchObject({
        project_file_matches: true,
        source: path.join(first, '.codex/agents', `${name}.toml`),
      })
    }
    expect(invoke(second, 'lw-pm', first).status).toBe(2)
    const claude = { ...options, host: 'claude-code' }
    await syncToHosts(claude)
    expect(await verifyHosts(claude)).toEqual(['claude'])
    const claudeEntry = path.join(first, '.claude/skills/lite-workflow/scripts')
    const claudeRun = (script: string, ...args: string[]) => spawnSync(py.command, [
      ...py.prefix,
      '-B',
      path.join(claudeEntry, script),
      '--project',
      first,
      ...args,
    ], { encoding: 'utf8', env: { ...process.env, PYTHONUTF8: '1' } })
    const inspection = claudeRun('connect.py', 'inspect', '--root', first)
    expect(inspection.status, inspection.stderr).toBe(0)
    expect(JSON.parse(inspection.stdout)).toMatchObject({ host: 'claude', roles: manifest.project!.agents, verified_approvals: false })
    expect(claudeRun('connect.py', 'apply', '--root', first).status).toBe(2)
    const roleMd = readFileSync(path.join(first, '.claude/agents/lw-pm.md'), 'utf8')
    expect(JSON.parse(claudeRun('role.py', 'lw-pm').stdout).role_markdown).toBe(roleMd)
    const child = path.join(first, 'src', 'subdirectory')
    mkdirSync(child, { recursive: true })
    for (const [dir, agents, ext] of [['.agents', '.codex', '.toml'], ['.claude', '.claude', '.md']] as const) {
      const load = (cwd: string, name: string) => spawnSync(py.command, [
        ...py.prefix,
        '-B',
        path.join(first, dir, 'skills/lite-workflow/scripts/role.py'),
        '--project',
        '.',
        '--request',
        'Q-1',
        '--version',
        'P0-1a',
        name,
      ], { cwd, encoding: 'utf8', env: { ...process.env, PYTHONUTF8: '1' } })
      for (const name of manifest.project!.agents) {
        const nested = load(child, name)
        expect(nested.status, nested.stderr).toBe(0)
        expect(JSON.parse(nested.stdout)).toMatchObject({
          project_file_matches: true,
          source: path.join(first, agents, 'agents', name + ext),
          request: 'Q-1',
          version: 'P0-1a',
        })
      }
      expect(load(second, 'lw-pm').status).toBe(2)
      const marker = path.join(first, 'src', '.git')
      writeFileSync(marker, 'gitdir: elsewhere')
      expect(load(child, 'lw-pm').status).toBe(2)
      rmSync(marker)
    }
    rmSync(path.join(first, 'src'), { recursive: true })
    expect(roleMd).toContain('你是 LW 产品经理')
    expect(manifest.project!.agents).toHaveLength(9)
    expect(manifest.project!.agents).not.toContain('lw-lead')
    expect(invoke(first, 'lw-lead').status).toBe(2)
    expect(claudeRun('role.py', 'lw-lead').status).toBe(2)
    for (const file of Object.keys(leadFiles)) {
      const relative = `references/${file}`
      expect(manifest.requiredSkillFiles?.[bundle]).toContain(relative)
      for (const host of ['.agents', '.claude']) {
        const entry = path.join(first, host, 'skills', bundle)
        const ref = path.join(entry, relative)
        const load = () => host === '.agents' ? invoke(first, 'lw-pm') : claudeRun('role.py', 'lw-pm')
        expect(readFileSync(path.join(entry, 'SKILL.md'), 'utf8')).toContain(`](${relative})`)
        const original = readFileSync(path.join(source, 'skills', bundle, relative))
        expect(readFileSync(ref)).toEqual(original)
        appendFileSync(ref, '\nchanged')
        expect(load()).toMatchObject({ status: 2, stderr: expect.stringContaining('入口与安装清单不一致') })
        writeFileSync(ref, original)
        expect(load().status).toBe(0)
      }
    }
    const guides = [
      ['lw-product', 'lw-pm'],
      ['lw-test-cases', 'lw-test-designer'],
      ['lw-changes', 'lw-bugfix'],
    ] as const
    for (const [key, actor] of guides) {
      expect(manifest.requiredSkillFiles?.[key]).toContain('agents/openai.yaml')
      for (const dir of ['.agents', '.claude']) {
        const guide = path.join(first, dir, 'skills', key, 'SKILL.md')
        const load = () => dir === '.agents' ? invoke(first, actor) : claudeRun('role.py', actor)
        const bytes = readFileSync(guide)
        expect(bytes.toString()).not.toContain('x-lw:')
        rmSync(guide)
        expect(load()).toMatchObject({ status: 2, stderr: expect.stringContaining(`岗位技能与安装清单不一致 ${key}`) })
        writeFileSync(guide, 'another project')
        expect(load()).toMatchObject({ status: 2, stderr: expect.stringContaining(`岗位技能与安装清单不一致 ${key}`) })
        expect(invoke(second, actor).status).toBe(0)
        writeFileSync(guide, bytes)
        expect(load().status).toBe(0)
      }
    }
    expect(readFileSync(path.join(first, '.claude/commands/lw-experience.md'), 'utf8')).toContain('disable-model-invocation: true')
    const design = path.join(first, '.agents/skills/ui-review/references/screen-design.md')
    const designSource = readFileSync(design)
    appendFileSync(design, 'changed')
    expect(invoke(first, 'lw-ui')).toMatchObject({ status: 2, stderr: expect.stringContaining('screen-design.md') })
    expect(invoke(first, 'lw-pm').status).toBe(0)
    expect(claudeRun('role.py', 'lw-ui').status).toBe(0)
    writeFileSync(design, designSource)
    expect(invoke(first, 'lw-ui').status).toBe(0)
    expect(readdirSync(path.join(first, '.claude/skills')).sort()).toEqual(installedSkills)
    for (const name of ['reframe', 'sharpen']) {
      const root = path.join(first, '.claude/skills', name)
      expect(readFileSync(path.join(root, 'SKILL.md'), 'utf8')).toContain('disable-model-invocation: true')
      expect(existsSync(path.join(root, 'agents/openai.yaml'))).toBe(false)
    }
    const review = 'skills/backend-review/SKILL.md'
    const originalReview = distributedSkill(path.join(source, review))
    for (const host of ['.agents', '.claude']) {
      for (const name of [...checks, ...shared])
        expect(readFileSync(path.join(first, host, 'skills', name, 'SKILL.md'), 'utf8')).not.toContain('x-lw:')
    }
    expect(readFileSync(path.join(first, '.agents', review), 'utf8')).toBe(originalReview)
    const claudeReview = readFileSync(path.join(first, '.claude', review), 'utf8')
    expect(claudeReview.replaceAll('\r\n', '\n')).toBe(
      originalReview.replaceAll('\r\n', '\n').replace('\n---\n', '\ndisable-model-invocation: true\n---\n'),
    )
    await uninstallProject(claude)
    expect(existsSync(path.join(first, '.claude'))).toBe(false)
    expect(await verifyHosts(options)).toEqual(['codex'])
    const pm = path.join(first, '.codex/agents/lw-pm.toml')
    const original = readFileSync(pm)
    appendFileSync(pm, '\n# local change')
    expect(invoke(first, 'lw-pm').status).toBe(2)
    await expect(verifyHosts(options)).rejects.toThrow('lw-pm.toml')
    await expect(syncToHosts(options)).rejects.toThrow('lw-pm.toml')
    await expect(uninstallProject(options)).rejects.toThrow('lw-pm.toml')
    expect(readFileSync(pm, 'utf8')).toContain('local change')
    writeFileSync(pm, original)

    const changed = path.join(source, 'skills/lite-workflow/SKILL.md')
    const installed = '.agents/skills/lite-workflow/SKILL.md'
    appendFileSync(changed, '\nnew revision\n')
    await syncToHosts(options)
    await syncToHosts(options)
    expect(readFileSync(path.join(first, installed))).toEqual(readFileSync(changed))
    expect(readFileSync(path.join(second, installed), 'utf8')).not.toContain('new revision')
    expect(invoke(first, 'lw-pm').status).toBe(0)
    for (const project of [first, second]) {
      expect(await uninstallProject({ ...options, project })).toBe(project)
      expect(snapshot(project)).toEqual(before)
      expect(readdirSync(project).sort()).toEqual(['.codex', '.requirements', 'AGENTS.md'])
      expect(readdirSync(path.join(project, '.codex'))).toEqual(['config.toml'])
    }
    expect(snapshot(userHome)).toEqual(userBefore)
    expect(existsSync(home)).toBe(false)
    expect(fetch.mock.calls.every(([scratch]) => !existsSync(scratch))).toBe(true)
  }
  finally {
    fetch.mockRestore()
    rmSync(sandbox, { recursive: true, force: true })
  }
}, 60_000)

it('ships a portable composer, handles project changes offline, and preserves custom sources across hosts and upgrades', async () => {
  const sandbox = realpathSync(mkdtempSync(path.join(os.tmpdir(), 'lw-compose-')))
  const project = path.join(sandbox, '带空格的项目')
  const upstream = path.join(sandbox, 'upstream')
  const config = '.airules/lite-workflow'
  const runtime = `${config}.runtime`
  const options = { repoRoot: repo, home: path.join(sandbox, 'airules'), userHome: path.join(sandbox, 'user'), host: 'all', role: bundle, project, skipVendors: false, verify: true }
  const remote = mockVendorCheckout(upstream)
  const at = (key: string) => path.join(project, key)
  const read = (key: string) => readFileSync(at(key), 'utf8')
  const write = (key: string, text: string) => {
    mkdirSync(path.dirname(at(key)), { recursive: true })
    writeFileSync(at(key), text)
  }
  const run = (...args: string[]) => spawnSync(process.execPath, [at(`${runtime}/compose.mjs`), ...args], {
    encoding: 'utf8',
    cwd: sandbox,
    env: { HOME: options.userHome, USERPROFILE: options.userHome, PATH: '', SYSTEMROOT: process.env.SYSTEMROOT },
  })
  const compose = (...args: string[]) => {
    const result = run(...args)
    expect(result.status, result.stderr.slice(-1500)).toBe(0)
    return JSON.parse(result.stdout)
  }
  const example = [
    '---',
    'name: warehouse-handover',
    'description: 仓管换班差异复核。',
    'x-lw:',
    '  version: 1',
    '  triggers:',
    '    - agent: lw-pm',
    '      when: 编写仓库换班说明时',
    '    - agent: lw-test-designer',
    '      when: 设计仓库交接差异用例时',
    '---',
    '仅在换班时使用。[示例](references/case.md)',
    '',
  ].join('\n')
  const custom = `${config}/skills/warehouse-handover`
  const file = `${custom}/SKILL.md`
  const policy = 'skills/warehouse-handover/agents/openai.yaml'
  const pm = '.codex/agents/lw-pm.toml'
  const claudePm = '.claude/agents/lw-pm.md'
  const template = '.codex/agents/lw-developer.toml'
  const receipt = `${config}.json`
  try {
    const manifest = await loadVendorManifest(path.join(bundleDirectory, 'role.yaml'))
    const source = await stageProject(upstream, manifest)
    write('AGENTS.md', 'project instructions')
    write('CLAUDE.md', 'project instructions')
    await syncToHosts(options)
    remote.mockClear()
    const original = read(pm)
    const unrelated = read(template)
    const first = read(receipt)
    expect(compose('--check').changed).toEqual([])
    for (const host of ['.agents', '.claude'])
      expect(read(`${host}/skills/compose-agents/SKILL.md`)).toContain('compose.mjs --preview')
    expect(read(`${runtime}/base.json`)).not.toContain(sandbox)
    write(file, example)
    write(`${custom}/references/case.md`, '入库只计一次')
    const preview = compose()
    expect(preview.field).toBe('x-lw')
    expect(preview.availableAgents).toEqual(manifest.project!.agents)
    expect(preview.agents.map((agent: { name: string }) => agent.name)).toEqual(['lw-pm', 'lw-test-designer'])
    expect(preview.agents[0].add).toEqual(['- 编写仓库换班说明时，使用 `warehouse-handover`。'])
    expect(read(receipt)).toBe(first)
    expect(read(pm)).toBe(original)
    expect(run('--check').status).toBe(1)
    await expect(verifyHosts(options)).rejects.toThrow(/--write/u)
    const rename = fs.renameSync
    const raced = vi.spyOn(fs, 'renameSync').mockImplementation((from, to) => {
      rename(from, to)
      if (to === at(receipt))
        write(file, `${example}并发修改\n`)
    })
    try {
      expect(() => composeProject(project, bundle, '--write')).toThrow(/--write/u)
      expect(read(file)).toContain('并发修改')
      expect(read(receipt)).toBe(first)
      expect(read(pm)).toBe(original)
      expect(existsSync(at('.agents/skills/warehouse-handover'))).toBe(false)
      expect(existsSync(at('.airules-install.lock'))).toBe(false)
    }
    finally {
      raced.mockRestore()
    }
    write(file, example)
    expect(compose('--write').agents).toEqual(preview.agents)
    const applied = read(receipt)
    expect(applied).not.toBe(first)
    expect(compose('--write').changed).toEqual([])
    expect(read(receipt)).toBe(applied)
    expect(read(template)).toBe(unrelated)
    expect(read(file)).toBe(example)
    for (const [host, agent] of [['.agents', pm], ['.claude', claudePm]]) {
      expect(read(agent).match(/`warehouse-handover`/gu)).toHaveLength(1)
      expect(read(agent)).not.toContain('仅在换班时使用')
      const doc = read(`${host}/skills/warehouse-handover/SKILL.md`)
      expect(doc).not.toContain('x-lw:')
      expect(doc).toContain('仅在换班时使用')
      expect(doc.includes('disable-model-invocation: true')).toBe(host === '.claude')
      expect(parse(read(`${host}/${policy}`)).policy.allow_implicit_invocation).toBe(false)
      const py = python()
      execFileSync(py.command, [...py.prefix, '-B', at(`${host}/skills/lite-workflow/scripts/role.py`), '--project', project, 'lw-pm'])
    }
    write(file, `${example}交接前检查退库单。\n`)
    expect(compose('--write').agents).toEqual([])
    expect(read('.agents/skills/warehouse-handover/SKILL.md')).toContain('退库单')
    const protectedState = read(receipt)
    const invalid = [
      example.replace('lw-pm', 'lw-unknown'),
      example.replace('编写仓库换班说明时', '分析新增或变更的业务动作时'),
      example.replace('version: 1', 'version: 1\n  version: 1'),
      example.replace('lw-test-designer', 'lw-pm'),
      example.replace('references/case.md', 'references/missing.md'),
      example.replace('when: 编写仓库换班说明时', 'when: "换行\\n越界"'),
    ]
    for (const invalidDoc of invalid) {
      write(file, invalidDoc)
      expect(run('--write').status).toBe(1)
      expect(read(receipt)).toBe(protectedState)
    }
    write(file, example)
    symlinkSync(upstream, at(`${custom}/assets`), 'junction')
    expect(run('--write').status).toBe(1)
    rmSync(at(`${custom}/assets`))
    write(`${config}/skills/lw-product/SKILL.md`, example.replace('warehouse-handover', 'lw-product'))
    expect(run('--write').stderr).toContain('技能重名')
    rmSync(at(`${config}/skills/lw-product`), { recursive: true })
    const changedAgent = read(pm)
    write(pm, `${changedAgent}\n# edited locally`)
    expect(run('--write').stderr).toContain('lw-pm.toml')
    expect(read(pm)).toContain('edited locally')
    write(pm, changedAgent)
    expect(read(receipt)).toBe(protectedState)
    for (const dir of ['industries/retail', 'personal/example-writer'])
      copyStagedAsset(path.join(bundleDirectory, 'authoring', dir), at(`${config}/${dir}`), false)
    expect(compose('--preview').agents).toEqual([])
    write(`${config}/profile.yaml`, 'version: 1\nindustries: [retail]\npersonal: {lw-pm: example-writer}\n')
    compose('--write')
    expect(read(pm)).toContain('`operator-guide`')
    expect(read('.codex/agents/lw-pm-review.toml')).not.toContain('`operator-guide`')
    expect(read('.codex/agents/lw-pm-review.toml')).toContain('`retail-promotion`')
    await verifyHosts(options)
    expect(remote).not.toHaveBeenCalled()
    appendFileSync(path.join(source, 'skills/lw-product/SKILL.md'), '\nupstream change\n')
    await syncToHosts(options)
    expect(read('.agents/skills/lw-product/SKILL.md')).toContain('upstream change')
    expect(read(file)).toBe(example)
    expect(read(pm).match(/`warehouse-handover`/gu)).toHaveLength(1)
    await uninstallProject({ ...options, host: 'codex' })
    expect(existsSync(at(pm))).toBe(false)
    write(file, example.replace('编写仓库换班说明时', '交接仓库值班记录时'))
    expect(compose('--write').hosts).toEqual(['claude'])
    expect(read(claudePm)).toContain('交接仓库值班记录时')
    expect(existsSync(at('.agents'))).toBe(false)
    await uninstallProject({ ...options, host: 'claude' })
    expect(existsSync(at(runtime))).toBe(false)
    expect(read(file)).toContain('交接仓库值班记录时')
    expect(read('AGENTS.md')).toBe('project instructions')
    expect(read('CLAUDE.md')).toBe('project instructions')
    await syncToHosts({ ...options, host: 'codex' })
    expect(read(pm)).toContain('交接仓库值班记录时')
    rmSync(at(`${config}/profile.yaml`))
    rmSync(at(custom), { recursive: true })
    expect(compose('--write').deleted).toContain('.agents/skills/warehouse-handover/SKILL.md')
    expect(read(pm)).toBe(original)
    expect(existsSync(at('.agents/skills/warehouse-handover'))).toBe(false)
    expect(existsSync(at('.agents/skills/retail-promotion'))).toBe(false)
    expect(compose('--check').changed).toEqual([])
    await verifyHosts({ ...options, host: 'codex' })
    await uninstallProject(options)
    expect(existsSync(at(`${config}/personal/example-writer/operator-guide/SKILL.md`))).toBe(true)
  }
  finally {
    remote.mockRestore()
    rmSync(sandbox, { recursive: true, force: true })
  }
}, 60_000)
