import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, expect, it, vi } from 'vitest'
import { syncToHosts } from '../tool.js'
import { ensureVendorRepo, verifyVendorRepoRevision } from '../vendor-sync.js'

// Never contact a remote or run Git against these synthetic checkout markers.
const git = vi.hoisted(() => vi.fn())
vi.mock('node:child_process', () => ({ spawnSync: git, execFileSync: vi.fn() }))

const roots: string[] = []
const vendor = { repo: 'https://example.invalid/demo.git', cloneDir: 'vendor/repos/example', links: [] }
const type = process.platform === 'win32' ? 'junction' : 'dir'

afterEach(() => {
  git.mockReset()
  vi.unstubAllEnvs()
  for (const root of roots.splice(0))
    fs.rmSync(root, { recursive: true, force: true })
})

function write(filename: string, contents: string) {
  fs.mkdirSync(path.dirname(filename), { recursive: true })
  fs.writeFileSync(filename, contents)
  return filename
}

function fixture(custom = false) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-checkout-'))
  roots.push(root)
  const userHome = path.join(root, 'user')
  const home = custom ? path.join(root, 'custom', 'install') : path.join(userHome, '.moluoxixi')
  const checkout = path.join(home, vendor.cloneDir)
  const other = path.join(root, 'other')
  const personal = write(path.join(other, 'notes.txt'), 'personal')
  write(path.join(other, '.git', 'config'), 'same origin')
  const repoRoot = path.join(root, 'source')
  const options = { repoRoot, home, userHome, host: 'codex', role: 'demo', skipVendors: false, verify: true }
  write(path.join(repoRoot, 'bundles', 'demo', 'role.yaml'), `schema_version: 2
role_id: demo
provides: { capabilities: [] }
installation:
  hosts: [codex]
  role_vendor:
    name: example
    source: https://example.invalid/demo.git
    projections: [{ kind: role-assets, source_dir: bundles/demo }]
`)
  const identity = { top: checkout, gitDir: path.join(checkout, '.git'), common: '.git' }
  const calls: string[] = []
  git.mockImplementation((_command: string, args: string[]) => {
    const action = args[2]
    calls.push(action)
    const output: Record<string, string> = {
      'rev-parse': [identity.top, identity.gitDir, identity.common].join('\n'),
      'remote': vendor.repo,
      'ls-remote': '123\trefs/heads/main',
      'symbolic-ref': 'refs/remotes/origin/main',
    }
    return { status: 0, stdout: output[action] ?? '', stderr: '' }
  })
  return { root, home, userHome, checkout, other, personal, options, identity, calls }
}

it.each(['parent', 'root', 'vendor', 'repos', 'checkout', 'custom', 'metadata', 'objects', 'gitfile', 'broken'] as const)('rejects a redirected %s before any Git operation or staging write', async (kind) => {
  const { checkout, other, home, options, personal, userHome } = fixture(kind === 'parent' || kind === 'root' || kind === 'custom')
  const conflict = write(path.join(userHome, '.agents', 'skills', 'review', 'SKILL.md'), 'personal skill')
  const target = {
    parent: path.dirname(home),
    root: home,
    vendor: path.join(home, 'vendor'),
    repos: path.dirname(checkout),
    checkout,
    custom: checkout,
    metadata: path.join(checkout, '.git'),
    objects: path.join(checkout, '.git', 'objects'),
    gitfile: path.join(checkout, '.git'),
    broken: checkout,
  }[kind]
  if (kind === 'checkout' || kind === 'custom') {
    const contract = fs.readFileSync(path.join(options.repoRoot, 'bundles', 'demo', 'role.yaml'), 'utf8')
    write(path.join(other, 'bundles', 'demo', 'role.yaml'), contract)
    write(path.join(other, 'bundles', 'demo', 'skills', 'review', 'SKILL.md'), 'would conflict')
  }
  const contents = fs.readdirSync(other).sort()
  fs.mkdirSync(path.dirname(target), { recursive: true })
  if (kind === 'gitfile')
    write(target, `gitdir: ${path.join(other, '.git')}\n`)
  else
    fs.symlinkSync(kind === 'broken' ? path.join(other, 'absent') : other, target, type)
  const before = fs.lstatSync(target).ino
  await expect(syncToHosts(options)).rejects.toThrow(/conflict|checkout|worktree/u)
  await expect(syncToHosts({ ...options, skipVendors: true })).rejects.toThrow(/conflict|checkout|worktree/u)
  expect(() => ensureVendorRepo(home, vendor)).toThrow(/conflict|checkout|worktree/u)
  expect(() => verifyVendorRepoRevision(home, vendor)).toThrow(/conflict|checkout|worktree/u)
  expect(git).not.toHaveBeenCalled()
  expect(fs.lstatSync(target).ino).toBe(before)
  expect(fs.readFileSync(conflict, 'utf8')).toBe('personal skill')
  expect(fs.readFileSync(personal, 'utf8')).toBe('personal')
  expect(fs.readdirSync(other).sort()).toEqual(contents)
})

it.each(['top', 'gitDir', 'common'] as const)('rejects Git ownership redirected via %s even when the origin matches', (field) => {
  const { checkout, home, other, identity, calls } = fixture(true)
  fs.mkdirSync(path.join(checkout, '.git'), { recursive: true })
  identity[field] = field === 'top' ? other : path.join(other, '.git')
  expect(() => ensureVendorRepo(home, vendor)).toThrow(/worktree|checkout/u)
  expect(() => verifyVendorRepoRevision(home, vendor)).toThrow(/worktree|checkout/u)
  expect(calls.every(action => action === 'rev-parse' || action === 'remote')).toBe(true)
})

it('allows an ordinary self-contained checkout only after confirming its root and origin', () => {
  const { checkout, home, calls } = fixture()
  fs.mkdirSync(path.join(checkout, '.git'), { recursive: true })
  vi.stubEnv('GIT_WORK_TREE', path.join(home, 'outside'))
  vi.stubEnv('GIT_DIR', path.join(home, 'outside', '.git'))
  expect(ensureVendorRepo(home, vendor)).toBe(checkout)
  for (const [, , { env }] of git.mock.calls) {
    expect(env.GIT_WORK_TREE).toBeUndefined()
    expect(env.GIT_DIR).toBeUndefined()
  }
  expect(calls.slice(0, 2).sort()).toEqual(['remote', 'rev-parse'])
  expect(calls).toContain('fetch')
})

it('never clones over a personal directory or outside the checkout root', () => {
  const { checkout, home, other } = fixture()
  const personal = write(path.join(checkout, 'personal.txt'), 'mine')
  expect(() => ensureVendorRepo(home, vendor)).toThrow(/non-empty/u)
  expect(() => ensureVendorRepo(home, { ...vendor, cloneDir: other })).toThrow(/outside/u)
  expect(fs.readFileSync(personal, 'utf8')).toBe('mine')
  expect(git).not.toHaveBeenCalled()
})
