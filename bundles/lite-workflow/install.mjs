import { Buffer } from 'node:buffer'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const entry = fileURLToPath(import.meta.url)
const bundle = path.dirname(entry)
const project = path.dirname(path.dirname(bundle))
const stateFile = path.join(bundle, 'install-state.json')
const inventoryFile = path.join(bundle, 'software-engineering/core/inventory.json')
const receiptRelative = '.airules/lite-workflow.json'
const hosts = {
  codex: { skills: '.agents/skills', agents: '.codex/agents', commands: '.agents/skills' },
  claude: { skills: '.claude/skills', agents: '.claude/agents', commands: '.claude/commands' },
}
const inventory = JSON.parse(fs.readFileSync(inventoryFile, 'utf8'))
const coreAgents = inventory.agents
const coreSkills = inventory.skills?.core
const roleSkills = inventory.skills?.role
const extensionSkills = inventory.skills?.extensions

const usage = '用法：node .agents/lite-workflow/install.mjs [install|verify|uninstall] [--host codex|claude|all] [--extensions]'

function fail(message) {
  throw new Error(message)
}

function parseArgs(values) {
  let action = 'install'
  let actionSet = false
  let host
  let extensions = false
  for (let index = 0; index < values.length; index++) {
    const value = values[index]
    if (['install', 'verify', 'uninstall'].includes(value)) {
      if (actionSet)
        fail(usage)
      action = value
      actionSet = true
      continue
    }
    if (value === '--extensions') {
      extensions = true
      continue
    }
    if (value === '--host') {
      const next = values[++index]
      if (!next || !['codex', 'claude', 'all'].includes(next) || host)
        fail(usage)
      host = next
      continue
    }
    if (value.startsWith('--host=')) {
      const selected = value.slice('--host='.length)
      if (host !== undefined || !selected)
        fail(usage)
      host = selected
      continue
    }
    if (!host && ['codex', 'claude', 'all'].includes(value)) {
      host = value
      continue
    }
    fail(usage)
  }
  if (host === undefined)
    host = 'all'
  if (!['codex', 'claude', 'all'].includes(host))
    fail(usage)
  return { action, host: host === 'all' ? Object.keys(hosts) : [host], extensions }
}

function assertEntry() {
  const stat = fs.lstatSync(bundle, { throwIfNoEntry: false })
  if (!stat?.isDirectory() || path.basename(bundle) !== 'lite-workflow' || path.basename(path.dirname(bundle)) !== '.agents')
    fail('请从项目根目录的 .agents/lite-workflow/install.mjs 运行安装器')
  const invoked = process.argv[1] && path.resolve(process.argv[1])
  const invokedBundle = invoked && path.dirname(invoked)
  const invokedAgents = invokedBundle && path.dirname(invokedBundle)
  if (invoked && (path.basename(invokedBundle) !== 'lite-workflow' || path.basename(invokedAgents) !== '.agents'
    || fs.lstatSync(invoked, { throwIfNoEntry: false })?.isSymbolicLink()
    || fs.lstatSync(invokedBundle, { throwIfNoEntry: false })?.isSymbolicLink()
    || fs.lstatSync(invokedAgents, { throwIfNoEntry: false })?.isSymbolicLink())) {
    fail('安装器不能通过符号链接运行')
  }
}

function relativeTarget(value) {
  const normalized = value.replaceAll(/[\\/]/g, '/')
  if (!normalized || normalized.startsWith('/') || /^[a-z]:/iu.test(normalized)
    || normalized.split('/').some(part => !part || part === '.' || part === '..' || part.includes(':'))) {
    fail(`无效的安装路径：${value}`)
  }
  return normalized
}

function targetPath(relative) {
  const safe = relativeTarget(relative)
  const target = path.join(project, ...safe.split('/'))
  if (!path.relative(project, target) || path.relative(project, target).startsWith(`..${path.sep}`) || path.isAbsolute(path.relative(project, target)))
    fail(`安装路径越界：${relative}`)
  return target
}

function hash(bytes) {
  return createHash('sha256').update(bytes).digest('hex')
}

