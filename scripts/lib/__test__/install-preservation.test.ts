import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, expect, it, vi } from 'vitest'
import { findHostConfig } from '../hosts.js'
import { cleanupLegacyHostSkillLinks, ensureGlobalSkillLink, ensureInstallRoot, getDefaultInstallPaths, preflightInstallProjections, projectHostById, projectSkillsToHost, projectToHost, rebuildVendorSkillLinks } from '../install.js'
import { syncToHosts, verifyHosts } from '../tool.js'
import * as verification from '../verify.js'

// These fixtures already contain their source tree. Never run a checkout or a setup command.
vi.mock(import('../vendor-sync.js'), async original => ({
  ...await original(),
  ensureVendorRepo: vi.fn(),
  verifyVendorRepoRevision: vi.fn(),
}))

const temporary: string[] = []
const type = process.platform === 'win32' ? 'junction' : 'dir'

// Exercise the general Skill fallback independently of the native adapter.
const nativeCommands = findHostConfig('claude')!.commands
afterEach(() => {
  findHostConfig('claude')!.commands = nativeCommands
  vi.restoreAllMocks()
  vi.unstubAllEnvs()
  for (const directory of temporary.splice(0))
    fs.rmSync(directory, { recursive: true, force: true })
})

function write(filename: string, content: string) {
  fs.mkdirSync(path.dirname(filename), { recursive: true })
  fs.writeFileSync(filename, content)
  return filename
}

function link(source: string, target: string) {
  fs.mkdirSync(path.dirname(target), { recursive: true })
  fs.symlinkSync(source, target, type)
  return fs.readlinkSync(target)
}

function fixture() {
  // The command writer resolves aliases such as /var -> /private/var before renaming.
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'airules-protect-')))
  temporary.push(root)
  const userHome = path.join(root, 'user')
  const paths = getDefaultInstallPaths(userHome)
  const vendor = path.join(paths.moluoHome, 'vendor', 'skills')
  const shared = paths.globalAgentSkillsHome
  const host = path.join(userHome, '.codex')
  const privateSkills = path.join(host, 'skills')
  fs.mkdirSync(host, { recursive: true })
  fs.mkdirSync(vendor, { recursive: true })
  return { root, paths, userHome, vendor, shared, host, privateSkills }
}

it.each(['directory', 'empty', 'file', 'link', 'broken', 'alias'] as const)('refuses %s collisions before creating or retiring any other skill', (kind) => {
  const { paths, userHome, vendor, shared } = fixture()
  const conflict = path.join(shared, 'review')
  const personal = path.join(userHome, 'personal', 'review')
  const obsolete = path.join(shared, 'obsolete')
  const before = link(path.join(vendor, 'obsolete'), obsolete)
  write(path.join(vendor, 'alpha', 'SKILL.md'), 'new')
  const managed = path.join(vendor, 'review')
  write(path.join(managed, 'SKILL.md'), 'incoming')
  if (kind === 'directory') {
    write(path.join(conflict, 'SKILL.md'), 'personal')
  }
  else if (kind === 'empty') {
    fs.mkdirSync(conflict)
  }
  else if (kind === 'file') {
    write(conflict, 'personal')
  }
  else {
    if (kind === 'link')
      write(path.join(personal, 'SKILL.md'), 'personal')
    if (kind === 'alias')
      link(managed, personal)
    link(personal, conflict)
  }
  const original = fs.lstatSync(conflict)
  const originalLink = original.isSymbolicLink() ? fs.readlinkSync(conflict) : undefined
  expect(() => ensureGlobalSkillLink(paths)).toThrow(/Skill target conflict.*review/u)
  expect(fs.lstatSync(conflict).ino).toBe(original.ino)
  if (originalLink)
    expect(fs.readlinkSync(conflict)).toBe(originalLink)
  if (kind === 'directory' || kind === 'link')
    expect(fs.readFileSync(path.join(conflict, 'SKILL.md'), 'utf8')).toBe('personal')
  if (kind === 'file')
    expect(fs.readFileSync(conflict, 'utf8')).toBe('personal')
  expect(fs.readlinkSync(obsolete)).toBe(before)
  expect(fs.lstatSync(path.join(shared, 'alpha'), { throwIfNoEntry: false })).toBeUndefined()
})

