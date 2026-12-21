import type { TestContext } from 'vitest'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { expect, it, vi } from 'vitest'
import { parse, stringify } from 'yaml'
import { syncToHosts, uninstallProject, verifyHosts } from '../tool.js'
import * as vendorSync from '../vendor-sync.js'

function write(file: string, text: string) {
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, text)
}

function fixture({ onTestFinished }: TestContext) {
  const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'airules-demo-')))
  const project = path.join(base, 'project')
  const repoRoot = path.join(base, 'installer')
  const userHome = path.join(base, 'user')
  const home = path.join(userHome, '.moluoxixi')
  const source = path.join(base, 'source')
  const bootstrap = path.join(repoRoot, 'bundles/demo/role.yaml')
  const receipt = path.join(project, '.airules/demo.json')
  const skill = path.join(project, '.agents/skills/note')
  const role = path.join(project, '.codex/agents/writer.toml')
  const options = { repoRoot, userHome, home, project, role: 'demo', host: 'all', verify: true, skipVendors: false }
  fs.mkdirSync(project)
  fs.mkdirSync(userHome)
  const contract = {
    schema_version: 2,
    role_id: 'demo',
    role_version: '1.0',
    provides: { capabilities: [] },
    installation: {
      hosts: ['codex'],
      project: { agents: ['writer'], commands: [] as string[] },
      assets: { skills: 'skills' },
      distribution: { required_skill_files: { note: ['SKILL.md'] } },
      role_vendor: {
        name: 'demo',
        source: 'https://example.invalid/demo.git',
        projections: [{ kind: 'role-assets', source_dir: 'bundles/demo' }],
      },
    },
  }
  function publish() {
    write(bootstrap, stringify(contract))
    write(path.join(source, 'role.yaml'), stringify(contract))
  }
  publish()
  write(path.join(source, 'skills/note/SKILL.md'), 'first')
  write(path.join(source, 'agents/writer.toml'), 'name = "writer"\n')
  const download = vi.spyOn(vendorSync, 'ensureVendorRepo').mockImplementation((scratch, vendor) => {
    const clone = path.join(scratch, vendor.cloneDir)
    fs.cpSync(source, path.join(clone, 'bundles/demo'), { recursive: true })
    return clone
  })
  onTestFinished(() => {
    vi.restoreAllMocks()
    vi.unstubAllEnvs()
    fs.rmSync(base, { recursive: true, force: true })
  })
  return { options, base, project, userHome, home, contract, bootstrap, receipt, source, skill, role, publish, download }
}

it('projects an explicit manual flag only when native Codex metadata is absent', async (ctx) => {
  const { options, source, skill } = fixture(ctx)
  const original = path.join(source, 'skills/note')
  const policy = 'agents/openai.yaml'
  const markdown = (flag: string) => `---\r\nname: note\r\ndisable-model-invocation: ${flag}\r\n---\r\ndisable-model-invocation: true\r\n`
  for (const flag of ['false', '"true"', 'true']) {
    write(path.join(original, 'SKILL.md'), markdown(flag))
    await syncToHosts(options)
    expect(fs.readFileSync(path.join(skill, 'SKILL.md'), 'utf8')).toBe(markdown(flag))
    expect(fs.existsSync(path.join(skill, policy))).toBe(flag === 'true')
    expect(fs.existsSync(path.join(original, policy))).toBe(false)
  }
  const native = 'interface:\n  display_name: Note\npolicy:\n  allow_implicit_invocation: true\n'
  write(path.join(original, policy), native)
  await syncToHosts(options)
  expect(fs.readFileSync(path.join(skill, policy), 'utf8')).toBe(native)
})

