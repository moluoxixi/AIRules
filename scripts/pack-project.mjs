// Maintainer only. A source checkout supplies the role and shared inputs.
// External sources are fetched into a disposable, revision-checked workspace.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { isPathInside } from './lib/canonical-path.ts'
import { validateCommon } from './lib/project-common.ts'
import { copyProjectInput as copyInput, copyProjectPackages, isExcludedProjectInput, projectHost, projectSources, projectTargets } from './lib/project-hosts.ts'
import { projectServers } from './lib/project-mcp.ts'
import { checkedScript, runtimeBytes } from './lib/project-scripts.ts'
import { requireRoleName } from './lib/role-assets.ts'
import { readRoleContract } from './lib/role-contract.ts'
import { assertProjectionDirectory } from './lib/skill-projection.ts'
import { buildStagingPlan } from './lib/vendor-staging.ts'
import { ensureVendorRepo, projectVendors, verifyVendorRepoRevision } from './lib/vendor-sync.ts'
import { loadVendorManifest } from './lib/vendors.ts'
import { bundleDigest, inputPath, isMainModule } from './project-installer.mjs'

const repo = fileURLToPath(new URL('../', import.meta.url))

function localInputs(root, target, role, vendor, contract) {
  const base = `bundles/${role}`
  const paths = new Set([`${base}/role.yaml`])
  for (const key of ['skills', 'commands', 'mcp']) {
    const relative = `${base}/${contract.assets?.[key] ?? key}`
    if (fs.lstatSync(path.join(root, relative), { throwIfNoEntry: false }))
      paths.add(relative)
  }
  for (const link of vendor.links) {
    if (link.kind !== 'role-assets-dir')
      paths.add(link.source)
  }
  for (const relative of paths) {
    if ((!relative.startsWith('capabilities/') && !relative.startsWith(`${base}/`))
      || /[\\:]/u.test(relative) || relative.split('/').some(part => !part || part === '.' || part === '..' || isExcludedProjectInput(part))) {
      throw new Error(`Invalid local project input: ${relative}`)
    }
    const destination = path.join(target, relative)
    if (!fs.existsSync(destination))
      copyInput(path.join(root, relative), destination)
  }
}

function standaloneScope(dir, source, plan, assets, distribution) {
  const scope = { resources: assets.resources, servers: Object.keys(projectServers(plan)).sort() }
  const optional = distribution?.optional_skills
  if (optional !== undefined) {
    if (!Array.isArray(optional) || !optional.length)
      throw new Error('Expected a non-empty list of optional skills')
    const names = optional.map(requireRoleName)
    projectTargets(projectHost('codex'), { ...assets, skills: [...assets.skills, ...names] })
    for (const name of names) {
      const input = path.join(source, 'extensions/skills', name)
      assertProjectionDirectory(input)
      if (!fs.lstatSync(path.join(input, 'SKILL.md'), { throwIfNoEntry: false })?.isFile())
        throw new Error(`Missing optional skill: ${name}`)
      copyInput(input, inputPath(dir, `skills/${name}`))
    }
    scope.optionalSkills = names
  }
  const legacy = distribution?.legacy_standalone
  if (legacy !== undefined) {
    if (typeof legacy?.version !== 'string' || !legacy.version || !Array.isArray(legacy.skills)
      || !legacy.skills.length || new Set(legacy.skills).size !== legacy.skills.length
      || legacy.skills.some(name => !assets.skills.includes(name) && !assets.commands.includes(name))) {
      throw new Error('Legacy standalone skills must be current skills or manual commands')
    }
    scope.legacyStandalone = { version: legacy.version, skills: legacy.skills }
  }
  return scope
}