it('ignores the invocation directory, unrelated dangling links and aliases into the managed tree', () => {
  const { paths, userHome, vendor, shared } = fixture()
  const personal = path.join(userHome, 'my-skills', 'mine')
  write(path.join(personal, 'SKILL.md'), 'personal')
  write(path.join(vendor, 'review', 'SKILL.md'), 'managed')
  const links = new Map([
    ['mine', personal],
    ['dangling', path.join(userHome, 'my-skills', 'missing')],
    ['alias', path.join(vendor, 'review')],
    ['private', path.join(paths.moluoHome, 'local', 'private')],
  ])
  for (const [name, source] of links)
    links.set(name, link(source, path.join(shared, name)))
  vi.spyOn(process, 'cwd').mockReturnValue(userHome)
  ensureGlobalSkillLink(paths)
  ensureGlobalSkillLink(paths)
  for (const [name, before] of links)
    expect(fs.readlinkSync(path.join(shared, name))).toBe(before)
  expect(fs.readFileSync(path.join(personal, 'SKILL.md'), 'utf8')).toBe('personal')
  expect(fs.realpathSync(path.join(shared, 'review'))).toBe(fs.realpathSync(path.join(vendor, 'review')))
})

it.each(['.agents', '.agents/skills', '.codex', '.codex/skills'])('never mutates an alternate tree through %s', (relative) => {
  const { paths, root, userHome, vendor, privateSkills, host } = fixture()
  const alternate = path.join(root, 'alternate')
  const target = path.join(userHome, relative)
  if (relative === '.codex')
    fs.rmdirSync(host)
  const alternateSkills = relative.endsWith('/skills') ? alternate : path.join(alternate, 'skills')
  const protectedLink = path.join(alternateSkills, 'old')
  const old = link(path.join(vendor, 'old'), protectedLink)
  const before = link(alternate, target)
  write(path.join(vendor, 'review', 'SKILL.md'), 'managed')
  write(path.join(paths.moluoHome, 'vendor', 'commands', 'run.md'), 'command')
  if (relative.startsWith('.agents'))
    expect(() => ensureInstallRoot(paths)).toThrow(/conflict/u)
  expect(() => projectHostById('codex', userHome, paths.moluoHome)).toThrow(/conflict|symlink/u)
  cleanupLegacyHostSkillLinks(privateSkills, userHome, paths.moluoHome)
  expect(fs.readlinkSync(target)).toBe(before)
  expect(fs.readlinkSync(protectedLink)).toBe(old)
  expect(fs.readdirSync(alternateSkills)).toEqual(['old'])
})

it('migrates a legacy projection, retires both owned hops and keeps an unrelated missing canonical reference', () => {
  const { paths, userHome, vendor, shared, privateSkills } = fixture()
  write(path.join(vendor, 'review', 'SKILL.md'), 'v1')
  link(vendor, shared)
  link(vendor, privateSkills)
  projectSkillsToHost(userHome, paths.moluoHome, privateSkills)
  const target = path.join(privateSkills, 'review')
  expect(fs.lstatSync(shared).isDirectory()).toBe(true)
  expect(fs.lstatSync(privateSkills).isDirectory()).toBe(true)
  expect(fs.readFileSync(path.join(target, 'SKILL.md'), 'utf8')).toBe('v1')
  const unrelated = path.join(privateSkills, 'personal')
  const before = link(path.join(shared, 'personal'), unrelated)
  fs.rmSync(path.join(vendor, 'review'), { recursive: true })
  projectSkillsToHost(userHome, paths.moluoHome, privateSkills)
  expect(fs.lstatSync(path.join(shared, 'review'), { throwIfNoEntry: false })).toBeUndefined()
  expect(fs.lstatSync(target, { throwIfNoEntry: false })).toBeUndefined()
  expect(fs.readlinkSync(unrelated)).toBe(before)
})

function stagedFixture(host = 'codex') {
  if (host === 'claude' || host === 'all')
    delete findHostConfig('claude')!.commands
  const f = fixture()
  const repoRoot = path.join(f.root, 'repo')
  const home = f.paths.moluoHome
  const role = path.join(home, 'vendor', 'repos', 'example', 'bundles', 'demo')
  const contract = `schema_version: 2
role_id: demo
provides: { capabilities: [] }
installation:
  hosts: [${host === 'all' ? 'codex, claude' : host}]
  role_vendor:
    name: example
    source: https://example.invalid/demo.git
    projections: [{ kind: role-assets, source_dir: bundles/demo }]
`
  write(path.join(repoRoot, 'bundles', 'demo', 'role.yaml'), contract)
  write(path.join(role, 'role.yaml'), contract)
  fs.mkdirSync(path.join(f.userHome, host === 'all' ? '.claude' : `.${host}`), { recursive: true })
  const options = { userHome: f.userHome, repoRoot, home, host, role: 'demo', skipVendors: true, verify: true }
  return { ...f, role, home, options }
}