function sortedNames(value, label) {
  if (!Array.isArray(value) || !value.length || value.some(name => typeof name !== 'string' || !/^[a-z][a-z0-9-]*$/u.test(name))
    || new Set(value).size !== value.length) {
    fail(`清单中的${label}无效`)
  }
  return [...value].sort()
}

function topLevelDirectories(root) {
  const stat = fs.lstatSync(root, { throwIfNoEntry: false })
  if (!stat?.isDirectory() || stat.isSymbolicLink())
    fail(`清单目录无效：${path.relative(bundle, root)}`)
  return fs.readdirSync(root).map((name) => {
    const file = path.join(root, name)
    const child = fs.lstatSync(file)
    if (child.isSymbolicLink() || !child.isDirectory())
      fail(`清单目录包含非目录：${path.relative(bundle, file)}`)
    return name
  }).sort()
}

function topLevelFiles(root, suffix) {
  const stat = fs.lstatSync(root, { throwIfNoEntry: false })
  if (!stat?.isDirectory() || stat.isSymbolicLink())
    fail(`清单目录无效：${path.relative(bundle, root)}`)
  return fs.readdirSync(root).map((name) => {
    const file = path.join(root, name)
    const child = fs.lstatSync(file)
    if (child.isSymbolicLink() || !child.isFile() || !name.endsWith(suffix))
      fail(`清单目录包含非${suffix}文件：${path.relative(bundle, file)}`)
    return name.slice(0, -suffix.length)
  }).sort()
}

function assertInventory() {
  if (inventory.version !== 1)
    fail('Lite Workflow 清单版本无效')
  const expectedAgents = sortedNames(coreAgents, 'Agent')
  const expectedCoreSkills = sortedNames(coreSkills, '核心 Skill')
  const expectedRoleSkills = sortedNames(roleSkills, '角色 Skill')
  const expectedExtensions = sortedNames(extensionSkills, '扩展 Skill')
  const actual = [
    ['Agent', topLevelFiles(path.join(bundle, 'software-engineering/core/agents'), '.toml'), expectedAgents],
    ['核心 Skill', topLevelDirectories(path.join(bundle, 'software-engineering/core/skills')), expectedCoreSkills],
    ['角色 Skill', topLevelDirectories(path.join(bundle, 'skills')), expectedRoleSkills],
    ['扩展 Skill', topLevelDirectories(path.join(bundle, 'software-engineering/extensions/skills')), expectedExtensions],
  ]
  for (const [label, found, expected] of actual) {
    if (JSON.stringify(found) !== JSON.stringify(expected)) {
      fail(`${label}清单与源码不一致`)
    }
  }
}

function walk(root) {
  const files = []
  function visit(directory) {
    const stat = fs.lstatSync(directory, { throwIfNoEntry: false })
    if (!stat?.isDirectory() || stat.isSymbolicLink())
      fail(`资产目录无效：${path.relative(bundle, directory)}`)
    for (const name of fs.readdirSync(directory).sort()) {
      const file = path.join(directory, name)
      const child = fs.lstatSync(file)
      if (child.isSymbolicLink())
        fail(`分发包不能包含符号链接：${path.relative(bundle, file)}`)
      if (child.isDirectory())
        visit(file)
      else if (child.isFile())
        files.push(file)
      else
        fail(`分发包包含特殊文件：${path.relative(bundle, file)}`)
    }
  }
  visit(root)
  return files
}

function sourceSkills(withExtensions) {
  assertInventory()
  const roots = [{ root: path.join(bundle, 'software-engineering/core/skills'), names: coreSkills }]
  if (withExtensions)
    roots.push({ root: path.join(bundle, 'software-engineering/extensions/skills'), names: extensionSkills })
  return roots.flatMap(({ root, names }) => names.flatMap((skill) => {
    const skillRoot = path.join(root, skill)
    return walk(skillRoot).map(source => ({
      source,
      skill,
      relative: path.relative(skillRoot, source).replaceAll(path.sep, '/'),
    }))
  }))
}

function agentFiles() {
  assertInventory()
  return coreAgents.map(name => path.join(bundle, 'software-engineering/core/agents', `${name}.toml`))
}

