import type { TestContext } from 'vitest'
import type { VendorManifest } from '../types/manifest.js'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { expect, it, vi } from 'vitest'
import { stringify } from 'yaml'
import * as common from '../project-common.js'
import { projectReport, runProject } from '../project-install.js'
import * as vendorSync from '../vendor-sync.js'
import { commonSources, loadVendorManifest } from '../vendors.js'
import { stageCommonFixture } from './fixtures/project.js'

function fixture({ onTestFinished }: TestContext) {
  const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'airules-common-')))
  const project = path.join(base, 'project')
  const home = path.join(base, 'home')
  const source = path.join(base, 'upstream')
  fs.mkdirSync(project)
  fs.mkdirSync(home)
  onTestFinished(() => {
    vi.restoreAllMocks()
    fs.rmSync(base, { force: true, recursive: true })
  })
  const hosts = ['claude', 'codex']
  const layer: VendorManifest = {
    version: 1,
    hosts,
    vendors: {},
    common: commonSources(),
    project: { version: '1.0.0', common: '^1.0.0', agents: [], commands: [] },
  }
  stageCommonFixture(source, layer)
  const fetch = vi.spyOn(vendorSync, 'ensureVendorRepo').mockImplementation((scratch, vendor) => {
    const clone = path.join(scratch, vendor.cloneDir)
    fs.cpSync(path.join(source, vendor.cloneDir), clone, { recursive: true })
    return clone
  })
  vi.spyOn(console, 'log').mockImplementation(() => {})
  vi.spyOn(common, 'checkTools').mockImplementation(spec => Object.fromEntries(Object.entries(spec.tools)
    .map(([id, tool]) => [id, { ready: false, source: tool.source, command: tool.command ?? 'http', args: tool.args, version: tool.version, message: 'fixture' }])))
  function write(file: string, text: string) {
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.writeFileSync(file, text)
  }
  const file = (relative: string) => path.join(project, relative)
  const read = (relative: string) => JSON.parse(fs.readFileSync(file(relative), 'utf8'))
  const snapshot = () => fs.readdirSync(project, { recursive: true, encoding: 'utf8' }).sort().map((key) => {
    const target = file(key)
    return fs.statSync(target).isDirectory() ? key : [key, createHash('sha256').update(fs.readFileSync(target)).digest('hex')]
  })
  async function bundle(role: string, skill = role, version = '1.0.0') {
    const text = stringify({
      schema_version: 2,
      role_id: role,
      role_version: version,
      extends_roles: [],
      provides: { capabilities: [] },
      installation: {
        hosts,
        project: { common: '^1.0.0', agents: [], commands: [] },
        assets: { skills: 'skills' },
        distribution: { required_skill_files: { [skill]: ['SKILL.md'] } },
        role_vendor: { name: role, source: 'https://example.invalid/source.git', projections: [{ kind: 'role-assets', source_dir: `bundles/${role}` }] },
      },
    })
    const bootstrap = path.join(base, 'bundles', role, 'role.yaml')
    write(bootstrap, text)
    const manifest = await loadVendorManifest(bootstrap)
    const root = path.join(source, manifest.vendors[role].cloneDir, 'bundles', role)
    write(path.join(root, 'role.yaml'), text)
    write(path.join(root, 'skills', skill, 'SKILL.md'), role + version)
    return manifest
  }
  function run(role: string, manifest: VendorManifest, action: Parameters<typeof runProject>[0] = 'install', selected = hosts, options: Parameters<typeof runProject>[7] = {}) {
    return runProject(action, manifest, { role, userHome: home, moluoHome: path.join(home, '.airules') }, selected, project, false, selected.length === 2, options)
  }
  return { project, home, source, layer, bundle, run, read, file, write, snapshot, fetch }
}