it.each(['shared', 'private', 'command', 'dangling-command'] as const)('leaves the installed version intact on a staged %s conflict, then upgrades and reinstalls', async (kind) => {
  const { options, role, shared, privateSkills, userHome, home } = stagedFixture(kind === 'private' ? 'claude' : 'codex')
  options.skipVendors = kind !== 'shared'
  const oldSkill = path.join(role, 'skills', 'old')
  const oldEntry = path.join(shared, 'old', 'SKILL.md')
  const installedEntry = path.join(home, 'roles', 'demo', 'skills', 'old', 'SKILL.md')
  write(path.join(oldSkill, 'SKILL.md'), 'v1')
  await syncToHosts(options)
  const privateRoot = path.join(userHome, '.claude', 'skills')
  const command = kind === 'command' || kind === 'dangling-command'
  const target = path.join(kind === 'command' ? privateSkills : kind === 'private' ? privateRoot : shared, 'review')
  const dangling = kind === 'dangling-command'
  const original = dangling ? link(path.join(userHome, 'other', 'review'), target) : write(path.join(target, 'SKILL.md'), 'personal')
  fs.rmSync(oldSkill, { recursive: true })
  write(path.join(role, 'skills', 'new', 'SKILL.md'), 'v2')
  if (command)
    write(path.join(role, 'commands', 'review.md'), 'review v2')
  else
    write(path.join(role, 'skills', 'review', 'SKILL.md'), 'review v2')
  await expect(syncToHosts(options)).rejects.toThrow(/conflict.*review/u)
  expect(fs.readFileSync(oldEntry, 'utf8')).toBe('v1')
  expect(fs.readFileSync(installedEntry, 'utf8')).toBe('v1')
  expect(fs.existsSync(path.join(shared, 'new'))).toBe(false)
  if (dangling)
    expect(fs.readlinkSync(target)).toBe(original)
  else
    expect(fs.readFileSync(original, 'utf8')).toBe('personal')
  fs.renameSync(target, path.join(userHome, 'preserved'))
  await syncToHosts(options)
  await syncToHosts(options)
  expect(await verifyHosts(options)).toEqual([options.host])
  expect(fs.lstatSync(path.join(shared, 'old'), { throwIfNoEntry: false })).toBeUndefined()
  expect(fs.readFileSync(path.join(shared, 'new', 'SKILL.md'), 'utf8')).toBe('v2')
  const review = command ? path.join(privateSkills, 'review') : target
  expect(fs.readFileSync(path.join(review, 'SKILL.md'), 'utf8')).toContain('review v2')
})

it('upgrades ordinary skills into fallback commands and back without adopting personal files', async () => {
  const { role, userHome, options } = stagedFixture('claude')
  const skill = path.join(role, 'skills', 'review')
  const command = path.join(role, 'commands', 'review.md')
  const target = path.join(userHome, '.claude', 'skills', 'review')
  write(path.join(skill, 'SKILL.md'), 'v1')
  await syncToHosts(options)
  fs.rmSync(skill, { recursive: true })
  write(command, 'command v2')
  await syncToHosts(options)
  expect(fs.lstatSync(target).isDirectory()).toBe(true)
  const personal = write(path.join(target, 'notes.txt'), 'personal')
  fs.unlinkSync(command)
  write(path.join(skill, 'SKILL.md'), 'v3')
  await expect(syncToHosts(options)).rejects.toThrow(/unmanaged files/u)
  expect(fs.readFileSync(personal, 'utf8')).toBe('personal')
  expect(fs.readFileSync(path.join(target, 'SKILL.md'), 'utf8')).toContain('command v2')
  fs.unlinkSync(personal)
  await syncToHosts(options)
  expect(fs.lstatSync(target).isSymbolicLink()).toBe(true)
  expect(fs.readFileSync(path.join(target, 'SKILL.md'), 'utf8')).toBe('v3')
})