function readTomlAgent(file, expectedName) {
  const text = fs.readFileSync(file, 'utf8')
  const name = text.match(/^name\s*=\s*"([^"]+)"\s*$/mu)?.[1]
  const description = text.match(/^description\s*=\s*"([^"]*)"\s*$/mu)?.[1] ?? ''
  const instructions = text.match(/^developer_instructions\s*=\s*"""\r?\n([\s\S]*?)\r?\n"""\s*$/mu)?.[1]
  if (!name || name !== expectedName || instructions === undefined)
    fail(`Agent TOML 格式无效：${path.relative(bundle, file)}`)
  return `---\nname: ${name}\ndescription: ${description}\n---\n\n${instructions.trim()}\n`
}

function commandFile(host, source) {
  const name = path.basename(source, '.md')
  const body = fs.readFileSync(source, 'utf8')
  const description = '仅在用户明确调用时执行 Lite Workflow 命令。'
  if (host === 'codex') {
    return {
      relative: `${hosts.codex.skills}/${name}/SKILL.md`,
      bytes: Buffer.from(`---\nname: ${name}\ndescription: ${description}\ndisable-model-invocation: true\nuser-invocable: true\n---\n\n${body}`),
    }
  }
  return {
    relative: `${hosts.claude.commands}/${name}.md`,
    bytes: Buffer.from(`---\ndescription: ${description}\ndisable-model-invocation: true\nuser-invocable: true\n---\n\n${body}`),
  }
}

function addPlan(plan, relative, bytes) {
  if ([...plan.keys()].some(existing => existing.toLowerCase() === relative.toLowerCase()))
    fail(`安装资产重名：${relative}`)
  plan.set(relative, bytes)
}

function receiptBytes(assetPlan, selectedHosts, withExtensions) {
  const skills = [...new Set(sourceSkills(withExtensions).map(item => item.skill))].sort()
  const agents = [...coreAgents].sort()
  const commands = walk(path.join(bundle, 'commands'))
    .filter(file => file.endsWith('.md'))
    .map(file => path.basename(file, '.md'))
    .sort()
  const files = {}
  for (const [relative, bytes] of assetPlan) {
    const digest = hash(bytes)
    files[relative] = digest
    if (relative.startsWith('.agents/') || relative.startsWith('.claude/'))
      files[relative.slice('.agents/'.length)] = digest
  }
  return Buffer.from(`${JSON.stringify({
    format: 1,
    role: 'lite-workflow',
    version: '0.24.0',
    hosts: selectedHosts,
    assets: { skills, agents, commands, localSkills: [] },
    configs: {},
    files,
    created: [],
  }, null, 2)}\n`)
}

function projectPlan(selectedHosts, withExtensions) {
  const plan = planFiles(selectedHosts, withExtensions)
  addPlan(plan, receiptRelative, receiptBytes(plan, selectedHosts, withExtensions))
  return plan
}

function planFiles(selectedHosts, withExtensions) {
  const plan = new Map()
  for (const host of selectedHosts) {
    const layout = hosts[host]
    for (const item of sourceSkills(withExtensions)) {
      const relative = `${layout.skills}/${item.skill}/${item.relative}`
      addPlan(plan, relative, fs.readFileSync(item.source))
    }
    for (const file of agentFiles()) {
      const name = path.basename(file, '.toml')
      const target = host === 'codex' ? `${layout.agents}/${name}.toml` : `${layout.agents}/${name}.md`
      const rendered = readTomlAgent(file, name)
      addPlan(plan, target, host === 'codex' ? fs.readFileSync(file) : Buffer.from(rendered))
    }
    for (const file of walk(path.join(bundle, 'commands'))) {
      const relative = path.relative(path.join(bundle, 'commands'), file).replaceAll(path.sep, '/')
      if (!relative.endsWith('.md'))
        continue
      const commandSource = path.join(bundle, 'commands', relative)
      const commandName = path.basename(commandSource, '.md')
      const command = commandFile(host, commandSource)
      if (host === 'codex' && plan.has(command.relative)) {
        // shortcut: a command sharing a core skill name uses that skill's canonical Codex path; add a command namespace when distinct bodies are required.
        continue
      }
      addPlan(plan, command.relative, command.bytes)
      if (host === 'codex')
        addPlan(plan, `${hosts.codex.skills}/${commandName}/agents/openai.yaml`, Buffer.from('policy:\n  allow_implicit_invocation: false\n'))
    }
  }
  return plan
}