it('rejects ambiguous or global destinations before fetching a project bundle', async (ctx) => {
  const { options, base, userHome, project, home, download } = fixture(ctx)
  const custom = path.join(base, 'custom-codex')
  vi.stubEnv('CODEX_HOME', custom)
  for (const directory of [home, custom, '.agents', '.codex'])
    fs.mkdirSync(path.resolve(userHome, directory), { recursive: true })
  for (const directory of [base, userHome, home, custom, path.join(userHome, '.agents'), path.join(userHome, '.codex')])
    await expect(syncToHosts({ ...options, project: directory })).rejects.toThrow(/user or host/u)
  await expect(syncToHosts({ ...options, project: path.join(base, 'missing') })).rejects.toThrow(/does not exist/u)
  await expect(syncToHosts({ ...options, skipVendors: true })).rejects.toThrow(/--skip-vendors/u)
  await expect(syncToHosts({ ...options, host: 'claude' })).rejects.toThrow(/does not support/u)
  await expect(syncToHosts({ ...options, project: '' })).rejects.toThrow(/--project/u)
  expect(fs.readdirSync(project)).toEqual([])
  expect(download).not.toHaveBeenCalled()
})

it('does not fall back to the user layer on an unsupported --project or uninstall', async (ctx) => {
  const { options, bootstrap, contract, download, userHome } = fixture(ctx)
  write(bootstrap, stringify({ ...contract, installation: { ...contract.installation, project: undefined } }))
  for (const action of [syncToHosts, verifyHosts, uninstallProject])
    await expect(action(options)).rejects.toThrow(/does not support --project/u)
  await expect(uninstallProject({ ...options, project: undefined })).rejects.toThrow(/does not support/u)
  expect(download).not.toHaveBeenCalled()
  expect(fs.readdirSync(userHome)).toEqual([])
})

it('keeps setup actions, invalid names and duplicate targets out of project bundles', async (ctx) => {
  const { options, bootstrap, contract, download } = fixture(ctx)
  const { installation } = contract
  for (const invalid of [
    { hosts: ['codex', 'unsupported'] },
    { project: { agents: ['writer', 'writer'], commands: [] } },
    { project: { agents: ['../escape'], commands: [] } },
    { project: { agents: [], commands: ['note'] } },
    { distribution: { required_skill_files: { note: ['install.py'] }, optional_setup: { codex: 'note/install.py' } } },
    { role_vendor: { ...installation.role_vendor, setup: [{ command: 'install' }] } },
  ]) {
    write(bootstrap, stringify({ ...contract, installation: { ...installation, ...invalid } }))
    await expect(syncToHosts(options)).rejects.toThrow(/project|role name|setup|unknown host/iu)
  }
  expect(download).not.toHaveBeenCalled()
})

it('keeps unmanaged files, case collisions, redirected parents and active work intact', async (ctx) => {
  const { options, project, userHome, skill, role, download } = fixture(ctx)
  write(role, 'mine')
  await expect(syncToHosts(options)).rejects.toThrow(/Unmanaged/u)
  expect(fs.readFileSync(role, 'utf8')).toBe('mine')
  fs.rmSync(role)
  fs.mkdirSync(path.join(path.dirname(skill), 'Note'), { recursive: true })
  await expect(syncToHosts(options)).rejects.toThrow(/case collision/u)
  fs.rmSync(path.join(project, '.agents'), { recursive: true })
  fs.symlinkSync(userHome, path.join(project, '.agents'), 'junction')
  await expect(syncToHosts(options)).rejects.toThrow(/conflict|user or host/u)
  expect(fs.readdirSync(userHome)).toEqual([])
  fs.unlinkSync(path.join(project, '.agents'))
  const lock = path.join(project, '.airules-install.lock', 'keep')
  write(lock, 'busy')
  await expect(syncToHosts(options)).rejects.toThrow(/EEXIST|in progress/u)
  expect(fs.readFileSync(lock, 'utf8')).toBe('busy')
  expect(download).not.toHaveBeenCalled()
})