it('upgrades legacy nested projections and ignores same-name links through an unmanaged alias', () => {
  const { paths, vendor, shared, userHome } = fixture()
  const old = path.join(vendor, 'workflow', 'review')
  write(path.join(old, 'SKILL.md'), 'nested')
  ensureGlobalSkillLink(paths)
  const target = path.join(shared, 'review')
  expect(fs.realpathSync(target)).toBe(fs.realpathSync(old))
  fs.renameSync(old, path.join(vendor, 'review'))
  ensureGlobalSkillLink(paths)
  expect(fs.readFileSync(path.join(target, 'SKILL.md'), 'utf8')).toBe('nested')

  const userAlias = path.join(userHome, 'alias')
  link(vendor, userAlias)
  fs.unlinkSync(target)
  const before = link(path.join(userAlias, 'review'), target)
  expect(() => ensureGlobalSkillLink(paths)).toThrow(/Skill target conflict.*review/u)
  expect(fs.readlinkSync(target)).toBe(before)
})

it('refuses case-conflicting entries and leaves a pre-existing personal directory untouched', () => {
  const { paths, vendor, shared } = fixture()
  const personal = write(path.join(shared, 'Review', 'SKILL.md'), 'personal')
  write(path.join(vendor, 'review', 'SKILL.md'), 'managed')
  expect(() => ensureGlobalSkillLink(paths)).toThrow(/Skill target conflict.*Review/u)
  expect(fs.readFileSync(personal, 'utf8')).toBe('personal')
})

it('preserves unrelated entries and edited metadata when rebuilding legacy vendor links', async () => {
  const { root, paths, vendor } = fixture()
  const homeDir = paths.moluoHome
  const manifestPath = write(path.join(root, 'manifest.mjs'), `export const vendors = [{
    name: 'example', source: 'https://example.invalid/demo.git',
    projections: [{ kind: 'skills', sourceBaseDir: 'skills', skills: ['review'] }],
  }]`)
  write(path.join(homeDir, 'vendor', 'repos', 'example', 'skills', 'review', 'SKILL.md'), 'managed')
  const personal = write(path.join(vendor, 'personal', 'notes.md'), 'personal')
  const dangling = path.join(vendor, 'missing')
  const before = link(path.join(root, 'unknown'), dangling)
  await rebuildVendorSkillLinks({ homeDir, manifestPath })
  await rebuildVendorSkillLinks({ homeDir, manifestPath })
  const ignore = path.join(vendor, '.gitignore')
  fs.appendFileSync(ignore, 'my-rule\n')
  await expect(rebuildVendorSkillLinks({ homeDir, manifestPath })).rejects.toThrow(/conflict.*\.gitignore/u)
  expect(fs.readFileSync(ignore, 'utf8')).toContain('my-rule')
  expect(fs.readFileSync(personal, 'utf8')).toBe('personal')
  expect(fs.readlinkSync(dangling)).toBe(before)
  expect(fs.readFileSync(path.join(vendor, 'review', 'SKILL.md'), 'utf8')).toBe('managed')
})

it('keeps resource aliases, embedded packages and unproven dangling nested references in both layers', () => {
  const { paths, vendor, shared, privateSkills, userHome } = fixture()
  write(path.join(vendor, 'parent', 'SKILL.md'), 'managed')
  write(path.join(vendor, 'parent', 'reader', 'index.html'), 'resource')
  write(path.join(vendor, 'parent', 'examples', 'SKILL.md'), 'example')
  const sources = [
    path.join(vendor, 'parent', 'reader'),
    path.join(vendor, 'parent', 'examples'),
    path.join(vendor, 'parent', 'missing'),
    path.join(vendor, 'other', 'dangling'),
  ]
  const original = new Map<string, string>()
  for (const root of [shared, privateSkills]) {
    for (const source of sources) {
      const target = path.join(root, path.basename(source))
      original.set(target, link(source, target))
    }
  }
  ensureGlobalSkillLink(paths)
  cleanupLegacyHostSkillLinks(privateSkills, userHome, paths.moluoHome)
  for (const [target, before] of original)
    expect(fs.readlinkSync(target)).toBe(before)
  write(path.join(vendor, 'reader', 'SKILL.md'), 'new skill')
  expect(() => ensureGlobalSkillLink(paths)).toThrow(/conflict.*reader/u)
  expect(fs.readFileSync(path.join(shared, 'reader', 'index.html'), 'utf8')).toBe('resource')
})

function rejectOneRename(target: string) {
  const rename = fs.renameSync.bind(fs)
  let failed = false
  return vi.spyOn(fs, 'renameSync').mockImplementation((source, destination) => {
    if (!failed && String(destination) === target) {
      failed = true
      throw new Error('injected write failure')
    }
    rename(source, destination)
  })
}