function readState() {
  assertSafeParents(path.relative(project, stateFile))
  const stat = fs.lstatSync(stateFile, { throwIfNoEntry: false })
  if (!stat)
    return undefined
  if (stat.isSymbolicLink() || !stat.isFile())
    fail('安装状态文件不能是符号链接或目录')
  const text = fs.readFileSync(stateFile, 'utf8')
  if (!text)
    fail('安装状态文件无效，请移走后重新安装')
  try {
    const state = JSON.parse(text)
    if (state?.version !== 1 || !Array.isArray(state.hosts) || !state.hosts.every(host => Object.hasOwn(hosts, host))
      || typeof state.extensions !== 'boolean'
      || !state.files || typeof state.files !== 'object' || Array.isArray(state.files)) {
      fail('安装状态文件无效，请移走后重新安装')
    }
    Object.defineProperty(state, '_digest', { value: hash(Buffer.from(text)) })
    return state
  }
  catch (error) {
    if (error instanceof SyntaxError)
      fail('安装状态文件无效，请移走后重新安装')
    throw error
  }
}

function assertStateUnchanged(previous) {
  const stat = fs.lstatSync(stateFile, { throwIfNoEntry: false })
  if (!stat)
    return
  if (!previous || previous._digest !== hash(fs.readFileSync(stateFile)))
    fail('安装状态文件已被修改，请移走后重新安装')
}

function currentBytes(target) {
  assertSafeParents(path.relative(project, target))
  const stat = fs.lstatSync(target, { throwIfNoEntry: false })
  if (!stat)
    return undefined
  if (!stat.isFile() || stat.isSymbolicLink())
    fail(`目标路径不是普通文件，已保留：${path.relative(project, target)}`)
  return fs.readFileSync(target)
}

function assertSafeParents(relative) {
  let current = project
  for (const part of relativeTarget(relative).split('/').slice(0, -1)) {
    current = path.join(current, part)
    const stat = fs.lstatSync(current, { throwIfNoEntry: false })
    if (stat && (!stat.isDirectory() || stat.isSymbolicLink()))
      fail(`目标目录不安全，已保留：${path.relative(project, current)}`)
  }
}

function writeFile(target, bytes) {
  const existing = fs.lstatSync(target, { throwIfNoEntry: false })
  if (existing?.isSymbolicLink() || (existing && !existing.isFile()))
    fail(`目标路径不是普通文件，已保留：${path.relative(project, target)}`)
  assertSafeParents(path.relative(project, target))
  fs.mkdirSync(path.dirname(target), { recursive: true })
  const temporary = `${target}.tmp-${process.pid}`
  fs.writeFileSync(temporary, bytes, { mode: 0o644, flag: 'wx' })
  if (process.platform === 'win32' && existing?.isFile()) {
    fs.copyFileSync(temporary, target)
    fs.unlinkSync(temporary)
  }
  else {
    fs.renameSync(temporary, target)
  }
}

function applyPlan(plan, previous) {
  const stale = []
  // Check every destination before writing any file so one conflict cannot leave
  // an otherwise successful upgrade half-applied.
  for (const [relative, bytes] of plan) {
    const target = targetPath(relative)
    const current = currentBytes(target)
    const oldHash = previous?.files[relative]
    if (current && oldHash && hash(current) !== oldHash)
      fail(`文件已被修改，已保留：${relative}`)
    if (current && !oldHash)
      fail(`存在未受管文件，已保留：${relative}`)
  }
  for (const [relative, expected] of Object.entries(previous?.files ?? {})) {
    if (plan.has(relative))
      continue
    const target = targetPath(relative)
    const current = currentBytes(target)
    if (!current)
      continue
    if (hash(current) !== expected)
      fail(`文件已被修改，已保留：${relative}`)
    stale.push([relative, target])
  }
  for (const [relative, bytes] of plan) {
    const target = targetPath(relative)
    const current = currentBytes(target)
    if (!current || !current.equals(bytes))
      writeFile(target, bytes)
  }
  for (const [relative, target] of stale) {
    assertSafeParents(path.relative(project, target))
    fs.unlinkSync(target)
    prune(relative)
  }
}

