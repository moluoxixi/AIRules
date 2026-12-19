// Preview the installer output. The role templates are never build targets.
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { Ajv2020 } from 'ajv/dist/2020.js'
import { parse as toml } from 'smol-toml'
import { stringify } from 'yaml'
import { bindRoutes, ruleName as name, readRuleDocument, renderAgentText, routeTable, ruleYaml as yaml } from '../../../scripts/lib/agent-rules.mjs'

const bundle = path.resolve(fileURLToPath(new URL('../', import.meta.url)))
const repository = path.resolve(bundle, '../..')
const hash = data => createHash('sha256').update(data).digest('hex')
const read = file => fs.readFileSync(file, 'utf8')
const text = file => read(file).replaceAll('\r\n', '\n')
const inventory = JSON.parse(read(path.join(bundle, 'software-engineering/core/inventory.json')))

function ensure(ok, message) {
  if (!ok)
    throw new Error(message)
}

function plain(root, relative) {
  let file = root
  for (const part of relative.split('/')) {
    ensure(part && part !== '.' && part !== '..' && !part.includes('\\'), `无效路径 ${relative}`)
    file = path.join(file, part)
    ensure(!fs.lstatSync(file, { throwIfNoEntry: false })?.isSymbolicLink(), `不允许符号链接 ${file}`)
  }
  return file
}

const source = relative => plain(bundle, `authoring/${relative}`)
const list = dir => fs.readdirSync(dir).filter(entry => entry !== '.DS_Store').sort()

export function historyFile(digest) {
  ensure(/^[a-f0-9]{64}$/u.test(digest), '无效安装摘要')
  return source(`out/installed/${digest}.json`)
}

const schema = type => JSON.parse(read(source(`schemas/${type}.schema.json`)))
const ajv = new Ajv2020({ strict: true, allErrors: true })
const triggers = schema('triggers')
const roles = triggers.$defs.agent.enum
const validateTriggers = ajv.compile(triggers)
const validateProfile = ajv.compile(schema('profile'))

function validate(test, value, file) {
  ensure(test(value), `${file} ${ajv.errorsText(test.errors, { dataVar: '' })}`)
}

function sameNames(left, right) {
  return JSON.stringify([...left].sort()) === JSON.stringify([...right].sort())
}

function inventoryNames(value, label) {
  ensure(Array.isArray(value) && value.length && value.every(name => typeof name === 'string' && /^[a-z][a-z0-9-]*$/u.test(name))
    && new Set(value).size === value.length, `清单中的${label}无效`)
  return value
}

function directoryNames(root) {
  return list(root).filter(entry => fs.statSync(plain(root, entry)).isDirectory())
}

function checkInventory(distribution) {
  ensure(inventory.version === 1, 'Lite Workflow 清单版本无效')
  const agents = inventoryNames(inventory.agents, 'Agent')
  const coreSkills = inventoryNames(inventory.skills?.core, '核心 Skill')
  const roleSkills = inventoryNames(inventory.skills?.role, '角色 Skill')
  const extensions = inventoryNames(inventory.skills?.extensions, '扩展 Skill')
  const install = distribution.installation
  const projection = install.role_vendor.projections.find(item => item.kind === 'skills')
  ensure(sameNames(agents, roles), '清单中的角色与触发器 Schema 不一致')
  ensure(sameNames(install.project.agents, agents), '分发清单中的角色与共享清单不一致')
  ensure(sameNames(list(plain(bundle, 'agents')).filter(file => file.endsWith('.toml')).map(file => file.slice(0, -5)), agents), 'agents 目录与共享清单不一致')
  ensure(roleSkills.every(skill => projection.skills.includes(skill)), 'role.yaml 的 Skill 与共享清单不一致')
  ensure(roleSkills.every(skill => directoryNames(plain(bundle, 'skills')).includes(skill)), 'skills 目录与共享清单不一致')
  ensure(sameNames(directoryNames(plain(bundle, 'software-engineering/core/skills')), coreSkills), '核心 Skill 目录与共享清单不一致')
  ensure(sameNames(directoryNames(plain(bundle, 'software-engineering/extensions/skills')), extensions), '扩展 Skill 目录与共享清单不一致')
  return { agents, coreSkills, roleSkills, extensions }
}