it('restores both old skill hops after an interrupted command migration and supports an unchanged retry', async () => {
  const { role, userHome, shared, options, home } = stagedFixture('claude')
  const skill = path.join(role, 'skills', 'review')
  const target = path.join(userHome, '.claude', 'skills', 'review')
  const canonical = path.join(shared, 'review')
  const dangling = path.join(userHome, '.claude', 'skills', 'personal')
  const unrelated = link(path.join(shared, 'personal'), dangling)
  write(path.join(skill, 'SKILL.md'), 'v1')
  await syncToHosts(options)
  const oldLinks = [canonical, target].map(filename => fs.readlinkSync(filename))
  fs.rmSync(skill, { recursive: true })
  write(path.join(role, 'commands', 'review.md'), 'command v2')
  const failure = rejectOneRename(path.join(target, 'agents', 'openai.yaml'))
  await expect(syncToHosts(options)).rejects.toThrow(/injected write failure/u)
  failure.mockRestore()
  expect([canonical, target].map(filename => fs.readlinkSync(filename))).toEqual(oldLinks)
  expect(fs.readFileSync(path.join(target, 'SKILL.md'), 'utf8')).toBe('v1')
  expect(fs.readFileSync(path.join(home, 'roles', 'demo', 'skills', 'review', 'SKILL.md'), 'utf8')).toBe('v1')
  await syncToHosts(options)
  expect(await verifyHosts(options)).toEqual(['claude'])
  expect(fs.readFileSync(path.join(target, 'SKILL.md'), 'utf8')).toContain('command v2')
  expect(fs.readlinkSync(dangling)).toBe(unrelated)
})

it.each(['default', 'configured'])('restores the installed role, shared entries and host commands on a %s Codex write failure', async (layout) => {
  const { role, userHome, root, host, shared, home, options } = stagedFixture()
  const hostHome = layout === 'configured' ? path.join(root, 'custom host') : host
  fs.mkdirSync(hostHome, { recursive: true })
  vi.spyOn(os, 'homedir').mockReturnValue(userHome)
  vi.stubEnv('CODEX_HOME', layout === 'configured' ? hostHome : '')
  const entry = path.join(role, 'skills', 'stable', 'SKILL.md')
  const old = path.join(role, 'skills', 'old')
  write(entry, 'v1')
  write(path.join(old, 'SKILL.md'), 'old v1')
  write(path.join(role, 'commands', 'keep.md'), 'command v1')
  const personal = write(path.join(hostHome, 'skills', 'personal', 'notes.txt'), 'mine')
  const inode = fs.statSync(personal).ino
  await syncToHosts(options)
  const stateDir = path.join(home, 'state', 'command-projections')
  const state = path.join(stateDir, fs.readdirSync(stateDir)[0])
  const before = fs.readFileSync(state)
  const keep = path.join(hostHome, 'skills', 'keep', 'SKILL.md')
  const command = fs.readFileSync(keep, 'utf8')
  const fresh = path.join(hostHome, 'skills', 'new-command')
  write(entry, 'v2')
  fs.rmSync(old, { recursive: true })
  write(path.join(role, 'skills', 'added', 'SKILL.md'), 'new v2')
  write(path.join(role, 'commands', 'keep.md'), 'command v2')
  write(path.join(role, 'commands', 'new-command.md'), 'new command')
  const failure = rejectOneRename(path.join(fresh, 'SKILL.md'))
  await expect(syncToHosts(options)).rejects.toThrow(/injected write failure/u)
  failure.mockRestore()
  expect(fs.readFileSync(path.join(home, 'roles', 'demo', 'skills', 'stable', 'SKILL.md'), 'utf8')).toBe('v1')
  expect(fs.readFileSync(path.join(shared, 'stable', 'SKILL.md'), 'utf8')).toBe('v1')
  expect(fs.readFileSync(path.join(shared, 'old', 'SKILL.md'), 'utf8')).toBe('old v1')
  expect(fs.lstatSync(path.join(shared, 'added'), { throwIfNoEntry: false })).toBeUndefined()
  expect(fs.lstatSync(fresh, { throwIfNoEntry: false })).toBeUndefined()
  expect(fs.readFileSync(keep, 'utf8')).toBe(command)
  expect(fs.readFileSync(state)).toEqual(before)
  expect(fs.statSync(personal).ino).toBe(inode)
  expect(fs.readdirSync(home).some(name => name.startsWith('.airules-vendor-'))).toBe(false)
  await syncToHosts(options)
  expect(await verifyHosts(options)).toEqual(['codex'])
  expect(fs.readFileSync(keep, 'utf8')).toContain('command v2')
  expect(fs.readFileSync(path.join(shared, 'added', 'SKILL.md'), 'utf8')).toBe('new v2')
  expect(fs.readFileSync(path.join(fresh, 'SKILL.md'), 'utf8')).toContain('new command')
  expect(fs.readFileSync(personal, 'utf8')).toBe('mine')
  if (layout === 'configured')
    expect(fs.readdirSync(host)).toEqual([])
})

