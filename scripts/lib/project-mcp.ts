import type { ProjectHost } from './project-hosts.js'
import type { McpServerOwner } from './types/mcp.js'
import type { VendorStagingPlan } from './types/vendor-staging.js'
import fs from 'node:fs'
import path from 'node:path'
import { parse, stringify } from 'smol-toml'
import { hashCanonicalJson as hash } from './core/canonical-json.js'
import { loadMcpCatalog, mergeMcpServer, readMcpServerFile, validateMcpServerNames } from './mcp-catalog.js'

type Servers = Record<string, unknown>
export interface McpState {
  created: boolean
  addedSection: boolean
  servers: Record<string, { hash: string, managed: boolean, block?: string }>
}

export interface ConfigEdit {
  relative: string
  before?: string
  after?: string
}

export function projectServers(plan: VendorStagingPlan) {
  const owners = new Map<string, McpServerOwner>()
  for (const asset of plan.assets) {
    if (asset.kind !== 'mcp-file')
      continue
    const catalog = loadMcpCatalog(asset.source)
    if (catalog.setup.length || asset.setup.length)
      throw new Error(`Project MCP cannot run user setup: ${asset.origin}`)
    for (const [name, server] of Object.entries(catalog.servers))
      mergeMcpServer(owners, name, { server, setup: [] }, asset.origin)
  }
  if (plan.roleMcpPath) {
    for (const [name, server] of Object.entries(readMcpServerFile(plan.roleMcpPath)))
      mergeMcpServer(owners, name, { server, setup: [] }, plan.roleMcpPath)
  }
  return Object.fromEntries([...owners].map(([name, { server }]) => [name, server]))
}

function record(value: unknown): value is Servers {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}

function render(host: ProjectHost, name: string, server: unknown, root: string) {
  if (!/^[\w.-]+$/u.test(name) || !record(server))
    throw new Error(`Invalid project MCP server: ${name}`)
  const { type, ...fields } = server
  const transport = server.url ? 'http' : 'stdio'
  if ((type && type !== transport) || !!server.command === !!server.url
    || typeof (server.url ?? server.command) !== 'string') {
    throw new Error(`Unsupported project MCP transport: ${name} (${host.id})`)
  }
  if (Array.isArray(fields.args))
    fields.args = fields.args.map(arg => typeof arg === 'string' ? arg.replaceAll('$' + '{workspaceFolder}', () => root) : arg)
  if (host.mcp.format === 'json')
    return { type: transport, ...fields }
  if (transport === 'http' && fields.headers !== undefined) {
    fields.http_headers = fields.headers
    delete fields.headers
  }
  return fields
}

function decode(host: ProjectHost, text: string) {
  const { path: file, format, key } = host.mcp
  try {
    const doc: unknown = !text.trim() ? {} : format === 'json' ? JSON.parse(text) : parse(text)
    if (!record(doc) || (Object.hasOwn(doc, key) && !record(doc[key])))
      throw new Error('Invalid server table')
    const servers = (doc[key] ?? {}) as Servers
    validateMcpServerNames(servers, file)
    return { doc, servers }
  }
  catch (cause) {
    throw new Error(`Invalid project MCP configuration, preserved: ${file}`, { cause })
  }
}

export function readConfig(root: string, relative: string): string | undefined {
  const file = path.join(root, relative)
  const stat = fs.lstatSync(file, { throwIfNoEntry: false })
  if (!stat)
    return
  if (!stat.isFile())
    throw new Error(`Project configuration must be a plain file: ${file}`)
  return fs.readFileSync(file, 'utf8')
}

export function hasProjectServer(root: string, host: ProjectHost, name: string) {
  const text = readConfig(root, host.mcp.path)
  return !!text && Object.hasOwn(decode(host, text).servers, name)
}

function marker(name: string) {
  return { start: `\n# AIRules MCP ${name} begin\n`, end: `# AIRules MCP ${name} end\n` }
}

function findBlock(text: string, name: string) {
  const { start, end } = marker(name)
  const first = text.indexOf(start)
  const last = text.indexOf(end)
  if (first < 0 || last <= first || first !== text.lastIndexOf(start) || last !== text.lastIndexOf(end))
    throw new Error(`Missing or ambiguous project MCP block, preserved: ${name}`)
  return text.slice(first, last + end.length)
}