it('reuses Common across hosts, keeps the selected memory local and preserves project data', async (ctx) => {
  const { run, read, project, write, file, bundle, layer, fetch, home } = fixture(ctx)
  const one = await bundle('one')
  const two = await bundle('two')
  write(file('.airules/config.yaml'), 'team: shared\n')
  write(file('.codex/config.toml'), 'model = "keep"\n')
  write(file('.mcp.json'), JSON.stringify({ mcpServers: { personal: { command: 'mine' } } }))
  write(file('.agents/skills/handoff/SKILL.md'), 'mine')
  write(file('docs/memory/keep.md'), 'private')
  run('one', one, 'install', ['codex'], { memory: 'basic-memory' })
  const memory = () => read('.airules/common/manifest.json').memory
  expect(memory()).toBe('basic-memory')
  expect(fetch.mock.calls.some(([, vendor]) => vendor.cloneDir.includes('hindsight'))).toBe(false)
  fetch.mockClear()
  run('two', two, 'install', ['claude'])
  expect(fetch).toHaveBeenCalledTimes(1)
  expect(memory()).toBe('basic-memory')
  expect(Object.keys(read('.mcp.json').mcpServers).sort()).toEqual(['basic-memory', 'codegraph', 'context-mode', 'context7', 'personal'])
  run('common', layer, 'install', [], { update: true, memory: 'hindsight' })
  expect(memory()).toBe('hindsight')
  const config = path.join(home, '.hindsight/coding-agent.json')
  const settings = () => JSON.parse(fs.readFileSync(config, 'utf8'))
  expect(settings()).toMatchObject({
    serverMode: 'self-hosted',
    apiUrl: 'http://localhost:8888',
    optInOnly: true,
    mapPathToBank: { [project]: 'coding-agent::project' },
  })
  expect(read('.mcp.json').mcpServers).not.toHaveProperty('hindsight')
  expect(fs.readFileSync(file('.codex/config.toml'), 'utf8')).not.toContain('hindsight')
  expect(JSON.stringify(read('.airules/common/manifest.json'))).not.toContain(home)
  expect(JSON.stringify(read('.airules/common/manifest.json'))).not.toContain(project)
  expect(read('.airules/common.json').assets.skills).toHaveLength(11)
  expect(fs.existsSync(file('.claude/skills/basic-memory'))).toBe(false)
  expect(fs.existsSync(file('.agents/skills/hindsight-docs/SKILL.md'))).toBe(true)
  run('one', one, 'uninstall')
  expect(read('.airules/common.json').hosts).toEqual(['claude'])
  expect(fs.readFileSync(file('.codex/config.toml'), 'utf8')).toBe('model = "keep"\n')
  expect(settings().mapPathToBank[project]).toBe('coding-agent::project')
  projectReport(project, true, [], home)
  run('two', two, 'uninstall')
  expect(fs.existsSync(file('.airules/common'))).toBe(false)
  expect(read('.mcp.json')).toEqual({ mcpServers: { personal: { command: 'mine' } } })
  expect(fs.readFileSync(file('docs/memory/keep.md'), 'utf8')).toBe('private')
  expect(fs.readFileSync(file('.agents/skills/handoff/SKILL.md'), 'utf8')).toBe('mine')
  expect(fs.readFileSync(file('.airules/config.yaml'), 'utf8')).toBe('team: shared\n')
  expect(settings().mapPathToBank).toEqual({})
  expect(settings().optInOnly).toBe(true)
  expect(fs.readdirSync(home)).toEqual(['.hindsight'])
})

it('retains an explicitly selected host and rejects incompatible Common upgrades', async (ctx) => {
  const { run, layer, bundle, read, source, snapshot } = fixture(ctx)
  const one = await bundle('one')
  run('common', layer, 'install', ['claude'])
  run('one', one)
  const before = snapshot()
  const selected = layer.common!.hindsight
  selected.spec.version = '2.0.0'
  fs.writeFileSync(path.join(source, selected.vendors['airules-common'].cloneDir, 'common/manifest.yaml'), 'version: 2.0.0\n')
  expect(() => run('common', layer, 'install', [], { update: true })).toThrow(/one requires Common/u)
  expect(snapshot()).toEqual(before)
  run('one', one, 'uninstall')
  expect(read('.airules/common/manifest.json').hosts).toEqual(['claude'])
  run('common', layer, 'uninstall')
  expect(snapshot()).toEqual([])
})

it('rejects different owners across hosts and preserves modified assets and orphaned records', async (ctx) => {
  const { bundle, run, file, write, snapshot, project } = fixture(ctx)
  const one = await bundle('first', 'same')
  const two = await bundle('second', 'same')
  run('first', one, 'install', ['codex'])
  const before = snapshot()
  expect(() => run('second', two, 'install', ['claude'])).toThrow(/skill conflict: same/u)
  expect(snapshot()).toEqual(before)
  write(file('.agents/skills/same/SKILL.md'), 'my edits')
  expect(() => run('first', one, 'uninstall')).toThrow(/preserved/u)
  expect(() => projectReport(project, true)).toThrow(/preserved/u)
  fs.unlinkSync(file('.airules/common.json'))
  expect(() => run('second', two)).toThrow(/Missing Common receipt/u)
  expect(fs.readFileSync(file('.agents/skills/same/SKILL.md'), 'utf8')).toBe('my edits')
})