function filesUnder(root, dir = '') {
  return list(dir ? plain(root, dir) : root).flatMap((entry) => {
    const key = dir ? `${dir}/${entry}` : entry
    const file = plain(root, key)
    const stat = fs.statSync(file)
    if (stat.isDirectory())
      return filesUnder(root, key)
    ensure(stat.isFile(), `只允许常规文件 ${file}`)
    return [key]
  })
}

function documentAt(dir, key, routed = false) {
  const file = plain(dir, 'SKILL.md')
  const result = readRuleDocument(text(file), key, file, 'x-lw', routed)
  if (result.rules)
    validate(validateTriggers, result.rules, file)
  return result
}

function skillAt(dir, key) {
  const { file, rules, doc } = documentAt(dir, key, true)
  const assets = new Map([['SKILL.md', doc]])
  for (const rel of filesUnder(dir)) {
    if (rel === 'SKILL.md')
      continue
    ensure(rel === 'agents/openai.yaml' || /^(?:references|assets|scripts)\/[^/]/u.test(rel), `未知技能资源 ${dir}/${rel}`)
    ensure(!rel.split('/').some(p => p.startsWith('.') || p === '__pycache__'), `请移出本地文件 ${rel}`)
    assets.set(rel, fs.readFileSync(path.join(dir, rel)))
  }
  const policy = 'agents/openai.yaml'
  if (assets.has(policy)) {
    const file = path.join(dir, policy)
    ensure(yaml(read(file), file)?.policy?.allow_implicit_invocation === false, `${file} 专项技能须关闭宿主隐式调用`)
  }
  else {
    assets.set(policy, 'policy:\n  allow_implicit_invocation: false\n')
  }
  return { rules, assets, file }
}

// Only selected, repository-owned namespaces are eligible. Remote sources stay pinned.
function sharedSkills(distribution) {
  const result = new Map()
  function collect(root) {
    if (fs.existsSync(plain(root, 'SKILL.md'))) {
      const key = name(path.basename(root))
      ensure(!result.has(key), `${root} 共享技能重名 ${key}`)
      result.set(key, { ...documentAt(root, key), root })
      return
    }
    for (const part of list(root)) {
      const child = plain(root, part)
      if (fs.statSync(child).isDirectory())
        collect(child)
    }
  }
  for (const entry of distribution.provides.capabilities) {
    if (entry.includes('/'))
      continue
    const dir = plain(repository, `capabilities/${name(entry)}`)
    const file = plain(dir, 'capability.yaml')
    const capability = yaml(text(file), file)
    ensure(capability.capability_id === entry, `${file} 共享能力名称不一致`)
    for (const projection of capability.role_projections ?? []) {
      if (projection.kind === 'namespace')
        collect(plain(dir, projection.source_dir))
    }
  }
  return result
}

