import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { expect, it, vi } from 'vitest'
import { packProject } from '../../pack-project.mjs'
import { bundleDigest } from '../../project-installer.mjs'
import { syncToHosts } from '../tool.ts'
import * as sync from '../vendor-sync.ts'

function write(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, text)
}

function hash(bytes) {
  return createHash('sha256').update(bytes).digest('hex')
}

function snapshot(dir) {
  const result = {}
  for (const name of fs.readdirSync(dir)) {
    const file = path.join(dir, name)
    const stat = fs.lstatSync(file)
    result[name] = stat.isDirectory() ? snapshot(file) : stat.isSymbolicLink() ? fs.readlinkSync(file) : hash(fs.readFileSync(file))
  }
  return result
}

function fixture({ onTestFinished }) {
  const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'project-dist-')))
  onTestFinished(() => {
    vi.restoreAllMocks()
    fs.rmSync(base, { force: true, recursive: true })
  })
  const root = path.join(base, 'source')
  const source = path.join(root, 'bundles/demo')
  const home = path.join(base, 'home')
  const project = path.join(base, '业务 project')
  const bundle = path.join(project, '.agents/demo')
  const receipt = path.join(project, '.airules/demo.json')
  const entry = path.join(bundle, 'airules-install.mjs')
  const outside = path.join(base, 'outside')
  for (const dir of [home, project, outside])
    fs.mkdirSync(dir)
  const contract = {
    schema_version: 2,
    role_id: 'demo',
    role_version: '1',
    provides: { capabilities: [] },
    installation: {
      hosts: 'all',
      project: { agents: [], commands: [] },
      role_vendor: {
        name: 'demo',
        source: 'https://example.invalid/unreachable.git',
        projections: [{ kind: 'role-assets', source_dir: 'bundles/demo' }],
      },
    },
  }
  write(path.join(source, 'skills/note/SKILL.md'), 'first')
  write(path.join(source, 'skills/note/__pycache__/ignored.pyc'), 'cache')
  write(path.join(source, '.sync/secret'), 'private')
  write(path.join(source, '__test__/work/project'), 'test')
  write(path.join(project, 'package.json'), '{}')
  const build = async (version = '1') => {
    contract.role_version = version
    write(path.join(source, 'role.yaml'), JSON.stringify(contract))
    return packProject(root, 'demo', path.join(base, `dist-${version}`))
  }
  function replace(dir) {
    fs.rmSync(bundle, { force: true, recursive: true })
    fs.cpSync(dir, bundle, { recursive: true })
  }
  function call(args = [], file = entry, env = {}) {
    return spawnSync(process.execPath, [file, ...args], {
      cwd: outside,
      encoding: 'utf8',
      env: { HOME: home, USERPROFILE: home, PATH: outside, SYSTEMROOT: process.env.SYSTEMROOT, ...env },
    })
  }
  function ok(...args) {
    const result = call(args)
    expect(result.status, result.stderr).toBe(0)
    expect(snapshot(home)).toEqual({})
    expect(snapshot(outside)).toEqual({})
  }
  function refused(args = [], file = entry, env) {
    const before = snapshot(base)
    const result = call(args, file, env)
    expect(result.status, result.stdout).toBe(1)
    expect(snapshot(base)).toEqual(before)
    return result.stderr
  }
  return { base, root, source, home, project, bundle, receipt, entry, outside, contract, build, replace, call, ok, refused }
}