it('rolls back new and upgraded layers, MCP files and receipts after a late write failure', async (ctx) => {
  const { bundle, run, snapshot, file, home } = fixture(ctx)
  const first = await bundle('one')
  const rename = fs.renameSync
  let fail = true
  vi.spyOn(fs, 'renameSync').mockImplementation((from, to) => {
    if (fail && to === file('.airules/one.json') && String(from).includes(`${path.sep}next${path.sep}`))
      throw new Error('late write failure')
    return rename(from, to)
  })
  expect(() => run('one', first, 'install', undefined, { memory: 'hindsight' })).toThrow(/late write failure/u)
  expect(snapshot()).toEqual([])
  expect(fs.readdirSync(home)).toEqual([])
  fail = false
  run('one', first, 'install', undefined, { memory: 'hindsight' })
  const before = snapshot()
  const config = path.join(home, '.hindsight/coding-agent.json')
  const saved = fs.readFileSync(config, 'utf8')
  const upgrade = await bundle('one', 'one', '1.1.0')
  fail = true
  expect(() => run('one', upgrade, 'install', undefined, { memory: 'basic-memory', update: true })).toThrow(/late write failure/u)
  expect(snapshot()).toEqual(before)
  expect(fs.readFileSync(config, 'utf8')).toBe(saved)
  run('one', first, 'verify')
})

function legacyReceipt(f: ReturnType<typeof fixture>, role: string, skills: string[], launcher = false) {
  const files: Record<string, string> = {}
  for (const base of ['.agents', '.claude']) {
    for (const name of skills) {
      const entry = `${base}/skills/${name}`
      const members = ['SKILL.md']
      if (launcher && name === 'memory-superpowers')
        members.push('scripts/project.py')
      for (const member of members) {
        const relative = `${entry}/${member}`
        f.write(f.file(relative), name)
        files[relative] = createHash('sha256').update(name).digest('hex')
      }
    }
  }
  const receipt = { format: 1, role, version: '0.1.0', hosts: ['claude', 'codex'], files, created: [], configs: {}, assets: { skills, commands: [], agents: [], resources: [] } }
  f.write(f.file(`.airules/${role}.json`), JSON.stringify(receipt))
}

it('transfers only verified legacy assets and retains Common while an old workflow remains', async (ctx) => {
  const f = fixture(ctx)
  const one = await f.bundle('one')
  legacyReceipt(f, 'matt', ['code-review', 'grilling', 'grill-me', 'handoff'])
  legacyReceipt(f, 'trellis', ['init-project', 'grilling', 'grill-me', 'handoff'])
  const modified = f.file('.claude/skills/init-project/SKILL.md')
  f.write(modified, 'mine')
  const before = f.snapshot()
  expect(() => f.run('one', one)).toThrow(/preserved/u)
  expect(f.snapshot()).toEqual(before)
  f.write(modified, 'init-project')
  f.run('one', one)
  expect(f.read('.airules/matt.json').assets.skills).toEqual(['code-review'])
  expect(f.read('.airules/trellis.json').assets.skills).toEqual(['init-project'])
  expect(fs.existsSync(f.file('.claude/skills/grill-me'))).toBe(false)
  expect(fs.existsSync(f.file('.agents/skills/handoff'))).toBe(false)
  f.run('one', one, 'uninstall')
  expect(f.read('.airules/common.json').hosts).toEqual(['claude', 'codex'])
  projectReport(f.project, true)
})

