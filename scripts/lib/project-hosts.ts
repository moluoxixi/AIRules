import type { CommonRecord } from './project-common.js'
import type { CommandProjection } from './types/hosts.js'
import type { VendorManifest } from './types/manifest.js'
import type { VendorStagingPlan } from './types/vendor-staging.js'
import fs from 'node:fs'
import path from 'node:path'
import { parse as parseToml } from 'smol-toml'
import { parse, stringify } from 'yaml'
import { renderCommandFiles } from './command-projection.js'
import { HOST_CONFIGS, resolveHostDeclarationPath } from './hosts.js'
import { readRoleContract } from './role-contract.js'
import { assertProjectionDirectory } from './skill-projection.js'
import { copyStagedSkill } from './vendor-staging.js'

export interface ProjectHost {
  id: string
  skills: string
  base: string
  command: CommandProjection
  agent: (name: string) => string
  renderAgent: (name: string, source: string, readOnly?: boolean) => string
  mcp: { path: string, format: 'toml' | 'json', key: string }
}

function claudeAgent(name: string, source: string, readOnly?: boolean) {
  const data = parseToml(source)
  if (data.name !== name || typeof data.description !== 'string' || !data.description.trim()
    || typeof data.developer_instructions !== 'string' || !data.developer_instructions.trim()) {
    throw new Error(`Invalid project role: ${name}`)
  }
  // An explicit allowlist also excludes shell, write, delegation and MCP tools.
  const header = stringify({ name, description: data.description, ...(readOnly ? { tools: 'Read, Glob, Grep' } : {}) })
  return `---\n${header}---\n${data.developer_instructions.trim()}\n`
}

// Project paths also travel with standalone JS and Python initialization skills.
const layoutFile = path.join(path.dirname(resolveHostDeclarationPath()), 'project.json')
const layouts: Record<string, Record<string, string>> = JSON.parse(fs.readFileSync(layoutFile, 'utf8'))
if (Object.keys(layouts).length !== HOST_CONFIGS.length || HOST_CONFIGS.some(host => !Object.hasOwn(layouts, host.id)))
  throw new Error('Project layouts must match the registered hosts')
const adapters: ProjectHost[] = HOST_CONFIGS.map(({ id, commands, mcp, homeRelPath }) => {
  const layout = layouts[id]
  if (!layout || !commands || !mcp || !['codex', 'claude'].includes(id))
    throw new Error(`Missing project adapter for ${id}`)
  for (const key of ['skills', 'agents', 'instructions', 'hooks', 'mcp']) {
    const value = layout[key]
    if (typeof value !== 'string' || !value || /[\\:]/u.test(value)
      || value.split('/').some(part => !part || part === '..' || part === '.')) {
      throw new Error(`Invalid project path: ${id}.${key}`)
    }
  }
  const codex = id === 'codex'
  return {
    id,
    base: codex ? '' : homeRelPath,
    skills: layout.skills,
    command: codex ? { ...commands, relDir: layout.skills } : commands,
    agent: name => `${layout.agents}/${name}.${codex ? 'toml' : 'md'}`,
    renderAgent: codex
      ? (name, source) => {
          if (parseToml(source).name !== name)
            throw new Error(`Invalid project role: ${name}`)
          return source
        }
      : claudeAgent,
    mcp: { path: layout.mcp, format: mcp.format, key: mcp.serversKey },
  }
})

export const projectParents = [...new Set([
  '.airules',
  '.airules/bundles',
  '.airules/shared',
  '.airules/shared/skills',
  ...adapters.flatMap(host => [
    host.skills,
    path.posix.dirname(host.agent('role')),
    path.posix.dirname(host.mcp.path),
    path.posix.join(host.base, host.command.relDir),
    ...(host.command.format === 'markdown' ? [path.posix.join(host.base, '.airules-command-assets')] : []),
  ]).flatMap(dir => dir === '.' ? [] : dir.split('/').map((_, i, parts) => parts.slice(0, i + 1).join('/'))),
])].sort()

export function projectHost(id: string) {
  const host = adapters.find(h => h.id === id)
  if (!host)
    throw new Error(`Unsupported project host: ${id}`)
  return host
}

export interface ProjectManifest extends VendorManifest {
  commonLayer?: CommonRecord
  project: NonNullable<VendorManifest['project']>
  // Present when the distribution already knows every managed resource and MCP name.
  scope?: {
    resources: string[]
    servers: string[]
    optionalSkills?: string[]
    legacyStandalone?: { version: string, skills: string[] }
  }
}

export interface ProjectAssets {
  skills: string[]
  agents: string[]
  commands: string[]
  resources: string[]
  packages?: boolean
  runtime?: boolean
  localSkills?: string[]
  layer?: string
  sharedSkills?: string[]
}

function checkNames(names: unknown): asserts names is string[] {
  if (!Array.isArray(names) || names.some(n => typeof n !== 'string' || !/^[a-z0-9][\w.-]*$/iu.test(n))
    || new Set(names.map(n => n.toLowerCase())).size !== names.length) {
    throw new Error('Invalid or conflicting project asset names')
  }
}

