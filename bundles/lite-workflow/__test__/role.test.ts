import { execFileSync, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import { cp } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, it } from 'vitest'
import { parse, stringify } from 'yaml'
import { ensureGlobalSkillLink, ensureInstallRoot, getDefaultInstallPaths, projectHostById } from '../../../scripts/lib/install.js'
import { resolveRoleInheritance } from '../../../scripts/lib/roles.js'
import { resolveToolPaths } from '../../../scripts/lib/tool.js'
import { rebuildVendorAssets } from '../../../scripts/lib/vendor-staging.js'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'
import { verifyGlobalAgentSkills, verifyHost, verifyInstalledRole } from '../../../scripts/lib/verify.js'
import { python, pythonIdentity, regressionName, regressionTimeout, runRegression } from './role-regressions.js'

const bundle = 'lite-workflow'
const flowSkill = 'requirement-flow'
const checks = ['backend-review', 'frontend-review', 'ui-review']
const skills = ['lite-workflow', flowSkill, 'requirement-task', ...checks].sort()
const tests = fileURLToPath(new URL('.', import.meta.url))
const bundleDirectory = path.resolve(tests, '..')
const repo = path.resolve(bundleDirectory, '../..')
const skill = path.join('.agents', 'skills', flowSkill)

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
    const checkout = path.join(homeDir, manifest.vendors['requirement-flow-role'].cloneDir, 'bundles', bundle)
    // Prepare the checkout independently of the synchronous installer. Native
    // recursive cpSync on Windows with Node 22 can corrupt a Chinese path.
    for (const name of ['role.yaml', 'skills', 'agents', 'commands'])
      await cp(path.join(bundleDirectory, name), path.join(checkout, name), { recursive: true })
    const review = path.join('skills', 'backend-review', 'SKILL.md')
    const original = readFileSync(path.join(bundleDirectory, review))
    expect(readFileSync(path.join(checkout, review))).toEqual(original)
    const install = () => rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })
    await install()
    expect(readFileSync(path.join(homeDir, 'vendor', review))).toEqual(original)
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
    expect(readFileSync(path.join(homeDir, 'vendor', review))).toEqual(original)
  }
  finally {
    rmSync(sandbox, { recursive: true, force: true })
  }
}, 60_000)

it.concurrent('projects the LW entry and existing Codex skills without changing project documentation or instructions', async () => {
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
    expect(manifest.hosts).toEqual(['codex'])
    expect(manifest.packages).toEqual([])
    expect(Object.keys(manifest.vendors)).toEqual(['requirement-flow-role'])
    expect(Object.values(manifest.vendors).every(vendor => vendor.setup === undefined)).toBe(true)
    const vendor = manifest.vendors['requirement-flow-role']
    const checkout = path.join(homeDir, vendor.cloneDir, 'bundles', bundle)
    mkdirSync(path.dirname(checkout), { recursive: true })
    cpSync(bundleDirectory, checkout, { recursive: true })
    const installPaths = { ...getDefaultInstallPaths(userHome), moluoHome: homeDir }
    async function projectRole() {
      const inventory = await rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })
      expect(inventory.skills).toEqual(skills)
      expect(inventory.commands).toEqual(['lw-experience'])
      expect(manifest.optionalSetup?.codex).toBe('requirement-flow/scripts/ponytail.py')
      // LW supplies project-scoped definitions. Installing the bundle must not
      // register them as global Codex roles or drop them on refresh.
      const agents = path.join(homeDir, 'roles', bundle, 'agents')
      expect(snapshot(agents)).toEqual(snapshot(path.join(checkout, 'agents')))
      expect(readdirSync(agents).sort()).toEqual([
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
      ...['atlas.py', 'atlas_assertion.py', 'atlas_facts.py', 'atlas_sources.py', 'cli_output.py', 'codex_host.py', 'dispatch.py', 'lifecycle.py', 'ponytail_source.py', 'project.py', 'project_view.py', 'feature_scan.py', 'task_dispatch.py'].map(name => path.join('scripts', name)),
      path.join('scripts', 'panorama.py'),
      path.join('scripts', 'panorama.html'),
      path.join('scripts', 'ponytail.py'),
      path.join('scripts', 'reader.py'),
      path.join('scripts', 'workflow_conflicts.py'),
      path.join('reader', 'index.html'),
      path.join('reader', 'atlas.html'),
      path.join('reader', 'metadata.mjs'),
      ...['ink-landscape-light.jpg', 'ink-landscape-dark.jpg'].map(name => path.join('reader', 'assets', name)),
      ...['atlas.js', 'atlas.css', 'reader.js', 'reader.css', 'search.js', 'vendor/marked.umd.js', 'vendor/purify.min.js', 'vendor/mermaid.tiny.js', 'vendor/minisearch.umd.js', 'vendor/parse5.cjs'].map(name => path.join('reader', 'assets', name)),
      ...['atlas', 'ponytail', 'project', 'business', 'work', 'verification', 'reader', 'workflow-conflicts'].map(name => path.join('references', `${name}.md`)),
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
    for (const name of ['scripts/project.py', 'scripts/cli_output.py', 'scripts/panorama.html', 'reader/assets/vendor/parse5.cjs']) {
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

    for (const name of skills) {
      const entry = path.join(checkout, 'skills', name, 'SKILL.md')
      const original = readFileSync(entry)
      rmSync(entry)
      await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow(/SKILL.md/u)
      expect(() => verifyInstalledRole(manifest, homeDir, userHome, bundle)).toThrow(/SKILL.md/u)
      writeFileSync(entry, original)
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
it.sequential.each(['test_second_projects.py'])(regressionName, runRegression, regressionTimeout)
const readers = process.platform === 'win32' ? it.sequential : it.concurrent
readers.each(['test_atlas.py', 'test_reader.py'])(regressionName, runRegression, regressionTimeout)
it.sequential.each(['test_feature_scan.py', 'test_workflow_conflicts.py'])(regressionName, runRegression, regressionTimeout)