function routesFor(profile, distribution, core, dependencies) {
  const routes = routeTable(roles)
  const sources = new Map()
  const config = distribution.installation.project.orchestration
  ensure(config.field === 'x-lw' && config.skills.length === 0, '编排清单的 skills 随 SKILL.md 生成')
  const skills = new Map()
  const reserved = distribution.installation.distribution.required_skill_files
  const commands = distribution.installation.project.commands
  function bind(key, rules, file, owner) {
    const triggers = rules.triggers.filter(({ agent }) => !owner || profile.personal[agent] === owner)
    if (!triggers.length)
      return false
    bindRoutes(routes, key, { ...rules, triggers }, file)
    config.skills.push(key)
    const raw = text(file)
    if (owner) {
      const end = raw.indexOf('\n---\n')
      const header = yaml(raw.slice(4, end), file)
      header['x-lw'].triggers = triggers
      sources.set(key, `---\n${stringify(header, { lineWidth: 0 })}${raw.slice(end + 1)}`)
    }
    else {
      sources.set(key, raw)
    }
    return true
  }

  function select(scope, owner) {
    const dir = scope === 'common' ? plain(bundle, 'skills') : source(scope)
    const before = new Map(roles.map(role => [role, routes.get(role).size]))
    for (const key of list(dir)) {
      if (scope === 'common' && core.includes(key))
        continue
      const { rules, assets, file } = skillAt(plain(dir, name(key)), key)
      if (!bind(key, rules, file, owner))
        continue
      ensure(!Object.hasOwn(reserved, key) && !dependencies.has(key) && !commands.includes(key) && !skills.has(key), `${file} 技能重名 ${key}`)
      skills.set(key, assets)
    }
    ensure(roles.some(role => routes.get(role).size > before.get(role)), `${scope} 未匹配到可用技能`)
    if (owner) {
      for (const [role, selected] of Object.entries(profile.personal))
        ensure(selected !== owner || routes.get(role).size > before.get(role), `${scope} 未定义 ${role} 的规则`)
    }
  }
  select('common')
  for (const industry of [...profile.industries].sort())
    select(`industries/${industry}`)
  for (const owner of [...new Set(Object.values(profile.personal))].sort())
    select(`personal/${owner}`, owner)

  for (const [key, { file, rules, root }] of dependencies) {
    ensure(!commands.includes(key) && !core.includes(key), `${file} 技能重名 ${key}`)
    const files = filesUnder(root).filter(f => f !== 'SKILL.md')
    for (const expected of reserved[key] ?? [])
      ensure(files.includes(expected), `${file} 共享技能缺少 ${expected}`)
    reserved[key] = files
    if (rules)
      bind(key, rules, file)
  }
  const external = list(source('external'))
  for (const key of external) {
    const file = source(`external/${name(key)}/lw.yaml`)
    ensure(!dependencies.has(key), `${file} 自研共享技能只在 SKILL.md 中声明 x-lw`)
    ensure(Object.hasOwn(reserved, key) && config.external.includes(key), `${file} 未声明或仅允许手动调用的外部技能`)
    const sidecar = yaml(text(file), file)
    ensure(sidecar && Object.keys(sidecar).length === 1, `${file} 只允许 x-lw`)
    validate(validateTriggers, sidecar['x-lw'], file)
    bindRoutes(routes, key, sidecar['x-lw'], file)
  }
  ensure(JSON.stringify(external) === JSON.stringify(config.external), '外部技能与编排清单不一致')
  return { routes, skills, sources }
}