it('keeps private inputs out of skills, shared assets, commands and runtime packages', async (ctx) => {
  const f = fixture(ctx)
  const { installation } = f.contract
  installation.role_vendor.projections.push({ kind: 'namespace', source_dir: 'capabilities/demo/skills', output: 'demo' })
  installation.project.commands.push('report')
  installation.packages = [{ name: 'demo-core', path: 'packages/core' }]
  const shared = path.join(f.root, 'capabilities/demo/skills/shared')
  write(path.join(shared, 'SKILL.md'), 'shared')
  write(path.join(f.source, 'commands/report/COMMAND.md'), 'Report')
  write(path.join(f.source, 'packages/core/package.json'), '{"name":"demo-core"}')
  const trees = [
    [path.join(f.source, 'skills/note'), 'inputs/skills/note'],
    [shared, 'inputs/skills/shared'],
    [path.join(f.source, 'commands/report/assets'), 'inputs/commands/report/assets'],
    ...['src', 'scripts', 'bin'].map(dir => [path.join(f.source, 'packages/core', dir), path.join('role/packages/core', dir)]),
  ]
  const keep = [
    '.env.example',
    '.env.sample',
    '.env.template',
    'app.env.example',
    '.environment',
    'local.md',
    'env.local.md',
    'index.js',
    'assets/example.json',
  ]
  for (const [source] of trees) {
    for (const name of keep)
      write(path.join(source, name), 'public example')
  }
  const clean = await f.build()
  for (const [source, target] of trees) {
    for (const name of keep)
      expect(fs.readFileSync(path.join(clean, target, name), 'utf8')).toBe('public example')
    for (const file of [
      '.env',
      '.env.local',
      '.env.development',
      '.ENV.PRODUCTION',
      '.env.test.local',
      'settings.local',
      '.npmrc',
      'nested/.env.staging',
      'nested/.npmrc',
      'assets/.env.local',
      'folder.local/data',
      '.sync/data',
      '.cache/item',
      'node_modules/pkg/data',
      '.pnpm-store/data',
      '.airules/data',
      '__tests__/data',
      '.venv/config',
      '.pytest_cache/data',
      '__pycache__/a.pyc',
      'b.pyo',
      '.git/config',
      '.DS_Store',
    ]) {
      write(path.join(source, file), 'synthetic private input')
    }
  }
  const filtered = await packProject(f.root, 'demo', path.join(f.base, 'filtered'))
  expect(snapshot(filtered)).toEqual(snapshot(clean))
  f.replace(filtered)
  f.ok('--host', 'all')
  f.ok('verify')
  f.ok('uninstall')
}, 30000)

it('installs detached from the build, remembers Claude only, shares the version and removes one host', async (ctx) => {
  const f = fixture(ctx)
  f.contract.installation.project.commands.push('report')
  write(path.join(f.source, 'commands/report/COMMAND.md'), '---\nname: report\n---\nSummarize')
  write(path.join(f.source, 'commands/report/assets/example.txt'), 'Example')
  write(path.join(f.source, 'mcp/mcp.json'), '{"mcpServers":{"docs":{"command":"node"}}}')
  const packed = await f.build()
  await expect(f.build()).rejects.toThrow(/preserved/u)
  f.replace(packed)
  fs.rmSync(f.root, { recursive: true })
  fs.rmSync(packed, { recursive: true })
  const initial = snapshot(f.project)
  expect(JSON.stringify(initial)).not.toMatch(/__pycache__|\.sync|__test__|node_modules|\.git/u)
  f.ok('--host', 'claude')
  f.ok('verify')
  const installed = snapshot(f.project)
  f.ok()
  expect(snapshot(f.project)).toEqual(installed)
  expect(installed['.codex']).toBeUndefined()
  expect(installed['.agents'].skills).toBeUndefined()
  expect(installed['.claude'].commands['report.md']).toBeDefined()
  f.refused(['verify', '--host', 'codex'])
  f.refused(['verify', '--host', 'all'])
  f.ok('install', '--host', 'all')
  f.ok('verify', '--host', 'all')
  f.ok('uninstall', '--host', 'codex')
  f.ok('verify', '--host', 'claude')
  expect(snapshot(f.project)).toEqual(installed)
  f.ok('uninstall')
  expect(snapshot(f.project)).toEqual(initial)
}, 30000)