it('detects missing, edited, added and linked files, including unexpected receipt paths', async (ctx) => {
  const { options, project, receipt, skill, role } = fixture(ctx)
  await syncToHosts(options)
  const saved = fs.readFileSync(receipt, 'utf8')
  const original = fs.readFileSync(role)
  const mine = path.join(project, 'mine.txt')
  write(mine, 'personal')
  async function rejected() {
    for (const action of [syncToHosts, verifyHosts, uninstallProject])
      await expect(action(options)).rejects.toThrow()
    expect(fs.readFileSync(mine, 'utf8')).toBe('personal')
    expect(fs.existsSync(path.join(project, '.airules-install.lock'))).toBe(false)
  }
  fs.rmSync(role)
  await rejected()
  fs.writeFileSync(role, original)
  write(path.join(skill, 'extra'), 'untracked')
  await rejected()
  fs.unlinkSync(path.join(skill, 'extra'))
  fs.symlinkSync(project, path.join(skill, 'linked'), 'junction')
  await rejected()
  fs.unlinkSync(path.join(skill, 'linked'))
  write(receipt, '{')
  await rejected()
  const state = JSON.parse(saved)
  state.files['../../mine.txt'] = 'x'
  write(receipt, JSON.stringify(state))
  await rejected()
  write(receipt, saved)
  await uninstallProject(options)
  expect(fs.readdirSync(project)).toEqual(['mine.txt'])
})

it('rolls back an interrupted install, update and uninstall, preserving existing parents', async (ctx) => {
  const { options, source, project, role, receipt, skill } = fixture(ctx)
  fs.mkdirSync(path.join(project, '.codex'))
  const rename = fs.renameSync
  const failOnce = (target: string) => {
    const spy = vi.spyOn(fs, 'renameSync').mockImplementation((from, to) => {
      if (to === target || from === target) {
        spy.mockRestore()
        throw new Error('interrupted')
      }
      rename(from, to)
    })
  }
  failOnce(role)
  await expect(syncToHosts(options)).rejects.toThrow('interrupted')
  expect(fs.readdirSync(project)).toEqual(['.codex'])
  expect(fs.readdirSync(path.join(project, '.codex'))).toEqual([])
  await syncToHosts(options)
  const saved = fs.readFileSync(receipt, 'utf8')
  write(path.join(source, 'skills/note/SKILL.md'), 'second')
  for (const action of [syncToHosts, uninstallProject]) {
    failOnce(receipt)
    await expect(action(options)).rejects.toThrow('interrupted')
    expect(await verifyHosts(options)).toEqual(['codex'])
    expect(fs.readFileSync(receipt, 'utf8')).toEqual(saved)
    expect(fs.readFileSync(path.join(skill, 'SKILL.md'), 'utf8')).toBe('first')
  }
  await uninstallProject(options)
  expect(fs.readdirSync(project)).toEqual(['.codex'])
})

it('retains only verified agent digests across same-version replacements', async (ctx) => {
  const { options, receipt, source, role } = fixture(ctx)
  const relative = '.codex/agents/writer.toml'
  const read = () => JSON.parse(fs.readFileSync(receipt, 'utf8'))
  await syncToHosts(options)
  const old = read().files[relative]
  expect(read().retiredAgents).toBeUndefined()
  const since = Date.now()
  for (const name of ['second', 'third']) {
    const prior = read().files[relative]
    write(path.join(source, 'agents/writer.toml'), `name = "writer"\ndescription = "${name}"\n`)
    await syncToHosts(options)
    await verifyHosts(options)
    const history = read().retiredAgents[relative]
    expect(history[prior]).toBeGreaterThanOrEqual(since)
    expect(history[prior]).toBeLessThanOrEqual(Date.now())
    expect(history[old]).toBeGreaterThanOrEqual(since)
  }
  const journal = read()
  expect(Object.keys(journal.retiredAgents[relative])).toHaveLength(2)
  await syncToHosts(options)
  expect(read()).toEqual(journal)
  fs.appendFileSync(role, '# local change')
  await expect(syncToHosts(options)).rejects.toThrow()
  expect(read()).toEqual(journal)
  journal.retiredAgents['../outside'] = journal.retiredAgents[relative]
  write(receipt, JSON.stringify(journal))
  await expect(verifyHosts(options)).rejects.toThrow(/agent history/u)
})