export function projectTargets(host: ProjectHost, assets: ProjectAssets) {
  for (const names of [assets.skills, assets.agents, assets.commands, assets.resources])
    checkNames(names)
  if (assets.sharedSkills) {
    checkNames(assets.sharedSkills)
    if (!assets.layer || assets.sharedSkills.some(name => !assets.skills.includes(name)))
      throw new Error('Invalid shared skill in project record')
  }
  const local = assets.localSkills ?? []
  checkNames(local)
  checkNames([...assets.skills, ...assets.commands, ...local])
  if (assets.resources.some(name => !assets.commands.includes(name)))
    throw new Error('Invalid project command resources')
  return [
    ...[...assets.skills, ...local].map(name => `${host.skills}/${name}`),
    ...assets.agents.map(name => host.agent(name)),
    ...(host.command.format === 'skill'
      ? assets.commands.map(name => `${host.skills}/${name}`)
      : [
          ...assets.commands.map(name => path.posix.join(host.base, host.command.relDir, `${name}.md`)),
          ...assets.resources.map(name => path.posix.join(host.base, '.airules-command-assets', name)),
        ]),
  ]
}

export function declaredAssets(manifest: ProjectManifest): ProjectAssets {
  return {
    skills: Object.keys(manifest.requiredSkillFiles ?? {}).sort(),
    ...(manifest.project.common ? { layer: manifest.project.common } : {}),
    ...(manifest.shareable?.length ? { sharedSkills: [...manifest.shareable].sort() } : {}),
    ...(manifest.commonLayer ? { layer: 'common' } : {}),
    agents: [...manifest.project.agents].sort(),
    commands: [...manifest.project.commands].sort(),
    resources: manifest.scope?.resources ?? [],
    ...(manifest.packages?.length ? { packages: true } : {}),
    ...(manifest.project.requiredScripts?.some(script => script.retain) ? { runtime: true } : {}),
    ...(manifest.project.orchestration ? { localSkills: [] } : {}),
  }
}

export function projectSources(plan: VendorStagingPlan, manifest: ProjectManifest) {
  if (!plan.roleSource || plan.assets.some(asset => !['skill', 'command', 'mcp-file'].includes(asset.kind)))
    throw new Error('Project installation requires a complete role bundle')
  const source = manifest.commonLayer ? manifest : readRoleContract(path.join(plan.roleSource, 'role.yaml'))
  if (JSON.stringify(source.project) !== JSON.stringify(manifest.project))
    throw new Error('Project bundle version or asset list differs from installer. Update the installer and distribution together.')
  const commands = plan.assets.filter(asset => asset.kind === 'command').map((asset) => {
    const { source, commandName } = asset
    return { name: commandName!, source, entryFile: fs.statSync(source).isFile() ? source : path.join(source, 'COMMAND.md') }
  })
  const skills = plan.assets.filter(asset => asset.kind === 'skill').map(asset => ({
    name: path.basename(asset.target),
    source: asset.source,
    owned: asset.vendorId === plan.roleVendorId,
  }))
  const declared = declaredAssets(manifest)
  const assets = {
    ...declared,
    skills: skills.map(s => s.name).sort(),
    commands: commands.map(c => c.name).sort(),
    resources: commands.filter(c => c.source !== c.entryFile && fs.readdirSync(c.source).length > 1).map(c => c.name).sort(),
  }
  if ((manifest.requiredSkillFiles && JSON.stringify(assets.skills) !== JSON.stringify(declared.skills))
    || JSON.stringify(assets.commands) !== JSON.stringify(declared.commands)) {
    throw new Error('Project skills or commands differ from the declared list')
  }
  const entrypoints = ('entrypoints' in source ? source.entrypoints : undefined) as { initialize_project_skill?: string } | undefined
  const initializer = entrypoints?.initialize_project_skill
  if (initializer && !assets.skills.includes(initializer))
    throw new Error(`Missing project initializer: ${initializer}`)
  return { assets, commands, skills, initializer, roleSource: plan.roleSource, field: manifest.project.orchestration?.field, readOnlyAgents: manifest.project.readOnlyAgents }
}

function projectSkillPolicy(host: ProjectHost, destination: string, name: string) {
  const policy = path.join(destination, 'agents/openai.yaml')
  const target = host.command.invocationPolicy
  const hasPolicy = fs.existsSync(policy)
  const toCodex = target === 'codex' && !hasPolicy
  const toFrontmatter = target === 'frontmatter' && hasPolicy
    && parse(fs.readFileSync(policy, 'utf8'))?.policy?.allow_implicit_invocation === false
  if (!toCodex && !toFrontmatter)
    return

  const skill = path.join(destination, 'SKILL.md')
  const text = fs.readFileSync(skill, 'utf8')
  const front = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/u.exec(text)
  if (toCodex) {
    // Preserve the upstream Markdown and never replace native Codex metadata.
    if (front?.[1].includes('disable-model-invocation') && parse(front[1])?.['disable-model-invocation'] === true) {
      fs.mkdirSync(path.dirname(policy), { recursive: true })
      fs.writeFileSync(policy, stringify({ policy: { allow_implicit_invocation: false } }), { flag: 'wx' })
    }
    return
  }
  if (!front)
    throw new Error(`Missing project skill frontmatter: ${name}`)
  fs.writeFileSync(skill, `---\n${stringify({ ...parse(front[1]), 'disable-model-invocation': true })}---\n${text.slice(front[0].length)}`)
}

