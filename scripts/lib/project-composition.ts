import type { Rules } from './agent-rules.mjs'
import type { ProjectAssets, ProjectManifest } from './project-hosts.js'
import type { ProjectInstallation } from './types/manifest.js'
import { Buffer } from 'node:buffer'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { parse, stringify } from 'yaml'
import { bindRoutes, readRuleDocument, renderAgentText, routeTable, ruleName, ruleYaml, validateRules } from './agent-rules.mjs'
import { projectHost } from './project-hosts.js'
import { runtimePath } from './project-scripts.js'
import { assertProjectionDirectory } from './skill-projection.js'

interface Base {
  format: 1
  role: string
  project: ProjectInstallation
  packages?: ProjectManifest['packages']
  requiredSkillFiles: Record<string, string[]>
  templates: Record<string, string>
  rules: Record<string, Rules>
}
interface Profile {
  version: 1
  industries: string[]
  personal: Record<string, string>
}

function digest(bytes: string | Buffer) {
  return createHash('sha256').update(bytes).digest('hex')
}

function sourceFile(root: string, relative: string) {
  const file = path.join(root, relative)
  assertProjectionDirectory(path.dirname(file))
  if (!fs.lstatSync(file, { throwIfNoEntry: false })?.isFile() || fs.realpathSync(file) !== file)
    throw new Error(`编排输入必须为普通文件 ${file}`)
  return file
}

function selectedProfile(root: string, agents: string[]): Profile {
  const file = path.join(root, 'profile.yaml')
  assertProjectionDirectory(root)
  if (!fs.lstatSync(file, { throwIfNoEntry: false }))
    return { version: 1, industries: [], personal: {} }
  const profile = ruleYaml(fs.readFileSync(sourceFile(root, 'profile.yaml'), 'utf8'), file) as Profile
  if (profile?.version !== 1 || Object.keys(profile).some(key => !['version', 'industries', 'personal'].includes(key))
    || !Array.isArray(profile.industries) || new Set(profile.industries).size !== profile.industries.length
    || !profile.personal || typeof profile.personal !== 'object' || Array.isArray(profile.personal)
    || Object.keys(profile.personal).some(agent => !agents.includes(agent))) {
    throw new Error(`请核对 ${file} 的 version、industries 和 personal`)
  }
  for (const key of [...profile.industries, ...Object.values(profile.personal)])
    ruleName(key)
  return profile
}

function skillFiles(root: string, name: string, field: string) {
  const file = sourceFile(root, 'SKILL.md')
  const { doc, rules } = readRuleDocument(fs.readFileSync(file, 'utf8'), name, file, field)
  const assets = new Map<string, Buffer>()
  function collect(dir = '') {
    for (const entry of fs.readdirSync(path.join(root, dir)).sort()) {
      const rel = dir ? `${dir}/${entry}` : entry
      if (rel === 'SKILL.md' || entry === '.DS_Store')
        continue
      if ((!dir && !['references', 'assets', 'scripts'].includes(entry)) || entry.startsWith('.')
        || entry === '__pycache__' || /[\\:]/u.test(entry)) {
        throw new Error(`未知技能资源 ${root}/${rel}`)
      }
      if (fs.lstatSync(path.join(root, rel)).isDirectory())
        collect(rel)
      else if (dir)
        assets.set(rel, fs.readFileSync(sourceFile(root, rel)))
      else
        throw new Error(`请检查技能资源目录 ${root}/${rel}`)
    }
  }
  collect()
  return { file, doc, rules: rules as Rules, assets }
}

// Validate the ownership tag separately from the on-disk file list. An arbitrary
// existing skill cannot become removable by listing it as a project extension.
function localPolicy(role: string, key: string) {
  return `# AIRules ${role}/${key}\npolicy:\n  allow_implicit_invocation: false\n`
}

export function validateLocalOwnership(role: string, assets: ProjectAssets, hosts: string[], files: Record<string, string>) {
  if (assets.localSkills === undefined)
    return
  const required = ['base.json', 'airules.mjs', 'hosts/hosts.yaml', 'hosts/project.json']
  if (assets.runtime !== true || required.some(name => !files[`${runtimePath(role)}/${name}`]))
    throw new Error(`Missing project composition runtime: ${role}`)
  for (const key of assets.localSkills) {
    ruleName(key)
    for (const id of hosts) {
      const base = `${projectHost(id).skills}/${key}`
      if (!files[`${base}/SKILL.md`] || files[`${base}/agents/openai.yaml`] !== digest(localPolicy(role, key)))
        throw new Error(`Unowned local skill: ${base}`)
    }
  }
}

export function compositionBase(root: string, role: string, manifest?: ProjectManifest) {
  const file = sourceFile(root, `${runtimePath(role)}/base.json`)
  const base = JSON.parse(fs.readFileSync(file, 'utf8')) as Base
  const config = base?.project?.orchestration
  if (base?.format !== 1 || base.role !== role || !config || !base.requiredSkillFiles
    || (manifest && (JSON.stringify(manifest.project) !== JSON.stringify(base.project)
      || JSON.stringify(manifest.requiredSkillFiles) !== JSON.stringify(base.requiredSkillFiles)))
    || JSON.stringify(Object.keys(base.templates).sort()) !== JSON.stringify([...base.project.agents].sort())
    || JSON.stringify(Object.keys(base.rules).sort()) !== JSON.stringify([...config.skills, ...config.external].sort())) {
    throw new Error(`Invalid project composition base: ${file}`)
  }
  return base
}