it('rejects a different upstream scope or version and verifies upgrades offline', async (ctx) => {
  const { options, contract, publish, source, project, bootstrap, download } = fixture(ctx)
  const upstream = path.join(source, 'role.yaml')
  const current = parse(fs.readFileSync(bootstrap, 'utf8'))
  delete current.installation.project
  write(upstream, stringify(current))
  await expect(syncToHosts(options)).rejects.toThrow(/scope mismatch/u)
  write(upstream, stringify({ ...contract, role_version: '2.0' }))
  await expect(syncToHosts(options)).rejects.toThrow(/version/u)
  expect(fs.readdirSync(project)).toEqual([])
  publish()
  await syncToHosts(options)
  contract.role_version = '2.0'
  contract.installation.project.agents.push('editor')
  write(path.join(source, 'agents/editor.toml'), 'name = "editor"\n')
  publish()
  await expect(verifyHosts(options)).rejects.toThrow(/1.0.*2.0/u)
  await syncToHosts(options)
  expect(fs.existsSync(path.join(project, '.codex/agents/editor.toml'))).toBe(true)
  download.mockClear()
  await verifyHosts(options)
  await uninstallProject(options)
  expect(download).not.toHaveBeenCalled()
  expect(fs.readdirSync(project)).toEqual([])
})

it('leaves a newer project installation intact if it changed during download', async (ctx) => {
  const { options, source, download, receipt, skill } = fixture(ctx)
  await syncToHosts(options)
  const prior = fs.readFileSync(receipt, 'utf8')
  write(path.join(source, 'skills/note/SKILL.md'), 'update')
  const downloadSource = download.getMockImplementation()!
  download.mockImplementationOnce((scratch, vendor) => {
    const clone = downloadSource(scratch, vendor)
    const current = JSON.parse(prior)
    current.version = '2.0'
    write(receipt, JSON.stringify(current))
    return clone
  })
  await expect(syncToHosts(options)).rejects.toThrow(/changed while fetching/u)
  expect(JSON.parse(fs.readFileSync(receipt, 'utf8')).version).toBe('2.0')
  expect(fs.readFileSync(path.join(skill, 'SKILL.md'), 'utf8')).toBe('first')
})

it('restores the previous tree if removing newly empty parents fails', async (ctx) => {
  const { options, project, role, receipt } = fixture(ctx)
  await syncToHosts(options)
  const rmdir = fs.rmdirSync
  const failure = vi.spyOn(fs, 'rmdirSync').mockImplementation((dir, ...args) => {
    if (dir === path.join(project, '.codex')) {
      failure.mockRestore()
      throw new Error('busy')
    }
    rmdir(dir, ...args)
  })
  await expect(uninstallProject(options)).rejects.toThrow('busy')
  expect(fs.existsSync(receipt)).toBe(true)
  expect(fs.existsSync(role)).toBe(true)
  await verifyHosts(options)
  await uninstallProject(options)
  expect(fs.readdirSync(project)).toEqual([])
})

function dual(ctx: TestContext) {
  const f = fixture(ctx)
  f.contract.installation.hosts.push('claude')
  f.publish()
  write(path.join(f.source, 'agents/writer.toml'), 'name = "writer"\ndescription = "Write notes"\ndeveloper_instructions = "Stay concise."\n')
  const upstream = path.join(f.source, 'mcp/mcp.json')
  const toml = path.join(f.project, '.codex/config.toml')
  const json = path.join(f.project, '.mcp.json')
  const servers = {
    docs: { type: 'http', url: 'https://example.invalid/mcp', headers: { 'X-Project': 'demo' } },
    local: { command: 'node', args: ['--path', '$' + '{workspaceFolder}'] },
  }
  write(upstream, JSON.stringify({ mcpServers: servers }))
  return { ...f, servers, upstream, toml, json }
}