export function stageHost(host: ProjectHost, root: string, next: string, sources: ReturnType<typeof projectSources>) {
  const { assets, commands, skills, roleSource } = sources
  projectTargets(host, assets)
  for (const { name, source, owned } of skills) {
    const destination = path.join(next, host.skills, name)
    copyStagedSkill(source, destination, owned, sources.field)
    if (name === sources.initializer) {
      const directory = path.join(destination, 'scripts')
      fs.mkdirSync(directory, { recursive: true })
      fs.copyFileSync(layoutFile, path.join(directory, 'airules-hosts.json'), fs.constants.COPYFILE_EXCL)
    }
    projectSkillPolicy(host, destination, name)
  }
  const { files } = renderCommandFiles(path.join(root, host.base), host.command, commands)
  for (const [relative, file] of files) {
    const destination = path.join(next, host.base, relative)
    fs.mkdirSync(path.dirname(destination), { recursive: true })
    fs.writeFileSync(destination, file.content, { flag: 'wx', mode: file.mode })
  }
  // Composed agents are staged once, from the validated script output.
  if (sources.field)
    return
  for (const name of assets.agents) {
    const filename = path.join(roleSource, 'agents', `${name}.toml`)
    if (!fs.lstatSync(filename).isFile() || fs.realpathSync(filename) !== path.join(fs.realpathSync(roleSource), 'agents', `${name}.toml`))
      throw new Error(`Invalid project role: ${filename}`)
    const content = host.renderAgent(name, fs.readFileSync(filename, 'utf8'), sources.readOnlyAgents?.includes(name))
    const destination = path.join(next, host.agent(name))
    fs.mkdirSync(path.dirname(destination), { recursive: true })
    fs.writeFileSync(destination, content, { flag: 'wx' })
  }
}

const excludedInputs = new Set([
  '.git',
  '.sync',
  '.airules',
  '.cache',
  '.venv',
  '.pytest_cache',
  '.pnpm-store',
  '.env',
  '.npmrc',
  'node_modules',
  '__test__',
  '__tests__',
  '__pycache__',
  '.ds_store',
])
const envTemplates = new Set(['.env.example', '.env.sample', '.env.template'])

export function isExcludedProjectInput(name: string): boolean {
  const key = name.toLowerCase()
  return excludedInputs.has(key) || key.endsWith('.local') || /\.py[co]$/u.test(key)
    || (key.startsWith('.env.') && !envTemplates.has(key))
}

// Use the same rules for distribution assets and package subtrees. Create
// parents only for retained files so private-only folders leave no empty assets.
export function copyProjectInput(source: string, destination: string) {
  assertProjectionDirectory(path.dirname(source))
  function copy(file: string, target: string) {
    const stat = fs.lstatSync(file)
    if (!stat.isDirectory() && !stat.isFile())
      throw new Error(`Unexpected link or special file: ${file}`)
    if (isExcludedProjectInput(path.basename(file)))
      return
    if (stat.isDirectory()) {
      for (const child of fs.readdirSync(file))
        copy(path.join(file, child), path.join(target, child))
      return
    }
    fs.mkdirSync(path.dirname(target), { recursive: true })
    fs.copyFileSync(file, target, fs.constants.COPYFILE_EXCL)
  }
  copy(source, destination)
}

// Keep the declared package inputs separate from generated code and caches.
// Both adapters use one copy. No unrelated role files are installed.
export function stagePackages(next: string, roleSource: string, role: string, manifest: ProjectManifest) {
  copyProjectPackages(roleSource, path.join(next, '.airules', `${role}.packages`), manifest)
}

export function copyProjectPackages(roleSource: string, destination: string, manifest: ProjectManifest) {
  for (const pkg of manifest.packages ?? []) {
    if (!/^packages\/[\w-]+$/u.test(pkg.path))
      throw new Error(`Invalid project package path: ${pkg.path}`)
    const source = path.join(roleSource, pkg.path)
    const target = path.join(destination, path.basename(pkg.path))
    assertProjectionDirectory(source)
    if (!fs.lstatSync(path.join(source, 'package.json')).isFile())
      throw new Error(`Invalid project package manifest at ${pkg.path}`)
    const meta = JSON.parse(fs.readFileSync(path.join(source, 'package.json'), 'utf8'))
    if (meta.name !== pkg.name)
      throw new Error(`Unexpected project package at ${pkg.path}`)
    for (const name of ['package.json', 'tsconfig.json', 'src', 'scripts', 'bin']) {
      const input = path.join(source, name)
      if (fs.lstatSync(input, { throwIfNoEntry: false }))
        copyProjectInput(input, path.join(target, name))
    }
  }
}