function projectGuide(role, manifest, scope) {
  const command = `node .agents/${role}/install.mjs`
  const hosts = manifest.hosts.map(host => `\`--host ${host}\``)
  const guide = [
    `# ${role} · ${manifest.project.version}`,
    '',
    `从可信来源取得完整分发目录，使用 Node.js。把目录放在目标项目的 \`.agents/${role}/\`，在项目根目录运行以下命令。`,
    '',
    '```bash',
    command,
    `${command} verify`,
    '```',
    '',
    `安装时可指定 ${hosts.join(' 或 ')}，选全部宿主可加 \`--host all\`。${manifest.hosts.includes('codex') ? '首次安装默认使用 Codex。' : '首次安装请指定宿主。'}`,
    '',
    '安装过程可离线完成。技能、工作流和 MCP 服务可能需要另行配置运行环境。',
    ...(manifest.project.common
      ? [
          '',
          '默认带 Hindsight 指引。显式加 `--memory hindsight` 授权当前目录及其子仓，允许官方插件回填 Git 和保存对话。个人模式加 `--memory basic-memory`。切换保留数据。',
          '宿主只需全局安装一次 `npx @vectorize-io/hindsight-coding-agents install codex` 或 `install claude-code`。多实例和服务部署见 `hindsight-deployment`。',
          'Common 随包固定版本。用 `update` 更新这套工作流，`common update` 单独更新公共层。工具状态与宿主授权请分别核对。',
        ]
      : []),
  ]
  if (scope.optionalSkills?.length)
    guide.push('', `可选技能 ${scope.optionalSkills.join('、')} 需在安装命令后加 \`--extensions\`。`)
  guide.push(
    '',
    '## 更新和卸载',
    '',
    '- 保留完整分发目录供离线维护。升级时先把旧目录移到项目外备份，再将完整新目录放到原位运行安装命令。已有安装会沿用原宿主。',
    '- 遇到文件冲突，先备份个人改动并核对归属。升级失败时可放回旧目录校验。文件摘要只用于检查完整性。',
    `- 卸载用 \`${command} uninstall\`。仅卸载一端时加对应的 \`--host\` 参数。卸载完成后再移走分发目录。`,
    '',
  )
  return guide.join('\n')
}

function packCommon(dir, scratch, sources) {
  if (!sources)
    return
  const copied = new Set()
  return Object.fromEntries(Object.entries(sources).map(([id, { spec, vendors }]) => {
    const { assets } = buildStagingPlan({ version: 1, vendors }, scratch, 'common')
    validateCommon(spec, assets.map(asset => path.basename(asset.target)))
    const inputs = assets.map(({ source, target, ...item }) => {
      const portable = target.split(path.sep).join('/')
      const memory = spec.groups.memory.includes(path.basename(portable))
      const input = `common/${memory ? `${id}/` : ''}${portable}`
      if (!copied.has(input))
        copyInput(source, inputPath(dir, input))
      copied.add(input)
      return { ...item, target: portable, input }
    })
    return [id, { spec, assets: inputs }]
  }))
}

function writeBundle(dir, role, manifest, plan, revisions, source, distribution, scratch) {
  const { assets } = projectSources(plan, manifest)
  for (const host of manifest.hosts)
    projectTargets(projectHost(host), assets)
  const scope = standaloneScope(dir, source, plan, assets, distribution)
  const roleDir = path.join(dir, 'role')
  copyInput(path.join(plan.roleSource, 'role.yaml'), path.join(roleDir, 'role.yaml'))
  if (plan.roleMcpPath)
    copyInput(plan.roleMcpPath, path.join(roleDir, 'mcp.json'))
  for (const name of assets.agents) {
    const agent = path.join(source, 'agents', `${name}.toml`)
    copyInput(agent, path.join(roleDir, 'agents', `${name}.toml`))
  }
  for (const script of manifest.project.requiredScripts ?? []) {
    if (!script.path.endsWith('.mjs'))
      throw new Error(`Standalone installation requires Node scripts: ${script.path}`)
    const bytes = checkedScript(source, script.path, script.sha256)
    fs.mkdirSync(path.join(roleDir, 'scripts'), { recursive: true })
    fs.writeFileSync(path.join(roleDir, script.path), bytes)
  }
  const config = manifest.project.orchestration
  for (const name of config?.external ?? []) {
    const file = `authoring/external/${name}/${config.field.slice(2)}.yaml`
    copyInput(path.join(source, file), path.join(roleDir, file))
  }
  copyProjectPackages(source, path.join(roleDir, 'packages'), manifest)
  for (const file of ['hosts/hosts.yaml', 'hosts/project.json'])
    copyInput(path.join(repo, file), path.join(dir, file))
  fs.writeFileSync(path.join(dir, 'airules.mjs'), runtimeBytes())
  for (const entry of ['install.mjs', 'airules-install.mjs'])
    fs.copyFileSync(new URL('./project-installer.mjs', import.meta.url), path.join(dir, entry))

  // Freeze the exact discovered names even for roles without required_skill_files.
  // No checkout paths, mutable caches or remote resolution instructions travel.
  const { project, hosts, packages, version } = manifest
  const requiredSkillFiles = manifest.requiredSkillFiles ?? Object.fromEntries(assets.skills.map(name => [name, ['SKILL.md']]))
  const data = {
    format: 1,
    role,
    revisions,
    manifest: { version, project, hosts, packages, requiredSkillFiles, scope, vendors: {}, shareable: manifest.shareable },
    common: packCommon(dir, scratch, manifest.common),
    roleVendorId: plan.roleVendorId,
    roleMcp: Boolean(plan.roleMcpPath),
    assets: plan.assets.map(({ source, target, ...asset }) => {
      const portable = target.split(path.sep).join('/')
      copyInput(source, inputPath(dir, portable))
      return { ...asset, target: portable }
    }),
  }
  fs.writeFileSync(path.join(dir, 'bundle.json'), `${JSON.stringify(data, null, 2)}\n`)
  fs.writeFileSync(path.join(dir, 'README.md'), projectGuide(role, manifest, scope))
  fs.writeFileSync(path.join(dir, 'SHA256'), bundleDigest(dir))
}