it('rejects bad locations, links, invalid flags and damaged inputs before writing', async (ctx) => {
  const f = fixture(ctx)
  const packed = await f.build()
  f.replace(packed)
  f.refused([], path.join(packed, 'airules-install.mjs'))
  f.refused(['--host', 'invalid'])
  f.refused(['--extensions'])
  const guide = fs.readFileSync(path.join(f.bundle, 'README.md'), 'utf8')
  expect(guide).toContain('node .agents/demo/install.mjs verify')
  expect(guide).toContain('node .agents/demo/install.mjs uninstall')
  expect(guide).not.toContain('--extensions')
  f.refused(['--project', f.outside])
  f.refused(['uninstall', '--host', 'all', '--host', 'codex'])
  f.refused([], f.entry, { HOME: f.project, USERPROFILE: f.project })
  f.refused([], f.entry, { CODEX_HOME: f.project })
  f.refused([], f.entry, { CLAUDE_CONFIG_DIR: f.project })
  const wrong = path.join(f.project, '.agents/wrong')
  fs.cpSync(packed, wrong, { recursive: true })
  f.refused([], path.join(wrong, 'airules-install.mjs'))
  const redirected = path.join(f.home, '.agents/demo')
  fs.mkdirSync(path.dirname(redirected))
  fs.symlinkSync(f.bundle, redirected, 'junction')
  f.refused([], path.join(redirected, 'airules-install.mjs'))
  fs.symlinkSync(f.outside, path.join(f.bundle, 'link'), 'junction')
  f.refused()
  for (const file of ['SHA256', 'README.md', 'airules.mjs', 'hosts/project.json', 'bundle.json', 'inputs/skills/note/SKILL.md', 'airules-install.mjs', 'install.mjs']) {
    f.replace(packed)
    fs.appendFileSync(path.join(f.bundle, file), '\n')
    expect(f.refused()).toMatch(/integrity/u)
  }
  f.replace(packed)
  fs.symlinkSync(f.outside, path.join(f.project, '.agents/skills'), 'junction')
  f.refused()
  fs.symlinkSync(f.outside, path.join(f.source, 'skills/note/link'), 'junction')
  await expect(f.build('2')).rejects.toThrow(/link/u)
}, 30000)

it('keeps the complete previous installation on conflict, script failure and unsafe removal', async (ctx) => {
  const f = fixture(ctx)
  write(path.join(f.source, 'mcp/mcp.json'), '{"mcpServers":{"docs":{"command":"node"}}}')
  const original = await f.build()
  f.replace(original)
  const skill = path.join(f.project, '.agents/skills/note/SKILL.md')
  write(skill, 'unmanaged')
  f.refused()
  fs.rmSync(path.dirname(skill), { recursive: true })
  f.ok('--host', 'all')
  write(skill, 'edited')
  for (const action of ['install', 'verify', 'uninstall'])
    f.refused([action])
  write(skill, 'first')
  const script = 'throw new Error("intentional staging failure")'
  const file = 'scripts/check.mjs'
  write(path.join(f.source, file), script)
  f.contract.installation.project.required_scripts = [{ path: file, sha256: hash(script) }]
  write(path.join(f.source, 'skills/note/SKILL.md'), 'second')
  f.replace(await f.build('2'))
  expect(f.refused()).toMatch(/intentional staging failure/u)
  delete f.contract.installation.project.required_scripts
  write(path.join(f.source, 'mcp/mcp.json'), '{"mcpServers":{}}')
  f.replace(await f.build('3'))
  expect(f.refused()).toMatch(/previous distribution/u)
  fs.renameSync(path.join(f.source, 'skills/note'), path.join(f.source, 'skills/renamed'))
  f.replace(await f.build('4'))
  expect(f.refused()).toMatch(/previous distribution/u)
  f.replace(original)
  f.ok('verify')
  f.ok('uninstall')
}, 30000)

it('checks, upgrades and uninstalls a legacy CLI receipt with no fetch after packaging', async (ctx) => {
  const f = fixture(ctx)
  f.replace(await f.build())
  const fetch = vi.spyOn(sync, 'ensureVendorRepo').mockImplementation((scratch, vendor) => {
    const checkout = path.join(scratch, vendor.cloneDir)
    fs.cpSync(f.root, checkout, { recursive: true })
    return checkout
  })
  await syncToHosts({
    role: 'demo',
    host: 'codex',
    project: f.project,
    repoRoot: f.root,
    userHome: f.home,
    home: path.join(f.home, '.moluoxixi'),
    skipVendors: false,
    verify: true,
  })
  expect(fetch).toHaveBeenCalledOnce()
  f.ok('verify')
  const { format, role, version, files, created } = JSON.parse(fs.readFileSync(f.receipt, 'utf8'))
  write(f.receipt, JSON.stringify({ format, role, version, files, created }))
  f.ok('verify')
  write(path.join(f.source, 'skills/note/SKILL.md'), 'second')
  f.replace(await f.build('2'))
  f.ok()
  f.ok('verify')
  expect(fs.readFileSync(path.join(f.project, '.agents/skills/note/SKILL.md'), 'utf8')).toBe('second')
  f.ok('uninstall')
  expect(fs.existsSync(f.receipt)).toBe(false)
}, 30000)

