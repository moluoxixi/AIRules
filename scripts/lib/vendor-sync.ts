import type { StdioOptions } from 'node:child_process'
import type { Vendor } from './vendors.js'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, readdirSync } from 'node:fs'
import path from 'node:path'
import { areSamePaths } from './canonical-path.js'
import { assertProjectionDirectory } from './skill-projection.js'

const gitCommitPattern = /^[a-f0-9]{40}$/u

function runGit(args: string[], cwd: string, options: { stdio?: StdioOptions } = {}): string {
  // The invoking project must not redirect an otherwise valid vendor checkout.
  const env = { ...process.env }
  for (const name of ['GIT_DIR', 'GIT_COMMON_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_OBJECT_DIRECTORY', 'GIT_NAMESPACE'])
    delete env[name]
  const result = spawnSync('git', args, {
    cwd,
    env,
    encoding: 'utf8',
    stdio: options.stdio ?? 'pipe',
  })

  if (result.error) {
    throw result.error
  }

  if (result.status !== 0) {
    const stderr = (result.stderr as string ?? '').trim()
    throw new Error(`git ${args.join(' ')} failed with exit code ${result.status}${stderr ? `: ${stderr}` : ''}`)
  }

  return (result.stdout as string ?? '').trim()
}

function listOriginHeadBranches(cloneDir: string): string[] {
  return runGit(['-C', cloneDir, 'ls-remote', '--heads', 'origin'], process.cwd())
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(Boolean)
    .map((line) => {
      const ref = line.split('\t')[1]
      if (!ref?.startsWith('refs/heads/')) {
        throw new Error(`Unexpected origin branch format for ${cloneDir}: ${line}`)
      }

      return ref.slice('refs/heads/'.length)
    })
}

