import fs from 'node:fs'
import path from 'node:path'
import { parse } from 'smol-toml'
import { isPathInside } from './canonical-path.js'
import { findHostConfig, isCurrentUserHome, resolveHostPaths } from './hosts.js'
import { projectHost } from './project-hosts.js'
import { hasProjectServer, readConfig } from './project-mcp.js'
import { assertProjectionDirectory } from './skill-projection.js'

interface Settings {
  serverMode?: string
  apiUrl?: string
  optInOnly?: boolean
  optInPaths?: string[]
  disabled?: boolean
  mcpServerName?: string
  harnesses?: Record<string, { disabled?: boolean, optInOnly?: boolean, mapPathToBank?: Record<string, string> }>
  mapPathToBank?: Record<string, string>
  airulesManagedPaths?: Record<string, string>
}

function configFile(home: string, root: string) {
  const dir = path.join(home, '.hindsight')
  const override = isCurrentUserHome(home) && process.env.HINDSIGHT_CONFIG
  const file = override || path.join(dir, 'coding-agent.json')
  assertProjectionDirectory(path.dirname(file))
  if (!path.isAbsolute(file) || !isPathInside(dir, file) || isPathInside(root, file))
    throw new Error('HINDSIGHT_CONFIG must be a user file under ~/.hindsight, outside the project')
  return file
}

function settings(raw?: string): Settings {
  if (raw === undefined)
    return {}
  try {
    const data = JSON.parse(raw)
    if (data && typeof data === 'object' && !Array.isArray(data)
      && [data.mapPathToBank, data.airulesManagedPaths].every(map => map === undefined
        || (map && typeof map === 'object' && !Array.isArray(map)
          && Object.values(map).every(value => typeof value === 'string' && value.trim())))) {
      return data
    }
  }
  catch {
    // JSON parser errors may contain user credentials.
  }
  throw new Error('Invalid Hindsight user configuration or path map, preserved')
}

// Match the plugin's lexical path boundaries without following aliases in user mappings.
function coversProject(key: string, root: string, home: string) {
  const dir = key === '~' || key.startsWith('~/') ? path.join(home, key.slice(1)) : key
  if (!path.isAbsolute(dir))
    return false
  const relative = path.relative(dir.normalize(), root.normalize())
  return relative !== '..' && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative)
}

function hasMapping(data: Settings, root: string, home: string) {
  return Object.keys(data.mapPathToBank ?? {}).some(key => coversProject(key, root, home))
}

// Only this user-side record establishes ownership. A cloned receipt cannot authorize a path.
export function setHindsightProject(home: string, root: string, enable: boolean) {
  const file = configFile(home, root)
  const dir = path.dirname(file)
  const name = path.basename(file)
  const before = readConfig(dir, name)
  const data = settings(before)
  const original = JSON.stringify(data)
  const owned = data.airulesManagedPaths?.[root]
  if (enable) {
    data.serverMode ??= 'self-hosted'
    if (data.serverMode === 'self-hosted')
      data.apiUrl ??= 'http://localhost:8888'
    data.optInOnly = true
    if (!hasMapping(data, root, home)) {
      const bank = `coding-agent::${path.basename(root).normalize()}`
      if (Object.values(data.mapPathToBank ?? {}).includes(bank))
        throw new Error('Hindsight bank name already used. Set a distinct mapPathToBank entry for this project.')
      data.mapPathToBank ??= {}
      data.airulesManagedPaths ??= {}
      data.mapPathToBank[root] = bank
      data.airulesManagedPaths[root] = bank
    }
  }
  else if (owned) {
    if (data.mapPathToBank?.[root] === owned)
      delete data.mapPathToBank[root]
    delete data.airulesManagedPaths![root]
    if (!Object.keys(data.airulesManagedPaths!).length)
      delete data.airulesManagedPaths
  }
  if (JSON.stringify(data) === original)
    return
  fs.mkdirSync(dir, { mode: 0o700, recursive: true })
  const lock = `${file}.airules.lock`
  fs.mkdirSync(lock, { mode: 0o700 })
  try {
    const next = path.join(lock, 'next')
    fs.writeFileSync(next, `${JSON.stringify(data, null, 2)}\n`, { mode: 0o600, flag: 'wx' })
    assertProjectionDirectory(dir)
    if (readConfig(dir, name) !== before)
      throw new Error('Hindsight configuration changed during installation. Retry.')
    fs.renameSync(next, file)
  }
  finally {
    fs.rmSync(lock, { recursive: true, force: true })
  }
}