it('reuses the registered legacy notebook, preserving changed servers until ownership is clear', async (ctx) => {
  const f = fixture(ctx)
  const next = await f.bundle('superpowers')
  legacyReceipt(f, 'memory-superpowers', ['memory-superpowers', 'review-requirements'], true)
  const identity = `airules-${createHash('sha256').update(f.project).digest('hex').slice(0, 16)}`
  const memory = f.file('docs/memory')
  const original = JSON.stringify({ identity, memory })
  f.write(f.file('docs/memory/note.md'), 'my note')
  f.write(f.file('.airules/memory-superpowers/registration.json'), original)
  function args(host: string) {
    return ['run', f.file(`${host}/skills/memory-superpowers/scripts/project.py`), 'bm', '--project', f.project, 'mcp']
  }
  const list = args('.agents').map(arg => JSON.stringify(arg)).join(', ')
  f.write(f.file('.codex/config.toml'), `# user\n\n[mcp_servers.airules-memory]\ncommand = "uv"\nargs = [${list}]\n`)
  const json = f.file('.mcp.json')
  f.write(json, JSON.stringify({ mcpServers: { 'airules-memory': { command: 'mine' } } }))
  const before = f.snapshot()
  expect(() => f.run('superpowers', next)).toThrow(/airules-memory/u)
  expect(f.snapshot()).toEqual(before)
  f.write(json, JSON.stringify({ mcpServers: { 'airules-memory': { command: 'uv', args: args('.claude') } } }))
  f.run('superpowers', next)
  expect(f.read('.airules/common/manifest.json').memory).toBe('basic-memory')
  expect(f.read('.mcp.json').mcpServers).toHaveProperty('basic-memory')
  expect(f.read('.mcp.json').mcpServers).not.toHaveProperty('airules-memory')
  expect(fs.readFileSync(f.file('.codex/config.toml'), 'utf8')).not.toContain('airules-memory')
  f.run('superpowers', next, 'uninstall')
  expect(fs.readFileSync(f.file('.codex/config.toml'), 'utf8')).toBe('# user\n')
  expect(fs.readFileSync(f.file('docs/memory/note.md'), 'utf8')).toBe('my note')
  expect(fs.readFileSync(f.file('.airules/memory-superpowers/registration.json'), 'utf8')).toBe(original)
})

it('applies Common compatibility ranges consistently before upgrades', () => {
  for (const [range, accepted, rejected] of [['^1.0.0', '1.3.4', '2.0.0'], ['~1.2.1', '1.2.4', '1.3.0'], ['^0.2.0', '0.2.5', '0.3.0'], ['1.2.3', '1.2.3', '1.2.4']]) {
    common.requireCommonVersion(accepted, range, 'one')
    expect(() => common.requireCommonVersion(rejected, range, 'one')).toThrow(/requires Common/u)
  }
  expect(() => common.requireCommonVersion('1.0.0', '*', 'one')).toThrow(/Invalid Common/u)
})

it('authorizes only an explicit request and keeps registration independent of the project receipt', async (ctx) => {
  const { project, home, run, bundle, layer, write, read, file } = fixture(ctx)
  const one = await bundle('one')
  const config = path.join(home, '.hindsight/coding-agent.json')
  const data = { apiUrl: 'http://localhost:7777', apiToken: 'private-token', banks: { other: { disabled: true } }, mapPathToBank: { '/other': 'mine' } }
  write(config, JSON.stringify(data))
  run('one', one)
  run('one', one, 'verify')
  run('one', one, 'install', [], { update: true })
  expect(fs.readFileSync(config, 'utf8')).toBe(JSON.stringify(data))
  run('one', one, 'install', [], { memory: 'hindsight' })
  const optedIn = fs.readFileSync(config, 'utf8')
  expect(JSON.parse(optedIn)).toMatchObject({ ...data, optInOnly: true, mapPathToBank: { '/other': 'mine', [project]: 'coding-agent::project' } })
  expect(JSON.stringify(read('.airules/common/manifest.json'))).not.toContain(data.apiToken)
  expect(fs.existsSync(file('.agents/skills/hindsight-deployment/SKILL.md'))).toBe(true)
  run('one', one, 'install', [], { memory: 'hindsight' })
  expect(fs.readFileSync(config, 'utf8')).toBe(optedIn)
  run('common', layer, 'install', [], { memory: 'basic-memory', update: true })
  expect(JSON.parse(fs.readFileSync(config, 'utf8'))).toEqual({ ...data, serverMode: 'self-hosted', optInOnly: true })
  expect(read('.mcp.json').mcpServers).toHaveProperty('basic-memory')
})

it('keeps manually configured or reassigned banks when uninstalling', (ctx) => {
  const { project, home, run, layer, write } = fixture(ctx)
  const config = path.join(home, '.hindsight/coding-agent.json')
  for (const existing of [true, false]) {
    const initial = { serverMode: 'cloud', optInOnly: true, mapPathToBank: existing ? { [project]: 'mine' } : {} }
    write(config, JSON.stringify(initial))
    run('common', layer, 'install', ['codex'], { memory: 'hindsight' })
    const data = JSON.parse(fs.readFileSync(config, 'utf8'))
    if (existing)
      expect(data).toEqual(initial)
    else
      write(config, JSON.stringify({ ...data, mapPathToBank: { [project]: 'mine' } }))
    run('common', layer, 'uninstall')
    expect(JSON.parse(fs.readFileSync(config, 'utf8'))).toEqual({ ...initial, mapPathToBank: { [project]: 'mine' } })
  }
})