function stagedScript(source: string, file: string, script: string, retain = false) {
  write(path.join(source, file), script)
  return { path: file, retain, sha256: createHash('sha256').update(script).digest('hex') }
}

it('runs pinned bundle scripts once in order for a dual-host stage and retains only requested entries', async (ctx) => {
  const { options, source, contract, project, publish, receipt, skill, download } = dual(ctx)
  const first = stagedScript(source, 'scripts/first.mjs', [
    'import fs from "node:fs"',
    'const request = JSON.parse(fs.readFileSync(0, "utf8"))',
    'if (request.format !== 1 || request.role !== "demo" || request.hosts.length !== 2) process.exit(1)',
    'fs.appendFileSync(".agents/skills/note/SKILL.md", " staged")',
  ].join('\n'))
  const second = stagedScript(source, 'scripts/finish.py', [
    'from pathlib import Path',
    'import sys, json',
    'assert json.load(sys.stdin)["role"] == "demo"',
    'source = Path(".agents/skills/note/SKILL.md")',
    'assert source.read_text() == "first staged"',
    'Path(".claude/skills/note/SKILL.md").write_bytes(source.read_bytes())',
  ].join('\n'), true)
  Object.assign(contract.installation.project, { required_scripts: [first, second] })
  publish()
  await syncToHosts(options)
  const runtime = path.join(project, '.airules/demo.runtime')
  expect(fs.readdirSync(runtime)).toEqual(['finish.py'])
  expect(JSON.parse(fs.readFileSync(receipt, 'utf8')).files['.airules/demo.runtime/finish.py']).toBe(second.sha256)
  expect(fs.readFileSync(path.join(skill, 'SKILL.md'), 'utf8')).toBe('first staged')
  expect(fs.readFileSync(path.join(project, '.claude/skills/note/SKILL.md'), 'utf8')).toBe('first staged')
  expect(fs.readFileSync(path.join(source, 'skills/note/SKILL.md'), 'utf8')).toBe('first')
  fs.rmSync(path.join(source, 'scripts'), { recursive: true })
  download.mockClear()
  await verifyHosts(options)
  await uninstallProject({ ...options, host: 'claude' })
  expect(fs.existsSync(runtime)).toBe(true)
  await uninstallProject(options)
  expect(fs.readdirSync(project)).toEqual([])
  expect(download).not.toHaveBeenCalled()
})

it('keeps the previous projection and receipt when a required script is invalid, missing, redirected or fails', async (ctx) => {
  const { options, project, source, contract, publish, receipt, skill } = fixture(ctx)
  await syncToHosts(options)
  const before = fs.readFileSync(receipt)
  const entry = 'scripts/validate.mjs'
  const script = stagedScript(source, entry, 'throw new Error("invalid staged asset")')
  Object.assign(contract.installation.project, { required_scripts: [script] })
  contract.role_version = '2.0'
  publish()
  write(path.join(source, 'skills/note/SKILL.md'), 'changed')
  const rejected = async (error: RegExp) => {
    await expect(syncToHosts(options)).rejects.toThrow(error)
    expect(fs.readFileSync(receipt)).toEqual(before)
    expect(fs.readFileSync(path.join(skill, 'SKILL.md'), 'utf8')).toBe('first')
    expect(fs.existsSync(path.join(project, '.airules-install.lock'))).toBe(false)
  }
  await rejected(/invalid staged asset/u)
  const file = path.join(source, entry)
  write(file, 'process.exit(0)')
  await rejected(/differs from installer/u)
  fs.unlinkSync(file)
  await rejected(/regular file/u)
  fs.symlinkSync(path.join(source, 'skills/note/SKILL.md'), file)
  await rejected(/regular file|link|outside/u)
  fs.unlinkSync(file)
  const changed = structuredClone(contract)
  Object.assign(changed.installation.project, { required_scripts: [stagedScript(source, entry, 'process.exit(0)')] })
  write(path.join(source, 'role.yaml'), stringify(changed))
  await rejected(/differs from installer/u)
})