export function composeFiles(root: string, base: Base, hosts: string[]) {
  const { role, project, requiredSkillFiles } = base
  const { field, skills, external } = project.orchestration!
  const routes = routeTable(project.agents)
  const input = path.join(root, '.airules', role)
  const profile = selectedProfile(input, project.agents)
  const local = new Map<string, ReturnType<typeof skillFiles>>()
  const reserved = new Set([...Object.keys(requiredSkillFiles), ...external, ...project.commands].map(key => key.toLowerCase()))
  for (const key of [...skills, ...external]) {
    if (!Object.hasOwn(requiredSkillFiles, key) && !(project.common && external.includes(key)))
      throw new Error(`未分发岗位技能 ${key}`)
    bindRoutes(routes, key, base.rules[key], key)
  }
  function select(relative: string, owner?: string) {
    const dir = path.join(input, relative)
    assertProjectionDirectory(dir)
    if (relative === 'skills' && !fs.existsSync(dir))
      return
    if (!fs.existsSync(dir))
      throw new Error(`请检查配置选择的目录 ${dir}`)
    const matched = new Set<string>()
    for (const key of fs.readdirSync(dir).sort()) {
      if (key === '.DS_Store')
        continue
      ruleName(key)
      const skill = skillFiles(path.join(dir, key), key, field)
      validateRules(skill.rules, skill.file, project.agents)
      const triggers = skill.rules.triggers.filter(({ agent }) => !owner || profile.personal[agent] === owner)
      if (!triggers.length)
        continue
      if (reserved.has(key) || local.has(key))
        throw new Error(`技能重名 ${key}，请保留原件并给项目方法另取名称`)
      bindRoutes(routes, key, { version: 1, triggers }, skill.file)
      for (const { agent } of triggers)
        matched.add(agent)
      local.set(key, skill)
    }
    if (relative !== 'skills' && !matched.size)
      throw new Error(`${dir} 未匹配到可用技能`)
    if (owner) {
      for (const [agent, person] of Object.entries(profile.personal)) {
        if (person === owner && !matched.has(agent))
          throw new Error(`${dir} 未定义 ${agent} 的规则`)
      }
    }
  }
  select('skills')
  for (const industry of profile.industries.sort())
    select(`industries/${industry}`)
  for (const owner of [...new Set(Object.values(profile.personal))].sort())
    select(`personal/${owner}`, owner)

  const files = new Map<string, Buffer>()
  const localSkills = [...local.keys()].sort()
  for (const [key, skill] of local) {
    for (const [, target] of skill.doc.matchAll(/\]\(([^\s)#]+)(?:#[^)]*)?\)/gu)) {
      if (/^[a-z]+:/iu.test(target))
        continue
      const [area, name, ...parts] = path.posix.join('skills', key, target).split('/')
      const rel = parts.join('/')
      const found = (local.has(name) && (rel === 'SKILL.md' || local.get(name)!.assets.has(rel)))
        || (Object.hasOwn(requiredSkillFiles, name) && (rel === 'SKILL.md' || requiredSkillFiles[name].includes(rel)))
      if (/^[\\/]|\\/u.test(target) || area !== 'skills' || !found)
        throw new Error(`${skill.file} 引用了未分发的文件 ${target}`)
    }
  }
  for (const id of hosts) {
    const host = projectHost(id)
    for (const name of project.agents) {
      const raw = renderAgentText(name, base.templates[name], routes.get(name)!)
      files.set(host.agent(name), Buffer.from(host.renderAgent(name, raw, project.readOnlyAgents?.includes(name))))
    }
    for (const [key, { doc, assets }] of local) {
      const prefix = `${host.skills}/${key}`
      let markdown = doc
      if (host.command.invocationPolicy === 'frontmatter') {
        const end = doc.indexOf('\n---\n')
        const meta = { ...parse(doc.slice(4, end)), 'disable-model-invocation': true }
        markdown = `---\n${stringify(meta)}${doc.slice(end + 1)}`
      }
      files.set(`${prefix}/SKILL.md`, Buffer.from(markdown))
      files.set(`${prefix}/agents/openai.yaml`, Buffer.from(localPolicy(role, key)))
      for (const [rel, bytes] of assets)
        files.set(`${prefix}/${rel}`, bytes)
    }
  }
  return { files, localSkills }
}

export type Composition = ReturnType<typeof composeFiles>

export function stageComposition(next: string, composition: Composition) {
  for (const [relative, data] of composition.files) {
    const destination = path.join(next, relative)
    assertProjectionDirectory(path.dirname(destination))
    fs.mkdirSync(path.dirname(destination), { recursive: true })
    fs.writeFileSync(destination, data, { flag: 'wx' })
  }
}

export function compositionDiff(
  root: string,
  composition: Composition,
  state: { hosts: string[], assets: ProjectAssets, files: Record<string, string> },
) {
  const changed = [...composition.files].filter(([file, data]) => state.files[file] !== digest(data)).map(([file]) => file)
  const deleted = Object.keys(state.files).filter(file => !composition.files.has(file)
    && state.hosts.some(id => state.assets.localSkills!.some(key => file.startsWith(`${projectHost(id).skills}/${key}/`))))
  const host = projectHost(state.hosts[0])
  const agents = state.assets.agents.filter(name => changed.includes(host.agent(name))).map((name) => {
    const relative = host.agent(name)
    const lines = (text: string) => text.split('\n').filter(line => line.startsWith('- ') && line.includes('，使用 `'))
    const before = lines(fs.readFileSync(path.join(root, relative), 'utf8'))
    const after = lines(composition.files.get(relative)!.toString())
    return { name, add: after.filter(line => !before.includes(line)), remove: before.filter(line => !after.includes(line)) }
  })
  return { agents, changed: changed.sort(), deleted: deleted.sort() }
}