it('preserves invalid, redirected or concurrently edited user files and rolls back both hosts', (ctx) => {
  const { project, home, run, layer, write, snapshot } = fixture(ctx)
  const config = path.join(home, '.hindsight/coding-agent.json')
  const enable = () => run('common', layer, 'install', undefined, { memory: 'hindsight' })
  for (const raw of ['{ "apiToken": "secret"', 'null', '{"mapPathToBank":[]}', '{"airulesManagedPaths":1}']) {
    write(config, raw)
    expect(enable).toThrow(/Invalid Hindsight/u)
    expect(fs.readFileSync(config, 'utf8')).toBe(raw)
    expect(snapshot()).toEqual([])
  }
  const collision = JSON.stringify({ mapPathToBank: { '/other/project': 'coding-agent::project' } })
  write(config, collision)
  expect(enable).toThrow(/bank name already used/u)
  expect(fs.readFileSync(config, 'utf8')).toBe(collision)
  expect(snapshot()).toEqual([])
  const lock = `${config}.airules.lock`
  write(config, '{}')
  fs.mkdirSync(lock)
  expect(enable).toThrow(/EEXIST/u)
  expect(fs.existsSync(lock)).toBe(true)
  expect(fs.readFileSync(config, 'utf8')).toBe('{}')
  expect(snapshot()).toEqual([])
  fs.rmdirSync(lock)
  fs.unlinkSync(config)
  fs.rmdirSync(path.dirname(config))
  fs.symlinkSync(project, path.dirname(config), 'junction')
  expect(enable).toThrow(/user or host directory/u)
  expect(snapshot()).toEqual([])
})

for (const update of [true, false]) {
  it(`migrates verified HTTP blocks and the old skill on bundle ${update ? 'update' : 'install'}`, async (ctx) => {
    const { project, home, source, run, write, read, file, bundle } = fixture(ctx)
    const next = await bundle('one')
    const old = structuredClone(next)
    const { spec, vendors } = old.common!.hindsight
    spec.tools.hindsight = { version: '0.10.2', source: 'https://hindsight.vectorize.io', url: 'http://localhost:8888/mcp/' }
    spec.groups.memory = ['hindsight-memory', 'hindsight-docs']
    const checkout = path.join(source, vendors['airules-common'].cloneDir)
    const skills = path.join(checkout, 'capabilities/hindsight/skills')
    const current = path.join(skills, 'hindsight-deployment')
    const legacy = path.join(skills, 'hindsight-memory')
    const manifest = path.join(checkout, 'common/manifest.yaml')
    const original = fs.readFileSync(manifest, 'utf8')
    spec.version = '1.0.0'
    write(manifest, 'version: 1.0.0\n')
    fs.renameSync(current, legacy)
    write(file('.codex/config.toml'), 'model = "keep"\n')
    write(file('.mcp.json'), '{"mcpServers":{"private":{"command":"mine"}}}')
    run('one', old)
    expect(read('.mcp.json').mcpServers.hindsight.url).toBe(spec.tools.hindsight.url)
    expect(fs.readFileSync(file('.codex/config.toml'), 'utf8')).toContain('# AIRules MCP hindsight begin')
    fs.renameSync(legacy, current)
    write(manifest, original)
    run('one', next, 'install', [], { update })
    for (const host of ['.claude', '.agents']) {
      expect(fs.existsSync(file(`${host}/skills/hindsight-memory`))).toBe(false)
      expect(fs.existsSync(file(`${host}/skills/hindsight-deployment/SKILL.md`))).toBe(true)
    }
    expect(fs.readFileSync(file('.codex/config.toml'), 'utf8')).not.toContain('hindsight')
    expect(read('.mcp.json').mcpServers).not.toHaveProperty('hindsight')
    expect(read('.mcp.json').mcpServers.private.command).toBe('mine')
    expect(fs.readdirSync(home)).toEqual([])
    projectReport(project, true, [], home)
    run('one', next, 'uninstall')
    expect(fs.readFileSync(file('.codex/config.toml'), 'utf8')).toBe('model = "keep"\n')
  })
}
