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
  expect(read('.airules/common.json').assets.skills).toHaveLength(11)
  expect(fs.existsSync(file('.claude/skills/basic-memory'))).toBe(false)
  expect(fs.existsSync(file('.agents/skills/hindsight-docs/SKILL.md'))).toBe(true)
  run('one', one, 'uninstall')
  expect(read('.airules/common.json').hosts).toEqual(['claude'])
  expect(fs.readFileSync(file('.codex/config.toml'), 'utf8')).toBe('model = "keep"\n')
  projectReport(project, true)
  run('two', two, 'uninstall')
  expect(fs.existsSync(file('.airules/common'))).toBe(false)
  expect(read('.mcp.json')).toEqual({ mcpServers: { personal: { command: 'mine' } } })
  expect(fs.readFileSync(file('docs/memory/keep.md'), 'utf8')).toBe('private')
  expect(fs.readFileSync(file('.agents/skills/handoff/SKILL.md'), 'utf8')).toBe('mine')
  expect(fs.readFileSync(file('.airules/config.yaml'), 'utf8')).toBe('team: shared\n')
  expect(fs.readdirSync(home)).toEqual([])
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
  const { bundle, run, snapshot, file } = fixture(ctx)
  const first = await bundle('one')
  const rename = fs.renameSync
  let fail = true
  vi.spyOn(fs, 'renameSync').mockImplementation((from, to) => {
    if (fail && to === file('.airules/one.json') && String(from).includes(`${path.sep}next${path.sep}`))
      throw new Error('late write failure')
    return rename(from, to)
  })
  expect(() => run('one', first)).toThrow(/late write failure/u)
  expect(snapshot()).toEqual([])
  fail = false
  run('one', first)
  const before = snapshot()
  const upgrade = await bundle('one', 'one', '1.1.0')
  fail = true
  expect(() => run('one', upgrade, 'install', undefined, { memory: 'basic-memory', update: true })).toThrow(/late write failure/u)
  expect(snapshot()).toEqual(before)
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