it.each(['global', 'last host'])('rolls back a %s verification failure, including previously projected hosts and command state', async (stage) => {
  const { role, userHome, shared, home, options, privateSkills } = stagedFixture('all')
  const old = path.join(role, 'skills', 'old')
  const second = path.join(userHome, '.claude', 'skills')
  write(path.join(old, 'SKILL.md'), 'old v1')
  write(path.join(role, 'commands', 'keep.md'), 'command v1')
  await syncToHosts(options)
  const state = path.join(home, 'state', 'command-projections')
  const states = fs.readdirSync(state).map(name => path.join(state, name))
  const files = [...states, ...[privateSkills, second].map(dir => path.join(dir, 'keep', 'SKILL.md'))]
  const before = files.map(filename => fs.readFileSync(filename))
  const personal = write(path.join(second, 'keep', 'notes.txt'), 'mine')
  const original = fs.statSync(personal).ino
  fs.rmSync(old, { recursive: true })
  write(path.join(role, 'skills', 'added', 'SKILL.md'), 'v2')
  write(path.join(role, 'commands', 'keep.md'), 'command v2')
  const originalVerify = verification.verifyHostStatus
  const failure = stage === 'global'
    ? vi.spyOn(verification, 'verifyGlobalAgentSkills').mockResolvedValueOnce(false)
    : vi.spyOn(verification, 'verifyHostStatus').mockImplementation((...args) => {
        if (args[0] !== 'codex')
          return originalVerify(...args)
        expect(fs.readFileSync(path.join(privateSkills, 'keep', 'SKILL.md'), 'utf8')).toContain('command v2')
        return 'failed'
      })
  await expect(syncToHosts(options)).rejects.toThrow(/verification failed/u)
  failure.mockRestore()
  expect(files.map(filename => fs.readFileSync(filename))).toEqual(before)
  for (const root of [shared, second]) {
    expect(fs.readFileSync(path.join(root, 'old', 'SKILL.md'), 'utf8')).toBe('old v1')
    expect(fs.lstatSync(path.join(root, 'added'), { throwIfNoEntry: false })).toBeUndefined()
  }
  expect(fs.statSync(personal).ino).toBe(original)
  await syncToHosts(options)
  expect(await verifyHosts(options)).toEqual(['claude', 'codex'])
  expect(fs.readFileSync(personal, 'utf8')).toBe('mine')
})

it('recognizes old nested skills across staging, restores direct host links and keeps a resource alias', async () => {
  const { role, vendor, shared, options, privateSkills } = stagedFixture()
  const nested = path.join(vendor, 'group', 'review')
  write(path.join(nested, 'SKILL.md'), 'nested old')
  const canonical = path.join(shared, 'review')
  const direct = path.join(privateSkills, 'review')
  const original = [canonical, direct].map(target => link(nested, target))
  const resource = path.join(vendor, 'parent', 'reader')
  write(path.join(vendor, 'parent', 'SKILL.md'), 'parent')
  write(path.join(resource, 'index.html'), 'resource')
  const alias = path.join(shared, 'reader')
  const before = link(resource, alias)
  write(path.join(role, 'skills', 'parent', 'SKILL.md'), 'parent')
  write(path.join(role, 'skills', 'parent', 'reader', 'index.html'), 'resource')
  write(path.join(role, 'skills', 'review', 'SKILL.md'), 'flat new')
  const failure = vi.spyOn(verification, 'verifyHostStatus').mockReturnValueOnce('failed')
  await expect(syncToHosts(options)).rejects.toThrow(/verification failed/u)
  failure.mockRestore()
  expect([canonical, direct].map(filename => fs.readlinkSync(filename))).toEqual(original)
  expect(fs.readFileSync(path.join(direct, 'SKILL.md'), 'utf8')).toBe('nested old')
  await syncToHosts(options)
  await syncToHosts(options)
  expect(fs.readFileSync(path.join(canonical, 'SKILL.md'), 'utf8')).toBe('flat new')
  expect(fs.lstatSync(direct, { throwIfNoEntry: false })).toBeUndefined()
  expect(fs.readlinkSync(alias)).toBe(before)
  expect(fs.readFileSync(path.join(alias, 'index.html'), 'utf8')).toBe('resource')
})