function hostIssue(home: string, id: string, name: string) {
  const codex = id === 'codex'
  const paths = resolveHostPaths(findHostConfig(id)!, home)
  const override = !codex && isCurrentUserHome(home) && process.env.CLAUDE_CONFIG_DIR
  const hostHome = override ? path.resolve(override) : paths.hostHome
  const config = readConfig(override ? hostHome : paths.mcpHome, paths.mcp!.fileName) ?? ''
  const doc = codex ? parse(config) : JSON.parse(config || '{}')
  if (codex && (doc.features?.hooks ?? doc.features?.codex_hooks) !== true)
    return '请在当前 CODEX_HOME 的 [features] 开启 hooks = true'
  const server = doc[paths.mcp!.serversKey]?.[name]
  const dist = path.join(home, '.hindsight/coding-agents/dist')
  if (server?.enabled === false || server?.url || !/^(?:node|node\.exe)$/iu.test(path.basename(server?.command ?? ''))
    || server.args?.[0] !== path.join(dist, 'mcp-server.js') || server.env?.HINDSIGHT_MCP_HARNESS !== (codex ? 'codex' : 'claude-code')) {
    return '缺少官方 stdio MCP'
  }
  const { hooks, disableAllHooks } = JSON.parse(readConfig(hostHome, codex ? 'hooks.json' : 'settings.json') ?? '{}')
  if (disableAllHooks)
    return '宿主已禁用 Hooks'
  for (const [event, suffix] of Object.entries({ SessionStart: '-sessionstart', UserPromptSubmit: '', Stop: '-stop' })) {
    const entry = path.join(dist, `${id + suffix}-hook.js`)
    const commands = ['node', process.execPath, `"${process.execPath}"`].map(node => `${node} "${entry}"`)
    if (!fs.existsSync(entry) || !hooks?.[event]?.some((group: { hooks?: { type: string, command: string }[] }) =>
      group.hooks?.some(hook => hook.type === 'command' && commands.includes(hook.command)))) {
      return `缺少 ${event}`
    }
  }
  const skills = codex ? path.join(home, '.agents') : hostHome
  if (!fs.existsSync(path.join(skills, 'skills/hindsight-coding-agent/SKILL.md')))
    return '缺少 hindsight-coding-agent 技能'
}

export function hindsightStatus(home: string, root: string, hosts: string[]) {
  const source = '@vectorize-io/hindsight-coding-agents'
  try {
    const file = configFile(home, root)
    const data = settings(readConfig(path.dirname(file), path.basename(file)))
    const issues: string[] = []
    const allowed = hasMapping(data, root, home) || data.optInPaths?.some(key => coversProject(key, root, home))
    if (data.optInOnly !== true || !allowed)
      issues.push('未确认白名单，请显式使用 --memory hindsight')
    if (data.disabled)
      issues.push('用户已禁用 Hindsight')
    const name = data.mcpServerName ?? 'hindsight'
    const runtime = path.join(home, '.hindsight/coding-agents')
    const pkg = JSON.parse(readConfig(runtime, 'package.json') ?? '{}')
    for (const id of hosts) {
      const harness = id === 'codex' ? id : 'claude-code'
      const override = data.harnesses?.[harness]
      if (override?.disabled || override?.optInOnly === false || override?.mapPathToBank)
        issues.push(`${harness} 存在宿主级覆盖，请核对白名单和启用状态`)
      if (hasProjectServer(root, projectHost(id), name))
        issues.push(`${id} 项目有同名 MCP，已保留，请核对`)
      const issue = pkg.name !== source || !fs.existsSync(path.join(runtime, 'dist/mcp-server.js'))
        ? '缺少官方运行时'
        : hostIssue(home, id, name)
      if (issue)
        issues.push(`${id} ${issue}，核对 npx ${source} install ${harness}`)
    }
    return { source, version: pkg.version, ready: !issues.length, message: issues.join('。') || '白名单、Hooks、stdio MCP、伴随技能已配置，需在新会话核实服务' }
  }
  catch {
    return { source, ready: false, message: '无法核对用户配置，请检查 Hindsight 和所选宿主配置' }
  }
}