export async function packProject(root, role, output, mirrors) {
  requireRoleName(role)
  const target = path.join(output, role)
  assertProjectionDirectory(output)
  if (isPathInside(root, output) && !isPathInside(path.join(root, 'artifacts/dist'), output))
    throw new Error('Use artifacts/dist or a directory outside the source tree')
  if (fs.lstatSync(target, { throwIfNoEntry: false }))
    throw new Error(`Choose a fresh output directory. Existing distribution preserved: ${target}`)
  const source = path.join(root, 'bundles', role)
  assertProjectionDirectory(source)
  const file = path.join(source, 'role.yaml')
  if (!fs.lstatSync(file).isFile())
    throw new Error(`Invalid role manifest: ${file}`)
  const contract = readRoleContract(file)
  const manifest = await loadVendorManifest(file)
  if (!manifest.project || contract.roleId !== role || role === 'skills')
    throw new Error(`Invalid project distribution: ${role}`)
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-pack-'))
  try {
    const revisions = {}
    const sources = Object.values(manifest.common ?? {}).map(source => source.vendors)
    for (const [id, vendor] of projectVendors(manifest.vendors, ...sources)) {
      if (id === 'airules-common') {
        for (const { source } of vendor.links) {
          if (!source.startsWith('capabilities/') || /[\\:]/u.test(source)
            || source.split('/').some(part => !part || part === '..' || part === '.')) {
            throw new Error(`Unsafe Common input: ${source}`)
          }
          const destination = path.join(scratch, vendor.cloneDir, source)
          if (!fs.existsSync(destination))
            copyInput(path.join(root, source), destination)
        }
        continue
      }
      if (vendor.links.some(link => link.kind === 'role-assets-dir')) {
        localInputs(root, path.join(scratch, vendor.cloneDir), role, vendor, contract)
        continue
      }
      if (!vendor.revision)
        throw new Error(`Project distribution requires a pinned revision: ${id}`)
      const selected = mirrors ? { ...vendor, repo: path.resolve(mirrors, id) } : vendor
      ensureVendorRepo(scratch, selected)
      verifyVendorRepoRevision(scratch, selected)
      revisions[id] = vendor.revision
    }
    const plan = buildStagingPlan(manifest, scratch, role)
    fs.mkdirSync(output, { recursive: true })
    const dir = fs.mkdtempSync(path.join(output, '.packing-'))
    try {
      writeBundle(dir, role, manifest, plan, revisions, source, contract.distribution, scratch)
      fs.renameSync(dir, target)
      return target
    }
    finally {
      fs.rmSync(dir, { recursive: true, force: true })
    }
  }
  finally {
    fs.rmSync(scratch, { recursive: true, force: true })
  }
}

async function main() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: { 'out-dir': { type: 'string' }, 'mirrors': { type: 'string' } },
  })
  const output = path.resolve(values['out-dir'] ?? path.join(repo, 'artifacts/dist'))
  const roles = positionals.length
    ? positionals
    : fs.readdirSync(path.join(repo, 'bundles'))
        .filter(role => fs.existsSync(path.join(repo, 'bundles', role, 'role.yaml')))
  for (const role of roles)
    console.log(await packProject(repo, role, output, values.mirrors))
}

if (isMainModule(import.meta.url)) {
  main().catch((error) => {
    console.error(error.message)
    process.exitCode = 1
  })
}
