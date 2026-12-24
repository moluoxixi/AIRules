import type { Memory, VendorManifest } from './types/manifest.js'
import { execFileSync } from 'node:child_process'
import { lstatSync, readFileSync, realpathSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { findHostConfig, HOST_IDS, isCurrentUserHome, resolveHostId, resolveHostPaths } from './hosts.js'
import {
  ensureGlobalSkillLink,
  ensureInstallRoot,
  getDefaultInstallPaths,
  preflightInstallProjections,
  projectHostById,
  runSkillSetupCommands,
} from './install.js'
import { runProject } from './project-install.js'
import { resolveRoleManifestPath } from './roles.js'
import { assertProjectionDirectory } from './skill-projection.js'
import { cleanupEmptyVendorSkillDirectories, rebuildVendorAssets } from './vendor-staging.js'
import { ensureVendorRepo, preflightVendorRepo, verifyVendorRepoRevision } from './vendor-sync.js'
import { commonSources, loadVendorManifest } from './vendors.js'
import { verifyGlobalAgentSkills, verifyHostStatus, verifyInstalledRole } from './verify.js'

export interface ToolPaths {
  repoRoot: string
  moluoHome: string
  userHome: string
  role: string
  manifestPath: string
}

export interface SyncOptions {
  repoRoot: string
  home: string
  userHome?: string
  project?: string
  host: string
  role: string
  skipVendors: boolean
  verify: boolean
  memory?: Memory
  update?: boolean
  extensions?: boolean
  defaultHost?: boolean
}

export interface SyncResult {
  project?: string
  moluoHome: string
  projectedHosts: string[]
  skippedHosts: string[]
}

export interface VerifyOptions {
  defaultHost?: boolean
  extensions?: boolean
  home: string
  userHome?: string
  project?: string
  host: string
  repoRoot: string
  role: string
}

export function getDefaultMoluoHome(): string {
  return path.join(os.homedir(), '.moluoxixi')
}

function isRunningFromDist(): boolean {
  const currentFile = fileURLToPath(import.meta.url)
  return currentFile.split(path.sep).includes('dist')
}

function resolveManifestPath(repoRoot: string, role: string): string {
  return resolveRoleManifestPath(repoRoot, role, { preferDist: isRunningFromDist() })
}

export function resolveToolPaths(repoRoot: string, home: string, userHome: string | undefined, role: string): ToolPaths {
  const moluoHome = path.resolve(home)
  const resolvedRepoRoot = path.resolve(repoRoot)

  return {
    repoRoot: resolvedRepoRoot,
    moluoHome,
    userHome: path.resolve(userHome ?? os.homedir()),
    role,
    manifestPath: role === 'common' ? path.join(resolvedRepoRoot, 'common/manifest.yaml') : resolveManifestPath(resolvedRepoRoot, role),
  }
}

async function toolManifest(paths: ToolPaths): Promise<VendorManifest> {
  if (paths.role !== 'common')
    return loadVendorManifest(paths.manifestPath)
  const common = commonSources()
  const version = common.hindsight.spec.version
  return { version: 1, hosts: HOST_IDS, project: { version, common: version, agents: [], commands: [] }, vendors: {}, common }
}

export function resolveHostTargets(host: string, supportedHosts?: string[]): string[] {
  if (host === 'all') {
    if (supportedHosts === undefined)
      return HOST_IDS
    const supported = new Set(supportedHosts)
    return HOST_IDS.filter(hostId => supported.has(hostId))
  }
  const canonicalHost = resolveHostId(host)
  if (!canonicalHost)
    throw new Error(`Unknown AIRules host "${host}"`)
  if (supportedHosts !== undefined && !supportedHosts.includes(canonicalHost))
    throw new Error(`AIRules role does not support host "${host}"`)
  return [canonicalHost]
}

function roleSupportedHosts(paths: ToolPaths, manifest: Awaited<ReturnType<typeof loadVendorManifest>>): string[] {
  if (manifest.hosts === undefined)
    throw new Error(`AIRules role "${paths.role}" must export a "hosts" allowlist`)
  return manifest.hosts
}

function syncVendorsIfNeeded(paths: ToolPaths, skipVendors: boolean, manifest: Awaited<ReturnType<typeof loadVendorManifest>>) {
  // Check all destinations before synchronizing even the first vendor.
  const vendors = Object.values(manifest.vendors)
  for (const vendor of vendors)
    preflightVendorRepo(paths.moluoHome, vendor)
  const sync = skipVendors ? verifyVendorRepoRevision : ensureVendorRepo
  for (const vendor of vendors)
    sync(paths.moluoHome, vendor)
}

export async function syncToHosts(options: SyncOptions): Promise<SyncResult> {
  const invocationDir = process.cwd()
  const paths = resolveToolPaths(options.repoRoot, options.home, options.userHome, options.role)
  const manifest = await toolManifest(paths)
  const targets = resolveHostTargets(options.host, roleSupportedHosts(paths, manifest))
  if (!manifest.project?.common && (options.memory || options.update || options.extensions))
    throw new Error('These options require a Common project')
  if (manifest.project || options.project !== undefined) {
    const directory = options.project ?? (manifest.project?.common ? process.cwd() : undefined)
    const selected = options.defaultHost && manifest.project?.common ? [] : targets
    const project = runProject('install', manifest, paths, selected, directory, options.skipVendors, false, {
      memory: options.memory,
      update: options.update,
      extensions: options.extensions,
    })
    const receipt = JSON.parse(readFileSync(path.join(project, '.airules', `${paths.role}.json`), 'utf8'))
    return { project, moluoHome: paths.moluoHome, projectedHosts: receipt.hosts, skippedHosts: [] }
  }
  const projectedHosts: string[] = []
  const skippedHosts: string[] = []
  const installPaths = {
    ...getDefaultInstallPaths(paths.userHome),
    moluoHome: paths.moluoHome,
    repoRoot: paths.repoRoot,
  }
  assertProjectionDirectory(path.join(paths.moluoHome, 'vendor', 'repos'))
  syncVendorsIfNeeded(paths, options.skipVendors, manifest)
  await rebuildVendorAssets({
    homeDir: paths.moluoHome,
    role: paths.role,
    manifestPath: paths.manifestPath,
    manifest,
    beforeCommit: (inventory, stagingRoot) => {
      const skills = inventory.skills.map(name => ({ name, source: path.join(paths.moluoHome, 'vendor', 'skills', name) }))
      preflightInstallProjections(installPaths, targets, stagingRoot, skills)
      if (!options.skipVendors)
        runSkillSetupCommands(manifest, paths.moluoHome)
      assertProjectionDirectory(path.join(paths.moluoHome, 'vendor', 'repos'))
    },
    projectAndVerify: async (rollback) => {
      ensureInstallRoot(installPaths, rollback)
      const retired = ensureGlobalSkillLink(installPaths, rollback)
      if (options.verify && !await verifyGlobalAgentSkills(paths.moluoHome, paths.userHome))
        throw new Error('Mandatory global Agent skills verification failed')

      const failedHosts: string[] = []
      for (const host of targets) {
        const { success } = projectHostById(host, paths.userHome, paths.moluoHome, paths.role, retired, rollback)
        if (!success) {
          skippedHosts.push(host)
          continue
        }
        projectedHosts.push(host)
        if (options.verify && verifyHostStatus(host, paths.moluoHome, paths.userHome, paths.role) !== 'passed')
          failedHosts.push(host)
      }
      if (failedHosts.length > 0)
        throw new Error(`Host verification failed: ${failedHosts.join(', ')}`)
      cleanupEmptyVendorSkillDirectories(paths.moluoHome, rollback)
    },
  })

  // Keep optional work outside staging and mandatory verification, including on multi-host installs.
  if (!options.skipVendors) {
    for (const host of projectedHosts) {
      const script = manifest.optionalSetup?.[host]
      if (script)
        runOptionalSetup(paths, host, script, invocationDir)
    }
  }

  return {
    moluoHome: paths.moluoHome,
    projectedHosts,
    skippedHosts,
  }
}

function runOptionalSetup(paths: ToolPaths, host: string, script: string, invocationDir: string): void {
  const { userHome, moluoHome, role } = paths
  try {
    const root = realpathSync(path.join(moluoHome, 'vendor', 'skills'))
    const entry = path.join(root, script)
    if (realpathSync(entry) !== entry || !lstatSync(entry).isFile())
      throw new Error('Expected a plain projected script')
    const { hostHome } = resolveHostPaths(findHostConfig(host)!, userHome)
    if (!lstatSync(hostHome).isDirectory())
      throw new Error('Expected a plain host directory for optional setup')
    const env = { ...process.env }
    delete env.AIRULES_HOST_HOME
    // Relative host and config paths belong to the caller unless targeting a separate user home.
    const isolated = !isCurrentUserHome(userHome)
    const cwd = isolated ? userHome : invocationDir
    if (isolated) {
      Object.assign(env, {
        HOME: userHome,
        USERPROFILE: userHome,
        XDG_CONFIG_HOME: path.join(userHome, '.config'),
        APPDATA: path.join(userHome, 'AppData', 'Roaming'),
        AIRULES_HOST_HOME: hostHome,
      })
    }
    if (host === 'codex')
      env.CODEX_HOME = hostHome
    const launchers = process.platform === 'win32' ? [['py', '-3'], ['python'], ['python3']] : [['python3'], ['python']]
    for (const [command, ...args] of launchers) {
      try {
        execFileSync(command, [...args, '-I', '-B', entry, 'auto'], { cwd, env, stdio: 'inherit', timeout: 120000 })
        return
      }
      catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'ENOENT')
          throw error
      }
    }
    throw new Error('Python 3 is required for optional setup')
  }
  catch (error) {
    console.warn(`[WARNING] ${role} 核心已安装，可选增强未就绪 (${script})。排除故障后重试 airules install ${role} --host ${host}。\n${String(error)}`)
  }
}