it('preserves an edited managed command on a role upgrade without changing the old shared entry', async () => {
  const { role, shared, privateSkills, options } = stagedFixture()
  const source = path.join(role, 'skills', 'review', 'SKILL.md')
  write(source, 'v1')
  write(path.join(role, 'commands', 'keep.md'), 'before')
  await syncToHosts(options)
  const edited = write(path.join(privateSkills, 'keep', 'SKILL.md'), 'my edits')
  const original = fs.statSync(edited).ino
  write(source, 'v2')
  write(path.join(role, 'commands', 'keep.md'), 'after')
  await expect(syncToHosts(options)).rejects.toThrow(/locally modified/u)
  expect(fs.statSync(edited).ino).toBe(original)
  expect(fs.readFileSync(edited, 'utf8')).toBe('my edits')
  expect(fs.readFileSync(path.join(shared, 'review', 'SKILL.md'), 'utf8')).toBe('v1')
})

it.skipIf(process.platform === 'win32' || process.getuid?.() === 0)('restores a command-free installation when the private directory is read-only', async () => {
  const { role, home, shared, privateSkills, options } = stagedFixture()
  const source = path.join(role, 'skills', 'review', 'SKILL.md')
  write(source, 'v1')
  await syncToHosts(options)
  fs.mkdirSync(privateSkills, { recursive: true })
  const personal = write(path.join(privateSkills, 'notes.txt'), 'mine')
  fs.chmodSync(privateSkills, 0o555)
  try {
    write(source, 'v2')
    write(path.join(role, 'commands', 'new.md'), 'new command')
    await expect(syncToHosts(options)).rejects.toThrow(/EACCES|EPERM/u)
    expect(fs.readFileSync(path.join(home, 'roles', 'demo', 'skills', 'review', 'SKILL.md'), 'utf8')).toBe('v1')
    expect(fs.readFileSync(path.join(shared, 'review', 'SKILL.md'), 'utf8')).toBe('v1')
    expect(fs.readdirSync(privateSkills)).toEqual(['notes.txt'])
  }
  finally {
    fs.chmodSync(privateSkills, 0o755)
  }
  await syncToHosts(options)
  expect(await verifyHosts(options)).toEqual(['codex'])
  expect(fs.readFileSync(personal, 'utf8')).toBe('mine')
})

it.each([
  ['default', 'fresh'],
  ['configured', 'fresh'],
  ['default', 'upgrade'],
  ['configured', 'upgrade'],
])('protects a dangling private link before creating its shared skill on a %s Codex %s and retry', async (layout, stage) => {
  const { role, options, root, userHome, host, shared, home } = stagedFixture()
  const hostHome = layout === 'configured' ? path.join(root, 'custom host') : host
  fs.mkdirSync(hostHome, { recursive: true })
  vi.spyOn(os, 'homedir').mockReturnValue(userHome)
  vi.stubEnv('CODEX_HOME', layout === 'configured' ? hostHome : '')
  const stable = path.join(role, 'skills', 'stable', 'SKILL.md')
  if (stage === 'upgrade') {
    write(stable, 'v1')
    await syncToHosts(options)
  }
  const sharedSkill = path.join(shared, 'review')
  const target = path.join(hostHome, 'skills', 'review')
  const destination = layout === 'configured' && process.platform !== 'win32'
    ? path.relative(path.dirname(target), sharedSkill)
    : sharedSkill
  const original = link(destination, target)
  const inode = fs.lstatSync(target).ino
  write(stable, 'v2')
  write(path.join(role, 'skills', 'review', 'SKILL.md'), 'new')
  for (let attempt = 0; attempt < 2; attempt++) {
    await expect(syncToHosts(options)).rejects.toThrow(/Skill target conflict.*review/u)
    expect(fs.readlinkSync(target)).toBe(original)
    expect(fs.lstatSync(target).ino).toBe(inode)
    expect(fs.lstatSync(sharedSkill, { throwIfNoEntry: false })).toBeUndefined()
    expect(fs.existsSync(path.join(home, 'vendor', 'skills', 'review'))).toBe(false)
    if (stage === 'upgrade')
      expect(fs.readFileSync(path.join(shared, 'stable', 'SKILL.md'), 'utf8')).toBe('v1')
    else
      expect(fs.existsSync(path.join(home, 'roles', 'demo'))).toBe(false)
  }
})