function prune(relative) {
  let directory = path.dirname(targetPath(relative))
  const stop = path.resolve(bundle)
  while (path.resolve(directory) !== stop && path.resolve(directory).startsWith(`${path.resolve(project)}${path.sep}`)) {
    const stat = fs.lstatSync(directory, { throwIfNoEntry: false })
    if (!stat || !stat.isDirectory() || stat.isSymbolicLink() || fs.readdirSync(directory).length)
      break
    fs.rmdirSync(directory)
    directory = path.dirname(directory)
  }
}

function checkPlan(plan, state) {
  const expected = new Map(Object.entries(state.files))
  for (const [relative, bytes] of plan) {
    const target = targetPath(relative)
    const current = currentBytes(target)
    if (!current || hash(current) !== hash(bytes) || expected.get(relative) !== hash(current))
      fail(`文件与安装清单不符：${relative}`)
    expected.delete(relative)
  }
  if (expected.size)
    fail(`安装文件缺失或参数不一致：${[...expected.keys()][0]}`)
}

function install(selectedHosts, extensions) {
  const previous = readState()
  assertStateUnchanged(previous)
  const installedHosts = [...new Set([...(previous?.hosts ?? []), ...selectedHosts])]
  const withExtensions = Boolean(previous?.extensions || extensions)
  const plan = projectPlan(installedHosts, withExtensions)
  applyPlan(plan, previous)
  const files = Object.fromEntries([...plan].map(([relative, bytes]) => [relative, hash(bytes)]))
  writeFile(stateFile, Buffer.from(`${JSON.stringify({ version: 1, hosts: installedHosts, extensions: withExtensions, files }, null, 2)}\n`))
  checkPlan(plan, { files })
  console.log(`已安装 lite-workflow（${installedHosts.join('、')}）`)
}

function verify(selectedHosts, extensions) {
  const state = readState()
  if (!state)
    fail('未找到安装状态，请先运行 install')
  const actualHosts = selectedHosts.filter(host => state.hosts.includes(host))
  if (!actualHosts.length)
    fail('指定宿主没有安装 lite-workflow')
  const withExtensions = state.extensions || extensions
  const plan = planFiles(actualHosts, withExtensions)
  addPlan(plan, receiptRelative, receiptBytes(planFiles(state.hosts, withExtensions), state.hosts, withExtensions))
  checkPlan(plan, {
    files: Object.fromEntries(Object.entries(state.files).filter(([name]) => name === receiptRelative
      || actualHosts.some(host => name.startsWith(`${hosts[host].skills}/`) || name.startsWith(`${hosts[host].agents}/`) || name.startsWith(`${hosts[host].commands}/`)))),
  })
  console.log('lite-workflow 校验通过')
}

function uninstall(selectedHosts) {
  const state = readState()
  if (!state)
    fail('未找到安装状态，请先运行 install')
  const removeHosts = selectedHosts.filter(host => state.hosts.includes(host))
  if (!removeHosts.length)
    fail('指定宿主没有安装 lite-workflow')
  const hostsLeft = state.hosts.filter(host => !removeHosts.includes(host))
  const plan = hostsLeft.length ? projectPlan(hostsLeft, state.extensions) : new Map()
  applyPlan(plan, state)
  if (hostsLeft.length) {
    const files = Object.fromEntries([...plan].map(([relative, bytes]) => [relative, hash(bytes)]))
    writeFile(stateFile, Buffer.from(`${JSON.stringify({ ...state, hosts: hostsLeft, files }, null, 2)}\n`))
  }
  else {
    fs.unlinkSync(stateFile)
  }
  console.log(`已卸载 lite-workflow（${removeHosts.join('、')}）`)
}

function main() {
  assertEntry()
  const { action, host, extensions } = parseArgs(process.argv.slice(2))
  if (action === 'install')
    install(host, extensions)
  else if (action === 'verify')
    verify(host, extensions)
  else
    uninstall(host)
}

if (process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(entry)) {
  try {
    main()
  }
  catch (error) {
    console.error(error instanceof Error ? error.message : error)
    process.exitCode = 1
  }
}