it('projects read-only reviewers by declaration and rejects unknown or repeated names', async (ctx) => {
  const f = fixture(ctx)
  const project = f.contract.installation.project
  project.agents.push('author', 'reviewer')
  for (const name of project.agents) {
    write(path.join(f.source, `agents/${name}.toml`), `name = "${name}"\ndescription = "Role"\ndeveloper_instructions = "Test"\n`)
  }
  for (const invalid of [['missing'], ['reviewer', 'reviewer'], 'reviewer']) {
    project.read_only_agents = invalid
    await expect(f.build()).rejects.toThrow(/read_only_agents/u)
  }
  project.read_only_agents = ['reviewer']
  f.replace(await f.build())
  f.ok('--host', 'all')
  f.ok('verify')
  for (const name of project.agents) {
    const claude = fs.readFileSync(path.join(f.project, `.claude/agents/${name}.md`), 'utf8')
    expect(claude.match(/^tools: (.*)$/mu)?.[1]).toBe(name === 'reviewer' ? 'Read, Glob, Grep' : undefined)
    expect(fs.readFileSync(path.join(f.project, `.codex/agents/${name}.toml`)))
      .toEqual(fs.readFileSync(path.join(f.source, `agents/${name}.toml`)))
  }
  f.ok('uninstall')
}, 30000)

it('packs declared sources once and supplies the same trusted installer under both names', async (ctx) => {
  const f = fixture(ctx)
  f.contract.installation.project.agents.push('writer')
  f.contract.installation.project.commands.push('manual')
  write(path.join(f.source, 'agents/writer.toml'), [
    'name = "writer"',
    'description = "Writer"',
    'developer_instructions = """',
    'Write.',
    '"""',
    '',
  ].join('\n'))
  write(path.join(f.source, 'software-engineering/core/skills/core/SKILL.md'), 'core')
  write(path.join(f.source, 'commands/manual.md'), 'manual')
  write(path.join(f.source, 'scripts/check.mjs'), 'console.log("check")')
  write(path.join(f.source, 'install.mjs'), 'console.log("standalone")')
  const packed = await f.build()
  expect(fs.readFileSync(path.join(packed, 'role/agents/writer.toml'), 'utf8'))
    .toContain('name = "writer"')
  for (const ignored of ['software-engineering', 'scripts', 'skills', 'commands'])
    expect(fs.existsSync(path.join(packed, ignored))).toBe(false)
  expect(fs.readFileSync(path.join(packed, 'inputs/skills/note/SKILL.md'), 'utf8')).toBe('first')
  const installer = fs.readFileSync(path.join(packed, 'install.mjs'), 'utf8')
  expect(installer).toBe(fs.readFileSync(path.join(packed, 'airules-install.mjs'), 'utf8'))
  expect(installer).not.toContain('console.log("standalone")')
}, 30000)

it('keeps the generic installer compatible with its legacy filename', async (ctx) => {
  const f = fixture(ctx)
  const packed = await f.build()
  const legacy = path.join(f.base, 'legacy')
  fs.cpSync(packed, legacy, { recursive: true })
  fs.unlinkSync(path.join(legacy, 'airules-install.mjs'))
  fs.writeFileSync(path.join(legacy, 'SHA256'), bundleDigest(legacy))
  f.replace(legacy)
  const entry = path.join(f.bundle, 'install.mjs')
  for (const action of [[], ['verify'], ['uninstall']]) {
    const result = f.call(action, entry)
    expect(result.status, `${result.stdout}\n${result.stderr}`).toBe(0)
  }
}, 30000)

it('detects a same-version replacement and accepts it only after install', async (ctx) => {
  const f = fixture(ctx)
  f.replace(await f.build())
  f.ok()
  const asset = path.join(f.project, '.agents/skills/note/SKILL.md')
  write(path.join(f.source, 'skills/note/SKILL.md'), 'different')
  f.replace(await packProject(f.root, 'demo', path.join(f.base, 'same-release')))
  expect(f.refused(['verify'])).toMatch(/differs from this distribution/u)
  expect(fs.readFileSync(asset, 'utf8')).toBe('first')
  f.ok()
  f.ok('verify')
  expect(fs.readFileSync(asset, 'utf8')).toBe('different')
  f.ok('uninstall')
}, 30000)