function checkLinks(skills, core, dependencies) {
  for (const [key, assets] of skills) {
    const doc = assets.get('SKILL.md')
    for (const [, target] of doc.matchAll(/\]\(([^\s)#]+)(?:#[^)]*)?\)/gu)) {
      if (/^[a-z]+:/iu.test(target))
        continue
      const file = path.posix.join('skills', key, target)
      const [, other, ...parts] = file.split('/')
      const present = skills.get(other)?.has(parts.join('/'))
        || (dependencies.has(other) && fs.statSync(plain(dependencies.get(other).root, parts.join('/')), { throwIfNoEntry: false })?.isFile())
        || (core.includes(`skills/${other}`) && fs.statSync(plain(bundle, file), { throwIfNoEntry: false })?.isFile())
      ensure(file.startsWith('skills/') && present, `${key}/SKILL.md 引用了未分发的文件 ${target}`)
    }
  }
}

export function build(profileName) {
  const file = source(`profiles/${name(profileName)}.yaml`)
  const profile = yaml(text(file), file)
  validate(validateProfile, profile, file)
  const shared = profileName === 'default'
  ensure(!shared || (!profile.industries.length && !Object.keys(profile.personal).length), `${file} 默认分发只允许通用能力，请使用独立配置`)
  const base = source('distribution.yaml')
  const distribution = yaml(text(base), base)
  const install = distribution.installation
  const local = install.role_vendor.projections.find(p => p.kind === 'skills').skills
  const required = install.distribution.required_skill_files
  const sorted = values => JSON.stringify([...values].sort())
  ensure(sorted(install.project.agents) === sorted(roles)
    && sorted(list(plain(bundle, 'agents'))) === sorted(roles.map(r => `${r}.toml`)), '岗位必须与分发清单一致')
  for (const key of local) {
    const doc = documentAt(plain(bundle, `skills/${name(key)}`), key)
    ensure(!doc.rules, `${doc.file} 流程入口不能加入岗位编排`)
  }
  const dependencies = sharedSkills(distribution)
  const { routes, skills, sources } = routesFor(profile, distribution, local, dependencies)
  const core = ['commands', ...local.map(key => `skills/${name(key)}`)]
  checkLinks(skills, core, dependencies)
  const outputs = new Map()
  const inputsForInstall = new Map()
  for (const script of install.project.required_scripts) {
    ensure(/^scripts\/[a-z][a-z0-9-]*\.mjs$/u.test(script.path), '安装脚本路径无效')
    const bytes = fs.readFileSync(plain(bundle, script.path))
    script.sha256 = hash(bytes)
    inputsForInstall.set(script.path, bytes)
  }
  const stats = {}
  for (const [role, rules] of routes) {
    const key = `agents/${role}.toml`
    const template = text(plain(bundle, key))
    ensure(template.startsWith(`name = "${role}"\ndescription = "`), `${key} 岗位模板格式错误`)
    inputsForInstall.set(key, template)
    const raw = renderAgentText(role, template, rules)
    outputs.set(key, raw)
    stats[role] = { triggers: rules.size, characters: toml(raw).developer_instructions.trim().length }
  }
  for (const key of install.project.orchestration.external) {
    const file = `authoring/external/${key}/lw.yaml`
    inputsForInstall.set(file, text(plain(bundle, file)))
  }

  // The default entrypoints are sources. A custom build also needs its own copy.
  const inputs = createHash('sha256')
  for (const dir of core) {
    for (const rel of filesUnder(plain(bundle, dir))) {
      if (rel.split('/').some(p => p.startsWith('.') || p === '__pycache__'))
        continue
      const key = `${dir}/${rel}`
      const bytes = fs.readFileSync(path.join(bundle, dir, rel))
      if (shared)
        inputs.update(key).update(hash(bytes))
      else
        outputs.set(key, bytes)
    }
  }
  for (const key of [...skills.keys()].sort()) {
    const assets = skills.get(key)
    local.push(key)
    required[key] = [...assets.keys()].filter(f => f !== 'SKILL.md').sort()
    for (const [rel, data] of assets)
      outputs.set(`skills/${key}/${rel}`, data)
  }
  local.sort()
  checkInventory(distribution)
  // Distinguish personalized releases without embedding the author's name.
  const digest = createHash('sha256').update(JSON.stringify(distribution))
  if (shared)
    digest.update(inputs.digest())
  for (const [key, { doc, root }] of dependencies) {
    digest.update(key).update(hash(doc))
    for (const rel of required[key])
      digest.update(rel).update(hash(fs.readFileSync(plain(root, rel))))
  }
  for (const [key, bytes] of outputs)
    digest.update(key).update(hash(bytes))
  const fingerprint = digest.digest('hex')
  if (!shared)
    distribution.role_version += `+lw.${fingerprint.slice(0, 12)}`
  outputs.set('role.yaml', stringify(distribution, { lineWidth: 0 }))
  for (const [key, bytes] of outputs) {
    if (!inputsForInstall.has(key)) {
      const skill = /^skills\/([^/]+)\/SKILL\.md$/u.exec(key)?.[1]
      inputsForInstall.set(key, sources.get(skill) ?? bytes)
    }
  }
  const prefix = `out/${profileName}/`
  return {
    root: shared ? bundle : source(`${prefix}bundles/lite-workflow`),
    ledger: source(`${shared ? '' : prefix}generated.json`),
    outputs,
    inputsForInstall,
    stats,
    routes,
    shared,
    dependencies,
    core,
    fingerprint,
  }
}

export function sync({ root, ledger, inputsForInstall, shared, fingerprint }, write) {
  // Only the bootstrap and missing invocation policies are generated in the
  // source tree. A profile export is an isolated installer input, never a host.
  const outputs = shared
    ? new Map([...inputsForInstall].filter(([key]) => key === 'role.yaml' || key.startsWith('skills/')))
    : inputsForInstall
  const saved = fs.existsSync(ledger) ? JSON.parse(read(ledger)) : {}
  const previous = saved.files ?? saved
  const current = Object.fromEntries([...outputs].map(([key, bytes]) => [key, hash(bytes)]).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0))
  const record = `${JSON.stringify({ fingerprint, files: current }, null, 2)}\n`
  const changed = []
  // Reject invalid paths and edits before replacing or pruning any generated file.
  for (const key of new Set([...Object.keys(previous), ...outputs.keys()])) {
    ensure(key === 'role.yaml' || /^agents\/[\w-]+\.toml$/u.test(key)
      || /^skills\/[a-z][a-z0-9-]*\/(?:SKILL\.md|agents\/openai\.yaml|(?:references|assets|scripts)\/.+)$/u.test(key)
      || (!shared && /^(?:commands|skills|scripts|authoring\/external)\//u.test(key)), `非法生成记录 ${key}`)
    if (shared && key.startsWith('agents/'))
      continue
    if (shared && /^skills\/(?:lite-workflow|requirement-task|requirement-flow)\//u.test(key))
      throw new Error(`不允许覆盖流程入口 ${key}`)
    const dest = plain(root, key)
    // The default skill tree is source, including all of its YAML headers.
    if (shared && key.startsWith('skills/')) {
      if (outputs.has(key) && key.endsWith('/agents/openai.yaml') && !fs.existsSync(dest))
        changed.push(key)
      continue
    }
    const actual = fs.existsSync(dest) ? hash(fs.readFileSync(dest)) : undefined
    if (current[key] === actual)
      continue
    ensure(!actual || previous[key] === actual, `生成文件有手动改动，请先核对 ${key}`)
    changed.push(key)
  }
  const stale = !fs.existsSync(ledger) || read(ledger) !== record
  if (!write) {
    ensure(!changed.length && !stale, `生成结果过期，核对后用 --write 更新 ${changed.join(' ')}`)
    return
  }
  for (const key of changed) {
    const dest = path.join(root, key)
    const dir = path.dirname(dest)
    if (outputs.has(key)) {
      fs.mkdirSync(dir, { recursive: true })
      fs.writeFileSync(dest, outputs.get(key))
    }
    else {
      fs.unlinkSync(dest)
      for (let parent = dir; parent !== root && !fs.readdirSync(parent).length; parent = path.dirname(parent))
        fs.rmdirSync(parent)
    }
  }
  if (stale)
    fs.writeFileSync(ledger, record)
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const [action = '--check', ...args] = process.argv.slice(2)
    ensure(['--preview', '--write', '--check'].includes(action) && (!args.length || (args.length === 2 && args[0] === '--profile')), 'node scripts/compile.mjs [--preview|--check|--write] [--profile NAME]')
    const result = build(args[1] ?? 'default')
    if (action === '--preview') {
      for (const [role, rules] of result.routes) {
        console.log(role)
        for (const { line } of rules.values())
          console.log(line)
      }
    }
    else {
      sync(result, action === '--write')
    }
    console.log(JSON.stringify({ action, root: result.root, agents: result.stats }))
  }
  catch (error) {
    console.error(error.message)
    process.exitCode = 1
  }
}
