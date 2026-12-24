import type { ConfigEdit } from './project-mcp.js'
import type { CommonSpec, CommonTool, Memory } from './types/manifest.js'
import type { PlannedAsset } from './types/vendor-staging.js'
import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { readConfig } from './project-mcp.js'
import { requireRoleName } from './role-assets.js'
import { compareSemver } from './semver.js'

export interface PreparedCommon {
  spec: CommonSpec
  assets: PlannedAsset[]
}

export interface CommonRecord extends CommonSpec {
  hosts: string[]
  explicitHosts: string[]
  createdConfig?: boolean
  addedIgnore?: boolean
  checks: ReturnType<typeof checkTools>
}

export function memoryName(value: unknown): Memory {
  if (value !== 'hindsight' && value !== 'basic-memory')
    throw new Error('Expected --memory hindsight|basic-memory')
  return value
}

export function requireCommonVersion(version: string, range: string, role: string) {
  if (!/^[~^]?\d+\.\d+\.\d+$/u.test(range))
    throw new Error(`Invalid Common version range for ${role}`)
  const minimum = range.replace(/^[~^]/u, '')
  const parts = minimum.split('.')
  const prefix = range.startsWith('~')
    ? 2
    : range.startsWith('^')
      ? (parts[0] !== '0' ? 1 : parts[1] !== '0' ? 2 : 3)
      : 3
  if (compareSemver(version, minimum) < 0 || parts.slice(0, prefix).some((n, i) => n !== version.split('.')[i]))
    throw new Error(`${role} requires Common ${range}, found ${version}. No changes applied.`)
}

export function commonSkillPath(spec: CommonSpec, name: string) {
  requireRoleName(name)
  if (spec.groups.development.includes(name))
    return `development/skills/${name}`
  if (spec.groups.memory.includes(name))
    return `memory/${memoryName(spec.memory)}/skills/${name}`
  return `skills/${name}`
}

export function validateCommon(spec: CommonSpec, skills: string[]) {
  const expected = Object.values(spec.groups).flat().map(requireRoleName).sort()
  const tools = ['codegraph', 'context-mode', 'context7', 'ast-grep', 'ego-browser', memoryName(spec.memory)]
  if (new Set(expected).size !== expected.length || JSON.stringify([...skills].sort()) !== JSON.stringify(expected)
    || tools.sort().join() !== Object.keys(spec.tools).sort().join()) {
    throw new Error(`Common tools or skills differ from the declared list for ${spec.memory}`)
  }
}

function run(command: string, args: string[]) {
  const result = spawnSync(command, args, {
    cwd: os.tmpdir(),
    encoding: 'utf8',
    timeout: 3000,
    maxBuffer: 256 * 1024,
    windowsHide: true,
    env: { ...process.env, NO_COLOR: '1', NODE_OPTIONS: '', NODE_PATH: '', CODEGRAPH_TELEMETRY: '0' },
  })
  if (!result.error && result.status === 0)
    return `${result.stdout}\n${result.stderr}`.trim()
}

function detect(command: string) {
  return run(command, ['--version'])?.match(/\bv?(\d+\.\d+\.\d+(?:\.\d+)?)\b/u)?.[1]
}

function checkHindsight(tool: CommonTool): ToolCheck {
  const source = 'http://localhost:8888/mcp/'
  if (tool.url !== source)
    return { ready: false, source: tool.url ?? tool.source, message: '请在宿主中核对自定义端点和授权' }
  // No workspace data, credentials or user-configured URL is sent by this probe.
  const status = run(process.execPath, ['-e', `fetch("${source}", {
    method: "POST", redirect: "error", signal: AbortSignal.timeout(1500),
    headers: { "Content-Type": "application/json", Accept: "application/json, text/event-stream" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "initialize",
      params: { protocolVersion: "2025-03-26", capabilities: {}, clientInfo: { name: "airules", version: "1.0.0" } } })
  }).then(async r => {
    if (!r.ok) return console.log(r.status)
    const text = await r.text()
    const data = text.split("\\n").find(line => line.startsWith("data:"))
    const reply = JSON.parse(data ? data.slice(5) : text)
    if (reply.id === 1 && reply.result?.serverInfo) {
      const version = String(reply.result.serverInfo.version)
      console.log(/^v?[0-9.]+$/.test(version) ? "ok " + version : "ok")
    }
  }).catch(() => process.exit(1))`])
  const [result, version] = (status ?? '').split(' ')
  return { source, version, ready: result === 'ok', message: result === 'ok' ? 'MCP 已响应，需宿主授权' : `服务未就绪或未授权 (${status || 'localhost:8888'})` }
}

export function registeredMemory(root: string) {
  const identity = `airules-${createHash('sha256').update(root).digest('hex').slice(0, 16)}`
  for (const dir of ['.airules/memory-superpowers', '.airules/local/basic-memory']) {
    const file = path.join(root, dir, 'registration.json')
    if (!fs.lstatSync(file, { throwIfNoEntry: false })?.isFile() || fs.realpathSync(file) !== file)
      continue
    try {
      const saved = JSON.parse(fs.readFileSync(file, 'utf8'))
      const relative = path.relative(root, saved.memory)
      return saved.identity === identity && !!relative && !relative.startsWith('..') && !path.isAbsolute(relative)
        && fs.statSync(saved.memory).isDirectory()
    }
    catch {
      return false
    }
  }
  return false
}