it('rechecks a private link created after preflight before writing any shared links', () => {
  const { paths, shared, vendor, privateSkills } = fixture()
  const skills = ['alpha', 'review'].map(name => ({ name, source: path.join(vendor, name) }))
  for (const { source } of skills)
    write(path.join(source, 'SKILL.md'), 'new')
  preflightInstallProjections(paths, ['codex'], path.dirname(vendor), skills)
  const target = path.join(privateSkills, 'review')
  const original = link(path.join(shared, 'review'), target)
  const inode = fs.lstatSync(target).ino
  expect(() => ensureGlobalSkillLink(paths)).toThrow(/Skill target conflict.*review/u)
  expect(fs.readlinkSync(target)).toBe(original)
  expect(fs.lstatSync(target).ino).toBe(inode)
  expect(fs.existsSync(shared)).toBe(false)
})

it.each([false, true])('guards standalone host projection before creating a shared hop (projectSkills=%s)', (projectSkills) => {
  const { paths, host, shared, privateSkills, vendor } = fixture()
  const target = path.join(privateSkills, 'review')
  const original = link(path.join(shared, 'review'), target)
  write(path.join(vendor, 'review', 'SKILL.md'), 'new')
  expect(() => projectToHost({ ...paths, hostHome: host, projectSkills })).toThrow(/Skill target conflict.*review/u)
  expect(fs.readlinkSync(target)).toBe(original)
  expect(fs.existsSync(shared)).toBe(false)
})

it('still migrates an existing private link backed by a managed shared skill', async () => {
  const { role, options, shared, privateSkills } = stagedFixture()
  const source = write(path.join(role, 'skills', 'review', 'SKILL.md'), 'v1')
  await syncToHosts(options)
  const sharedSkill = path.join(shared, 'review')
  const target = path.join(privateSkills, 'review')
  link(sharedSkill, target)
  write(source, 'v2')
  await syncToHosts(options)
  expect(fs.lstatSync(target, { throwIfNoEntry: false })).toBeUndefined()
  expect(fs.readFileSync(path.join(sharedSkill, 'SKILL.md'), 'utf8')).toBe('v2')
})

it('rejects a private dangling link to an absent same-name canonical entry during a command install', async () => {
  const { role, options, shared, userHome } = stagedFixture('claude')
  const target = path.join(userHome, '.claude', 'skills', 'review')
  const before = link(path.join(shared, 'review'), target)
  write(path.join(role, 'commands', 'review.md'), 'command')
  await expect(syncToHosts(options)).rejects.toThrow(/symlink/u)
  expect(fs.readlinkSync(target)).toBe(before)
  expect(fs.lstatSync(path.join(shared, 'review'), { throwIfNoEntry: false })).toBeUndefined()
})

it('restores a fallback command and policy when the replacing skill fails verification', async () => {
  const { role, userHome, options, shared } = stagedFixture('claude')
  const target = path.join(userHome, '.claude', 'skills', 'review')
  const source = write(path.join(role, 'commands', 'review.md'), 'original command')
  await syncToHosts(options)
  const files = [path.join(target, 'SKILL.md'), path.join(target, 'agents', 'openai.yaml')]
  const before = files.map(entry => fs.readFileSync(entry))
  fs.unlinkSync(source)
  write(path.join(role, 'skills', 'review', 'SKILL.md'), 'new skill')
  const failure = vi.spyOn(verification, 'verifyHostStatus').mockReturnValueOnce('failed')
  await expect(syncToHosts(options)).rejects.toThrow(/verification failed/u)
  failure.mockRestore()
  expect(fs.lstatSync(target).isDirectory()).toBe(true)
  expect(files.map(entry => fs.readFileSync(entry))).toEqual(before)
  expect(fs.lstatSync(path.join(shared, 'review'), { throwIfNoEntry: false })).toBeUndefined()
  await syncToHosts(options)
  expect(fs.lstatSync(target).isSymbolicLink()).toBe(true)
  expect(await verifyHosts(options)).toEqual(['claude'])
})