it('rejects malformed or unsourced required scripts at the bootstrap boundary', async (ctx) => {
  const { options, source, contract, publish, download } = fixture(ctx)
  const script = stagedScript(source, 'scripts/entry.mjs', 'process.exit(0)')
  for (const list of [
    [],
    [script, { ...script }],
    [{ ...script, path: '../entry.mjs' }],
    [{ ...script, path: 'scripts/run.sh' }],
    [{ ...script, path: 'scripts/airules.mjs' }],
    [{ ...script, retain: 'yes' }],
    [{ ...script, sha256: 'bad' }],
    [{ path: script.path }],
    [{ ...script, command: 'untrusted' }],
  ]) {
    Object.assign(contract.installation.project, { required_scripts: list })
    publish()
    await expect(syncToHosts(options)).rejects.toThrow(/required.script/iu)
  }
  expect(download).not.toHaveBeenCalled()
})

it('rejects undeclared script outputs without changing the project', async (ctx) => {
  const { options, project, source, contract, publish } = fixture(ctx)
  const script = stagedScript(source, 'scripts/extra.mjs', 'import fs from "node:fs"\nfs.writeFileSync("AGENTS.md", "unexpected")')
  Object.assign(contract.installation.project, { required_scripts: [script] })
  publish()
  write(path.join(project, 'AGENTS.md'), 'keep')
  await expect(syncToHosts(options)).rejects.toThrow(/Unexpected required script output: AGENTS.md/u)
  expect(fs.readdirSync(project)).toEqual(['AGENTS.md'])
  expect(fs.readFileSync(path.join(project, 'AGENTS.md'), 'utf8')).toBe('keep')
})

it('adds a platform, retains unrelated settings, then uninstalls each independently offline', async (ctx) => {
  const { options, project, toml, json, receipt, download } = dual(ctx)
  const original = '# user table\n[custom]\nlabel="留存"'
  write(toml, original)
  const settings = { keep: true, mcpServers: { mine: { command: 'user', env: { PERSONAL: 'private' } } } }
  write(json, JSON.stringify(settings))
  await syncToHosts({ ...options, host: 'codex' })
  expect(fs.readFileSync(json, 'utf8')).toBe(JSON.stringify(settings))
  expect(fs.readFileSync(toml, 'utf8')).toContain('http_headers')
  const claude = { ...options, host: 'claude-code' }
  await expect(verifyHosts(claude)).rejects.toThrow(/Missing project installation/u)
  await syncToHosts(claude)
  expect(await verifyHosts(options)).toEqual(['claude', 'codex'])
  const managed = fs.readFileSync(toml, 'utf8')
  await syncToHosts(options)
  expect(fs.readFileSync(toml, 'utf8')).toBe(managed)
  const value = JSON.parse(fs.readFileSync(json, 'utf8'))
  expect(value.mcpServers.local).toEqual({ type: 'stdio', command: 'node', args: ['--path', project] })
  expect(value.mcpServers.docs.headers).toEqual({ 'X-Project': 'demo' })
  expect(fs.readFileSync(receipt, 'utf8')).not.toContain('private')
  download.mockClear()
  await uninstallProject(claude)
  expect(JSON.parse(fs.readFileSync(json, 'utf8'))).toEqual(settings)
  expect(fs.readFileSync(toml, 'utf8')).toBe(managed)
  expect(fs.existsSync(path.join(project, '.claude'))).toBe(false)
  await uninstallProject(options)
  expect(fs.readFileSync(toml, 'utf8')).toBe(original)
  expect(download).not.toHaveBeenCalled()
})