it('isolates private peer edits while protecting modified shared assets', async (ctx) => {
  const f = fixture(ctx)
  f.replace(await f.build())
  const parent = path.join(f.project, '.agents/skills')
  const file = path.join(parent, 'private/SKILL.md')
  const peer = path.join(f.project, '.airules/peer.json')
  const state = {
    format: 1,
    role: 'peer',
    version: '1',
    files: { '.agents/skills/private/SKILL.md': hash('original') },
    created: [],
    hosts: ['codex'],
    assets: { skills: ['private'], commands: [], agents: [], resources: [] },
    configs: {},
  }
  write(peer, JSON.stringify(state))
  write(file, 'edited')
  f.ok()
  f.ok('verify')
  f.ok('uninstall')
  expect(fs.readFileSync(file, 'utf8')).toBe('edited')
  state.assets.skills.push('note')
  state.files['.agents/skills/note/SKILL.md'] = hash('first')
  write(peer, JSON.stringify(state))
  write(path.join(parent, 'note/SKILL.md'), 'edited')
  expect(f.refused()).toMatch(/modified/u)
  write(path.join(parent, 'note/SKILL.md'), 'first')
  f.ok()
  const { files, assets } = state
  for (const partial of [
    { ...state, files: { '.agents/skills/private/SKILL.md': files['.agents/skills/private/SKILL.md'] } },
    { ...state, assets: { ...assets, skills: ['private'] } },
  ]) {
    write(peer, JSON.stringify(partial))
    for (const action of ['install', 'uninstall'])
      expect(f.refused([action])).toMatch(/Inconsistent ownership/u)
  }
  write(peer, JSON.stringify(state))
  f.ok('uninstall')
  expect(fs.readFileSync(path.join(parent, 'note/SKILL.md'), 'utf8')).toBe('first')
}, 30000)

it('migrates only verified legacy standalone assets and never opens a short alias', async (ctx) => {
  const f = fixture(ctx)
  f.contract.installation.distribution = {
    legacy_standalone: { version: '0', skills: ['note'] },
    optional_skills: ['extra'],
  }
  write(path.join(f.source, 'extensions/skills/extra/SKILL.md'), 'opt-in')
  f.replace(await f.build())
  const old = {
    format: 1,
    role: 'demo',
    version: '0',
    created: [],
    hosts: ['claude'],
    configs: {},
    assets: { skills: ['note', 'extra'], agents: [], commands: [], localSkills: [] },
    files: {},
  }
  for (const key of old.assets.skills) {
    const alias = `skills/${key}/SKILL.md`
    const target = `.claude/${alias}`
    write(path.join(f.project, alias), 'user')
    write(path.join(f.project, target), 'old')
    old.files[target] = hash('old')
    old.files[alias] = hash('old')
  }
  const save = changes => write(f.receipt, JSON.stringify({ ...old, ...changes }))
  save({ version: 'unknown' })
  f.refused()
  save({ files: { ...old.files, 'skills/note/SKILL.md': hash('user') } })
  f.refused()
  save({ files: { ...old.files, '../outside': hash('old') } })
  f.refused()
  save({ assets: { ...old.assets, skills: ['note', 'other'] } })
  f.refused()
  save({})
  f.refused(['verify'])
  const file = path.join(f.project, '.claude/skills/note/SKILL.md')
  write(file, 'modified')
  f.refused()
  write(file, 'old')
  f.ok()
  f.ok('verify', '--extensions')
  const guide = fs.readFileSync(path.join(f.bundle, 'README.md'), 'utf8')
  expect(guide).toContain('extra')
  expect(guide).toContain('--extensions')
  expect(fs.readFileSync(file, 'utf8')).toBe('first')
  expect(fs.readFileSync(path.join(f.project, '.claude/skills/extra/SKILL.md'), 'utf8')).toBe('opt-in')
  const state = JSON.parse(fs.readFileSync(f.receipt, 'utf8'))
  expect(state.hosts).toEqual(['claude'])
  expect(Object.keys(state.files).every(key => key.startsWith('.claude/'))).toBe(true)
  f.ok('uninstall')
  for (const key of old.assets.skills)
    expect(fs.readFileSync(path.join(f.project, `skills/${key}/SKILL.md`), 'utf8')).toBe('user')
}, 30000)