export function verifyMcp(root: string, host: ProjectHost, state: McpState) {
  const file = host.mcp.path
  const text = readConfig(root, file)
  if (text === undefined || !record(state) || !record(state.servers)
    || typeof state.created !== 'boolean' || typeof state.addedSection !== 'boolean') {
    throw new Error(`Missing or invalid project MCP configuration: ${file}`)
  }
  const { servers } = decode(host, text)
  validateMcpServerNames(state.servers, file)
  for (const [name, item] of Object.entries(state.servers)) {
    if (!/^[\w.-]+$/u.test(name) || !Object.hasOwn(servers, name)
      || typeof item?.managed !== 'boolean' || hash(servers[name]) !== item.hash
      || (host.mcp.format === 'toml' && item.managed && hash(findBlock(text, name)) !== item.block)) {
      throw new Error(`Project MCP missing or modified, preserved: ${file}#${name}`)
    }
  }
}

// The previous initializer had no MCP receipt. Only detach its exact server
// when both the original launcher and the local notebook binding were verified.
export function legacyMemoryEdit(root: string, host: ProjectHost, registered: boolean): ConfigEdit | undefined {
  const { path: relative, format } = host.mcp
  const before = readConfig(root, relative)
  if (!before)
    return
  const { doc, servers } = decode(host, before)
  const name = 'airules-memory'
  if (!Object.hasOwn(servers, name))
    return
  const launcher = path.join(root, host.skills, 'memory-superpowers/scripts/project.py')
  const args = ['run', launcher, 'bm', '--project', root, 'mcp']
  const error = new Error(`Unknown or modified legacy memory connection, preserved: ${relative}#${name}`)
  if (!registered || hash(servers[name]) !== hash({ command: 'uv', args }))
    throw error
  if (format === 'json') {
    delete servers[name]
    return { relative, before, after: `${JSON.stringify(doc, null, 2)}\n` }
  }
  const newline = before.includes('\r\n') ? '\r\n' : '\n'
  const list = args.map(arg => JSON.stringify(arg)).join(', ').replace(/[^\x20-\x7E]/gu, char =>
    char.split('').map(c => `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`).join(''))
  const block = ['', '[mcp_servers.airules-memory]', 'command = "uv"', `args = [${list}]`, ''].join(newline)
  if (!before.includes(block))
    throw error
  const after = before.replace(block, '')
  delete servers[name]
  if (hash(decode(host, after).servers) !== hash(servers))
    throw error
  return { relative, before, after }
}

// Each receipt records only digests and ownership. Borrowed servers are never
// removed. A shared server stays until its last bundle is removed.
export function planMcp(root: string, host: ProjectHost, desired: Servers, prior: McpState | undefined, peers: McpState[]) {
  const { path: relative, format, key } = host.mcp
  const before = readConfig(root, relative)
  let text = before ?? ''
  const { doc, servers } = decode(host, text)
  const initial = prior ?? peers[0]
  const state: McpState = {
    created: initial?.created ?? (before === undefined),
    addedSection: initial?.addedSection ?? !Object.hasOwn(doc, key),
    servers: {},
  }
  const entries = Object.entries(desired).map(([name, server]) => [name, render(host, name, server, root)] as const)
  const wanted = Object.fromEntries(entries)
  let changed = false
  for (const [name, item] of Object.entries(prior?.servers ?? {})) {
    if (!item.managed || peers.some(p => Object.hasOwn(p.servers, name))
      || (Object.hasOwn(wanted, name) && item.hash === hash(wanted[name]))) {
      continue
    }
    if (format === 'toml')
      text = text.replace(findBlock(text, name), '')
    delete servers[name]
    changed = true
  }
  for (const [name, server] of entries) {
    const digest = hash(server)
    if (Object.hasOwn(servers, name)) {
      if (hash(servers[name]) !== digest)
        throw new Error(`Project MCP conflict, existing configuration preserved: ${relative}#${name}`)
      const owner = [prior, ...peers].find(p => p && Object.hasOwn(p.servers, name))
      state.servers[name] = owner?.servers[name] ?? { hash: digest, managed: false }
      continue
    }
    changed = true
    servers[name] = server
    const item: McpState['servers'][string] = { hash: digest, managed: true }
    if (format === 'toml') {
      const { start, end } = marker(name)
      const block = `${start + stringify({ [key]: { [name]: server } }).trimEnd()}\n${end}`
      item.block = hash(block)
      text += block
    }
    state.servers[name] = item
  }
  let edit: ConfigEdit | undefined
  if (changed) {
    if (format === 'json') {
      if (state.addedSection && !Object.keys(servers).length)
        delete doc[key]
      else
        doc[key] = servers
      text = !Object.keys(doc).length && state.created ? '' : `${JSON.stringify(doc, null, 2)}\n`
    }
    // Reparse before touching the project. An existing inline TOML table, for
    // example, cannot safely be extended by appending another table.
    if (hash(decode(host, text).servers) !== hash(servers))
      throw new Error(`Cannot merge project MCP servers safely: ${relative}`)
    edit = { relative, before, after: state.created && text === '' ? undefined : text }
  }
  return { state: entries.length ? state : undefined, edit }
}