export async function verifyHosts(options: VerifyOptions): Promise<string[]> {
  const paths = resolveToolPaths(options.repoRoot, options.home, options.userHome, options.role)
  const manifest = await toolManifest(paths)
  const targets = resolveHostTargets(options.host, roleSupportedHosts(paths, manifest))
  if (manifest.project || options.project !== undefined) {
    const directory = options.project ?? (manifest.project?.common ? process.cwd() : undefined)
    const project = runProject('verify', manifest, paths, targets, directory, false, !!options.defaultHost, { extensions: options.extensions })
    return options.defaultHost ? JSON.parse(readFileSync(path.join(project, '.airules', `${paths.role}.json`), 'utf8')).hosts : targets
  }
  const verifiedHosts: string[] = []
  const failedHosts: string[] = []

  verifyInstalledRole(manifest, paths.moluoHome, paths.userHome, paths.role)
  if (!await verifyGlobalAgentSkills(paths.moluoHome, paths.userHome))
    throw new Error('Mandatory global Agent skills verification failed')

  for (const host of targets) {
    const status = verifyHostStatus(
      host,
      paths.moluoHome,
      paths.userHome,
      paths.role,
    )
    if (status === 'passed')
      verifiedHosts.push(host)
    else if (status === 'failed')
      failedHosts.push(host)
  }

  if (failedHosts.length > 0) {
    throw new Error(`Host verification failed: ${failedHosts.join(', ')}`)
  }

  return verifiedHosts
}

export async function uninstallProject(options: VerifyOptions): Promise<string> {
  const paths = resolveToolPaths(options.repoRoot, options.home, options.userHome, options.role)
  const manifest = await toolManifest(paths)
  const targets = resolveHostTargets(options.host, roleSupportedHosts(paths, manifest))
  const directory = options.project ?? (manifest.project?.common ? process.cwd() : undefined)
  return runProject('uninstall', manifest, paths, targets, directory, false, options.host === 'all')
}