export function getRemoteDefaultBranch(cloneDir: string): string {
  let symbolicRefError: unknown
  const originHeadBranches = listOriginHeadBranches(cloneDir)

  try {
    const ref = runGit(['-C', cloneDir, 'symbolic-ref', 'refs/remotes/origin/HEAD'], process.cwd())
    const branch = ref.replace('refs/remotes/origin/', '')
    if (originHeadBranches.includes(branch)) {
      return branch
    }
  }
  catch (error) {
    symbolicRefError = error
  }

  const lines = runGit(['-C', cloneDir, 'ls-remote', '--symref', 'origin', 'HEAD'], process.cwd())
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(Boolean)

  const headLine = lines.find(line => line.startsWith('ref: ') && line.endsWith('HEAD'))
  if (headLine) {
    const prefix = 'ref: refs/heads/'
    const suffix = ' HEAD'
    if (!headLine.startsWith(prefix) || !headLine.endsWith(suffix)) {
      throw new Error(`Unexpected origin HEAD format for ${cloneDir}: ${headLine}`)
    }

    const branch = headLine.slice(prefix.length, -suffix.length)
    if (originHeadBranches.includes(branch)) {
      return branch
    }
  }

  const remoteBranches = runGit(['-C', cloneDir, 'branch', '-r', '--format=%(refname:lstrip=3)'], process.cwd())
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(line => line && line !== 'origin/HEAD')

  if (remoteBranches.length === 1) {
    return remoteBranches[0].replace(/^origin\//, '')
  }

  // Sparse file:// clones can lack local origin/* refs when remote HEAD is unset.
  if (originHeadBranches.length === 1) {
    return originHeadBranches[0]
  }

  throw new Error(`Unable to determine origin default branch for ${cloneDir}; symbolic-ref failed with: ${String(symbolicRefError)}`)
}

function getSparsePatterns(vendor: Vendor): string[] {
  if (!vendor.links?.length)
    return []
  const topDirs = new Set<string>()
  if (path.basename(vendor.cloneDir) === 'airules-common')
    topDirs.add('common')
  for (const link of vendor.links) {
    const [first, name] = link.source.split('/')
    if ((first === 'bundles' || first === 'capabilities') && /^[a-z0-9][a-z0-9_-]*$/u.test(name ?? ''))
      topDirs.add(`${first}/${name}`)
    else if (first)
      topDirs.add(first)
  }
  return [...topDirs]
}

function isLocalRepo(repoUrl: string): boolean {
  return !repoUrl.includes('://')
}

function normalizeGitRemote(value: string): string {
  return value.trim().replace(/\\/gu, '/').replace(/\/+$/u, '')
}

function verifyVendorOrigin(cloneDir: string, expectedRepo: string): void {
  const actualRepo = runGit(['-C', cloneDir, 'remote', 'get-url', 'origin'], process.cwd())
  if (normalizeGitRemote(actualRepo) !== normalizeGitRemote(expectedRepo)) {
    throw new Error(
      `Vendor checkout origin mismatch: ${cloneDir} uses ${actualRepo}, expected ${expectedRepo}`,
    )
  }
}

/** Only an ordinary, self-contained checkout may be reset or cleaned. */
export function preflightVendorRepo(homeDir: string, vendor: Vendor): string {
  const cloneDir = path.resolve(homeDir, vendor.cloneDir)
  if (path.dirname(cloneDir) !== path.resolve(homeDir, 'vendor', 'repos'))
    throw new Error(`Vendor checkout is outside the managed repository directory: ${cloneDir}`)
  const metadata = path.join(cloneDir, '.git')
  // Inspect every component, including dangling links and .git files of linked worktrees.
  assertProjectionDirectory(metadata)
  if (existsSync(metadata)) {
    if (readdirSync(metadata, { withFileTypes: true }).some(entry => entry.isSymbolicLink()))
      throw new Error(`Vendor checkout has redirected Git metadata: ${metadata}`)
    const identity = runGit(['-C', cloneDir, 'rev-parse', '--show-toplevel', '--absolute-git-dir', '--git-common-dir'], process.cwd())
      .split(/\r?\n/u)
    const [top, gitDir, common] = identity
    if (identity.length !== 3 || !top || !gitDir || !common || !areSamePaths(top, cloneDir)
      || !areSamePaths(gitDir, metadata) || !areSamePaths(path.resolve(cloneDir, common), metadata)) {
      throw new Error(`Vendor checkout worktree or Git directory mismatch: ${cloneDir}`)
    }
    verifyVendorOrigin(cloneDir, vendor.repo)
  }
  return cloneDir
}

export function ensureVendorRepo(homeDir: string, vendor: Vendor): string {
  const cloneDir = preflightVendorRepo(homeDir, vendor)
  const sparsePatterns = getSparsePatterns(vendor)

  if (!existsSync(path.join(cloneDir, '.git'))) {
    if (existsSync(cloneDir) && readdirSync(cloneDir).length)
      throw new Error(`Vendor checkout conflicts with an existing non-empty directory: ${cloneDir}`)
    mkdirSync(path.dirname(cloneDir), { recursive: true })
    if (isLocalRepo(vendor.repo)) {
      runGit(['clone', vendor.repo, cloneDir], process.cwd(), { stdio: 'inherit' })
    }
    else {
      runGit(['clone', '--depth', '1', '--filter=blob:none', '--sparse', vendor.repo, cloneDir], process.cwd(), { stdio: 'inherit' })
    }

    preflightVendorRepo(homeDir, vendor)
    if (!existsSync(path.join(cloneDir, '.git')))
      throw new Error(`Vendor checkout is missing: ${cloneDir}`)
    if (sparsePatterns.length > 0) {
      if (isLocalRepo(vendor.repo)) {
        runGit(['-C', cloneDir, 'sparse-checkout', 'init', '--cone'], process.cwd(), { stdio: 'inherit' })
      }
      runGit(['-C', cloneDir, 'sparse-checkout', 'set', ...sparsePatterns], process.cwd(), { stdio: 'inherit' })
    }
  }

  if (vendor.revision) {
    if (!gitCommitPattern.test(vendor.revision)) {
      throw new Error(`Vendor revision must be a lowercase 40-character Git commit SHA: ${vendor.revision}`)
    }
    const fetchArgs = isLocalRepo(vendor.repo)
      ? ['-C', cloneDir, 'fetch', '--prune', 'origin', vendor.revision]
      : ['-C', cloneDir, 'fetch', '--depth', '1', '--prune', 'origin', vendor.revision]
    runGit(fetchArgs, process.cwd(), { stdio: 'inherit' })
    if (sparsePatterns.length > 0) {
      runGit(['-C', cloneDir, 'sparse-checkout', 'set', ...sparsePatterns], process.cwd(), { stdio: 'inherit' })
    }
    runGit(['-C', cloneDir, 'reset', '--hard'], process.cwd(), { stdio: 'inherit' })
    runGit(['-C', cloneDir, 'clean', '-fdx'], process.cwd(), { stdio: 'inherit' })
    runGit(['-C', cloneDir, 'checkout', '--detach', vendor.revision], process.cwd(), { stdio: 'inherit' })
    runGit(['-C', cloneDir, 'reset', '--hard', vendor.revision], process.cwd(), { stdio: 'inherit' })
    runGit(['-C', cloneDir, 'clean', '-fdx'], process.cwd(), { stdio: 'inherit' })
    return cloneDir
  }

  const defaultBranch = getRemoteDefaultBranch(cloneDir)
  const remoteRef = `origin/${defaultBranch}`
  const fetchRefSpec = `+refs/heads/${defaultBranch}:refs/remotes/${remoteRef}`

  if (!isLocalRepo(vendor.repo)) {
    runGit(['-C', cloneDir, 'fetch', '--depth', '1', '--prune', 'origin', fetchRefSpec], process.cwd(), { stdio: 'inherit' })
  }
  else {
    runGit(['-C', cloneDir, 'fetch', '--prune', 'origin', fetchRefSpec], process.cwd(), { stdio: 'inherit' })
  }

  if (sparsePatterns.length > 0) {
    runGit(['-C', cloneDir, 'sparse-checkout', 'set', ...sparsePatterns], process.cwd(), { stdio: 'inherit' })
  }

  runGit(['-C', cloneDir, 'reset', '--hard'], process.cwd(), { stdio: 'inherit' })
  runGit(['-C', cloneDir, 'clean', '-fdx'], process.cwd(), { stdio: 'inherit' })
  runGit(['-C', cloneDir, 'checkout', '-B', defaultBranch, remoteRef], process.cwd(), { stdio: 'inherit' })
  runGit(['-C', cloneDir, 'reset', '--hard', remoteRef], process.cwd(), { stdio: 'inherit' })
  runGit(['-C', cloneDir, 'clean', '-fdx'], process.cwd(), { stdio: 'inherit' })
  return cloneDir
}

export function verifyVendorRepoRevision(homeDir: string, vendor: Vendor): void {
  if (vendor.revision && !gitCommitPattern.test(vendor.revision)) {
    throw new Error(`Vendor revision must be a lowercase 40-character Git commit SHA: ${vendor.revision}`)
  }
  const cloneDir = preflightVendorRepo(homeDir, vendor)
  if (!existsSync(path.join(cloneDir, '.git'))) {
    throw new Error(`Vendor checkout is missing: ${cloneDir}`)
  }

  const dirty = runGit(
    ['-C', cloneDir, 'status', '--porcelain=v1', '--untracked-files=all'],
    process.cwd(),
  )
  const ignoredUntracked = runGit(
    ['-C', cloneDir, 'ls-files', '--others', '--ignored', '--exclude-standard'],
    process.cwd(),
  )
  if (dirty || ignoredUntracked) {
    throw new Error(`Vendor checkout is dirty: ${cloneDir}; rerun without --skip-vendors to restore it`)
  }

  if (!vendor.revision) {
    if (vendor.links.some(link => link.kind === 'role-assets-dir')) {
      throw new Error(
        `Unpinned remote role assets cannot use --skip-vendors: ${cloneDir}; rerun without --skip-vendors`,
      )
    }
    return
  }
  const actual = runGit(['-C', cloneDir, 'rev-parse', 'HEAD'], process.cwd())
  if (actual !== vendor.revision) {
    throw new Error(`Pinned vendor checkout drifted: ${cloneDir} is ${actual}, expected ${vendor.revision}`)
  }
}

// A pinned upstream can supply skills to several layers in one transaction.
export function projectVendors(...layers: Record<string, Vendor>[]) {
  const vendors = new Map<string, Vendor>()
  for (const layer of layers) {
    for (const [id, vendor] of Object.entries(layer)) {
      const other = vendors.get(id)
      if (other && (other.repo !== vendor.repo || other.revision !== vendor.revision))
        throw new Error(`Conflicting Common and bundle sources: ${id}`)
      vendors.set(id, other ? { ...vendor, links: [...other.links, ...vendor.links] } : vendor)
    }
  }
  return vendors
}