it('preserves same-name conflicts, unmanaged identical servers and manual config edits', async (ctx) => {
  const { options, json, toml, project, servers } = dual(ctx)
  const other = { mcpServers: { docs: { command: 'custom' } } }
  write(json, JSON.stringify(other))
  await expect(syncToHosts(options)).rejects.toThrow(/conflict.*\.mcp.json#docs/u)
  expect(fs.readdirSync(project)).toEqual(['.mcp.json'])
  expect(JSON.parse(fs.readFileSync(json, 'utf8'))).toEqual(other)
  const borrowed = { mcpServers: { docs: servers.docs } }
  write(json, JSON.stringify(borrowed))
  await syncToHosts(options)
  const original = fs.readFileSync(toml, 'utf8')
  write(toml, original.replace('"node"', '"custom"'))
  for (const action of [syncToHosts, verifyHosts, uninstallProject])
    await expect(action(options)).rejects.toThrow(/modified/u)
  write(toml, original)
  await uninstallProject(options)
  expect(JSON.parse(fs.readFileSync(json, 'utf8'))).toEqual(borrowed)
  expect(fs.readdirSync(project)).toEqual(['.mcp.json'])
})

it('upgrades an original Codex receipt while preserving shared and unrelated project files', async (ctx) => {
  const { options, project, receipt, skill, contract, publish } = fixture(ctx)
  const local = path.join(project, '.airules/settings.json')
  write(local, '{"format":1,"theme":"dark"}')
  await syncToHosts(options)
  const { format, role, version, files, created } = JSON.parse(fs.readFileSync(receipt, 'utf8'))
  write(receipt, JSON.stringify({ format, role, version, files, created }))
  const peer = path.join(project, '.airules/previous.json')
  write(peer, JSON.stringify({ format, role: 'previous', version, files, created }))
  contract.role_version = '2.0'
  publish()
  await syncToHosts(options)
  await verifyHosts(options)
  await uninstallProject(options)
  expect(fs.readFileSync(path.join(skill, 'SKILL.md'), 'utf8')).toBe('first')
  expect(fs.readFileSync(local, 'utf8')).toBe('{"format":1,"theme":"dark"}')
})

it('shares identical assets between two roles and protects their last reference', async (ctx) => {
  const { options, source, project, toml, json, contract, download } = dual(ctx)
  const second = { ...options, role: 'another' }
  const other = structuredClone(contract)
  other.role_id = second.role
  other.installation.role_vendor.projections[0].source_dir = 'bundles/another'
  write(path.join(options.repoRoot, 'bundles/another/role.yaml'), stringify(other))
  const clone = download.getMockImplementation()!
  download.mockImplementation((scratch, vendor) => {
    const dir = clone(scratch, vendor)
    fs.cpSync(source, path.join(dir, 'bundles/another'), { recursive: true })
    write(path.join(dir, 'bundles/another/role.yaml'), stringify(other))
    return dir
  })
  await syncToHosts(options)
  await syncToHosts(second)
  const before = [toml, json].map(file => fs.readFileSync(file))
  await uninstallProject(options)
  expect([toml, json].map(file => fs.readFileSync(file))).toEqual(before)
  expect(await verifyHosts(second)).toEqual(['claude', 'codex'])
  await uninstallProject(second)
  expect(fs.readdirSync(project)).toEqual([])
})

it('rolls both configs and every managed file back on a late failure', async (ctx) => {
  const { options, toml, json, receipt, project } = dual(ctx)
  write(toml, '# keep me')
  write(json, '{"keep":true}')
  const rename = fs.renameSync
  const spy = vi.spyOn(fs, 'renameSync').mockImplementation((from, to) => {
    if (to === receipt) {
      spy.mockRestore()
      throw new Error('late failure')
    }
    rename(from, to)
  })
  await expect(syncToHosts(options)).rejects.toThrow('late failure')
  expect(fs.readdirSync(project).sort()).toEqual(['.codex', '.mcp.json'])
  expect(fs.readFileSync(json, 'utf8')).toBe('{"keep":true}')
  expect(fs.readFileSync(toml, 'utf8')).toBe('# keep me')
})