interface ToolCheck {
  ready: boolean
  source: string
  version?: string
  command?: string
  args?: string[]
  message: string
}

function checkTool(id: string, tool: CommonTool, root: string): ToolCheck {
  // Only probe known executables. Project records are data, never commands to execute.
  if (id === 'hindsight')
    return checkHindsight(tool)
  const command = ({ 'codegraph': 'codegraph', 'context-mode': 'context-mode', 'context7': 'context7-mcp', 'ast-grep': 'ast-grep', 'ego-browser': 'ego-browser', 'basic-memory': 'uv' } as Record<string, string>)[id]
  if (!command || command !== tool.command)
    throw new Error(`Unexpected tool: ${id}`)
  const version = detect(command)
  const installed = version && compareSemver(version.split('.').slice(0, 3).join('.'), tool.minimum ?? tool.version) >= 0
  if (!installed && !tool.source.startsWith('https://')) {
    const pinned = `${tool.source}@${tool.version}`
    const args = id === 'ast-grep' ? ['-y', '--package', pinned, command] : ['-y', pinned, ...tool.args!]
    return { ready: false, version, source: pinned, command: 'npx', args, message: '本机版本未就绪，已配置按需加载，需网络或缓存' }
  }
  let message = installed ? '命令可用' : `请安装 ${command} >= ${tool.minimum ?? tool.version}`
  let ready = !!installed
  if (installed && id === 'codegraph') {
    ready = false
    if (fs.existsSync(path.join(root, '.codegraph/codegraph.db'))) {
      const status = run(command, ['status', '--json', root])
      if (status) {
        try {
          const index = JSON.parse(status)
          ready = index.initialized === true && !!index.lastIndexed && !index.worktreeMismatch
        }
        catch {
          // A CLI that cannot report the project's index is not ready.
        }
      }
    }
    message = ready ? '索引可用' : '项目索引未就绪，请检查 codegraph status 或运行 codegraph init'
  }
  if (installed && id === 'basic-memory') {
    ready = !!registeredMemory(root)
    message = ready ? '已登记本地库，需宿主授权' : 'uv 可用，首次调用时初始化本地库'
  }
  return { ready, version, source: installed ? 'PATH' : tool.source, command, args: tool.args, message }
}

export function checkTools(spec: CommonSpec, root: string) {
  return Object.fromEntries(Object.entries(spec.tools).map(([id, tool]) => [id, checkTool(id, tool, root)]))
}

export function commonServers(record: CommonRecord) {
  const servers: Record<string, unknown> = {}
  for (const [id, spec] of Object.entries(record.tools)) {
    if (spec.url) {
      servers[id] = { type: 'http', url: spec.url }
    }
    else if (spec.args) {
      const { command, args } = record.checks[id]
      servers[id] = { command, args }
    }
  }
  return servers
}

export function reportTools(record: CommonRecord, checks = record.checks) {
  for (const [id, check] of Object.entries(checks)) {
    const tool = record.tools[id]
    const version = check.version ? `${tool.command === 'uv' ? 'uv ' : ''}${check.version}` : `${tool.version} (target)`
    console.log(`  ${check.ready ? '✓' : '!'} ${id}  ${version}  ${check.source}  ${check.message}`)
    if (id === 'ast-grep' && check.command === 'npx')
      console.log(`    npx ${check.args!.join(' ')} --help`)
  }
  console.log('  MCP 授权和外部凭据需在所选宿主中确认。浏览器只在测试时启动。')
}

export function commonConfig(root: string, previous?: CommonRecord, record?: CommonRecord) {
  const edits: ConfigEdit[] = []
  const config = '.airules/config.yaml'
  const initial = 'airules:\n  schema: 3\n'
  const existing = readConfig(root, config)
  const ignore = '.airules/.gitignore'
  const rules = readConfig(root, ignore)
  const local = '\n# AIRules local installation\n/common/\n/bundles/\n/shared/\n/local/\n/common.json\n/matt.json\n/lite-workflow.json\n/trellis.json\n/moluoxixi.json\n/superpowers.json\n/moluoxixi.packages/\n/lite-workflow.runtime/\n'
  if (record) {
    if (existing === undefined) {
      edits.push({ relative: config, after: initial })
      record.createdConfig = true
    }
    else if (previous?.createdConfig && existing === initial) {
      record.createdConfig = true
    }
    if (!rules?.includes(local)) {
      edits.push({ relative: ignore, before: rules, after: (rules ?? '') + local })
      record.addedIgnore = true
    }
    else if (previous?.addedIgnore) {
      record.addedIgnore = true
    }
  }
  else {
    if (previous?.createdConfig && existing === initial)
      edits.push({ relative: config, before: initial })
    if (previous?.addedIgnore && rules?.includes(local) && !fs.existsSync(path.join(root, '.airules/local')))
      edits.push({ relative: ignore, before: rules, after: rules.replace(local, '') || undefined })
  }
  return edits
}
