import type { LinkEntry } from './links.js'
import type { FlattenedSkillSource } from './skill-projection.js'
import type { McpProjection } from './types/hosts.js'
import type { McpServerOwner } from './types/mcp.js'
import type { ProjectionRollback } from './types/vendor-staging.js'
import type { SetupCommand, VendorManifest } from './vendors.js'
import { execFileSync } from 'node:child_process'
import {
  cpSync,
  existsSync,
  lstatSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  readlinkSync,
  realpathSync,
  symlinkSync,
  unlinkSync,
  writeFileSync,
} from 'node:fs'

import os from 'node:os'
import path from 'node:path'
import { BUNDLE_SOURCE_DIRECTORIES, bundleRootFromManifestPath } from './bundle-layout.js'
import { areSamePaths, isPathInside } from './canonical-path.js'
import { preflightCommands, projectCommandsToHost } from './command-projection.js'
import { findHostConfig, resolveGlobalAgentSkillsPath, resolveHostPaths } from './hosts.js'
import { buildLinkPlan } from './links.js'
import { loadMcpCatalog, mergeMcpServer, readMcpServerFile, setupIdentity } from './mcp-catalog.js'
import { requireRoleName } from './role-assets.js'
import { readRoleContract } from './role-contract.js'
import { DEFAULT_ROLE, resolveRoleInheritance } from './roles.js'
import { assertProjectionDirectory, collectFlattenedSkillSources, discoverSkillDirectories, flattenedSkillName, linksDirectlyTo, linksToSkillSource, makeProjectionDirectory, managedSkillLink, projectionDirectoryConflict } from './skill-projection.js'
import { loadVendorManifest, rolePackageSetupCommands } from './vendors.js'

/** 获取 vendor 技能目录的绝对路径 */
function vendorSkillsPath(homeDir: string): string {
  return path.join(homeDir, 'vendor', 'skills')
}

/** 获取全局 .agents/skills 目录的绝对路径 */
function agentsSkillsPath(userHome: string): string {
  return resolveGlobalAgentSkillsPath(userHome)
}

const windowsCommandShims = new Set(['npm', 'npx', 'pnpm', 'yarn'])

export function resolveSetupCommandExecutable(command: string, windowsCommandShim = false): string {
  if (process.platform === 'win32' && (windowsCommandShim || windowsCommandShims.has(command))) {
    return `${command}.cmd`
  }

  return command
}

export function shouldUseShellForSetupCommand(command: string, windowsCommandShim = false): boolean {
  return process.platform === 'win32' && (windowsCommandShim || windowsCommandShims.has(command))
}

function isSetupCommandAvailable(command: string): boolean {
  const lookupCommand = process.platform === 'win32' ? 'where.exe' : 'which'

  try {
    execFileSync(lookupCommand, [command], {
      stdio: 'ignore',
    })
    return true
  }
  catch {
    return false
  }
}

/**
 * 执行供应商级和 skill 级安装前置命令。
 * 任一命令失败都会抛出错误，避免安装流程伪装成功。
 * @param manifest 已解析的 VendorManifest
 */
export function runSkillSetupCommands(manifest: VendorManifest, homeDir?: string): void {
  // Build and validate the whole command plan before executing its first command.
  const groups = [{ owner: 'role packages', commands: rolePackageSetupCommands(manifest.packages) }]
  const mcpOwners = new Map<string, McpServerOwner>()

  for (const [vendorName, vendor] of Object.entries(manifest.vendors)) {
    groups.push({ owner: vendorName, commands: vendor.setup ?? [] })

    for (const link of vendor.links) {
      const owner = `${vendorName}/${link.kind === 'mcp-file' ? 'mcp' : path.basename(link.target)}`
      if (link.kind === 'mcp-file') {
        if (!homeDir) {
          throw new Error(`[setup] ${vendorName} MCP setup requires the AIRules home directory`)
        }
        const checkoutRoot = path.resolve(homeDir, vendor.cloneDir)
        const sourceFile = path.resolve(checkoutRoot, link.source)
        if (!isPathInside(checkoutRoot, sourceFile)) {
          throw new Error(`[setup] ${vendorName} MCP catalog resolves outside its checkout: ${link.source}`)
        }
        const stats = lstatSync(sourceFile, { throwIfNoEntry: false })
        if (!stats?.isFile() || stats.isSymbolicLink() || !isPathInside(checkoutRoot, realpathSync(sourceFile))) {
          throw new Error(`[setup] ${vendorName} MCP catalog must be a plain file inside its checkout: ${link.source}`)
        }
        const catalog = loadMcpCatalog(sourceFile)
        const serverGroups: typeof groups = []
        for (const [name, server] of Object.entries(catalog.servers)) {
          const setup = catalog.serverSetup[name] ?? []
          if (mergeMcpServer(mcpOwners, name, {
            server,
            setup: [...(vendor.setup ?? []), ...(link.setup ?? []), ...setup],
          }, `${vendorName} (${sourceFile})`)) {
            serverGroups.push({ owner: `${owner}:${name}`, commands: setup })
          }
        }
        if (serverGroups.length > 0) {
          groups.push({ owner, commands: link.setup ?? [] }, ...serverGroups)
        }
        continue
      }
      groups.push({ owner, commands: link.setup ?? [] })
    }
  }

  const executed = new Set<string>()
  for (const { owner, commands } of groups) {
    const identity = setupIdentity(commands)
    if (commands.length === 0 || executed.has(identity))
      continue
    executed.add(identity)
    console.log(`\n[setup] 执行 ${owner} 的安装前置命令...`)
    runSetupCommandGroup(owner, commands)
  }
}

function runSetupCommandGroup(owner: string, commands: SetupCommand[]): void {
  for (const command of commands) {
    const commandText = setupCommandText(command)
    if (command.skipIfCommandAvailable && isSetupCommandAvailable(command.skipIfCommandAvailable)) {
      console.log(`[setup] 跳过 ${commandText}，已检测到 ${command.skipIfCommandAvailable}`)
      continue
    }

    console.log(`[setup] > ${commandText}`)
    try {
      execFileSync(resolveSetupCommandExecutable(command.command, command.windowsCommandShim), command.args ?? [], {
        shell: shouldUseShellForSetupCommand(command.command, command.windowsCommandShim),
        stdio: 'inherit',
      })
    }
    catch (error) {
      throw new Error(`[setup] ${owner} 安装前置命令失败: ${commandText}\n${String(error)}`)
    }
  }
}

function setupCommandText(command: SetupCommand): string {
  return [command.command, ...(command.args ?? [])].join(' ')
}

function rememberFlattenedTarget(targets: Map<string, string>, target: string, source: string) {
  const targetKey = path.resolve(target).toLowerCase()
  const previousSource = targets.get(targetKey)
  if (previousSource && !isSamePath(previousSource, source)) {
    throw new Error(`Flattened skill target collision "${target}": ${previousSource} conflicts with ${source}`)
  }

  targets.set(targetKey, source)
}

export function isSamePath(p1: string, p2: string): boolean {
  return areSamePaths(p1, p2)
}

function linkTypeForCurrentPlatform(): 'junction' | 'dir' {
  return process.platform === 'win32' ? 'junction' : 'dir'
}

function skillConflict(target: string): never {
  throw new Error(`Skill target conflict, existing entry preserved: ${target}`)
}

function checkLinkTarget(source: string, target: string, managed?: (link: string) => boolean): boolean {
  if (path.resolve(source) === path.resolve(target) || linksDirectlyTo(target, source))
    return false
  const stats = lstatSync(target, { throwIfNoEntry: false })
  if (stats && (!stats.isSymbolicLink() || !managed?.(target)))
    skillConflict(target)
  return true
}

export function replaceWithSymlink(source: string, target: string, type: 'junction' | 'dir' | 'file') {
  writeSkillLink(source, target, type)
}

/** Record only mutations made by this installation, never a copy of a user's tree. */
function removeSkillLink(target: string, rollback?: ProjectionRollback) {
  assertProjectionDirectory(path.dirname(target))
  const source = readlinkSync(target)
  unlinkSync(target)
  rollback?.push(() => {
    assertProjectionDirectory(path.dirname(target))
    symlinkSync(source, target, linkTypeForCurrentPlatform())
  })
}

function writeSkillLink(
  source: string,
  target: string,
  type: 'junction' | 'dir' | 'file',
  managed?: (link: string) => boolean,
  rollback?: ProjectionRollback,
) {
  assertProjectionDirectory(path.dirname(target))
  if (!checkLinkTarget(source, target, managed))
    return
  makeProjectionDirectory(path.dirname(target), rollback)
  if (lstatSync(target, { throwIfNoEntry: false })) {
    if (!checkLinkTarget(source, target, managed))
      return
    removeSkillLink(target, rollback)
  }
  try {
    symlinkSync(source, target, type)
    rollback?.push(() => {
      assertProjectionDirectory(path.dirname(target))
      if (!linksDirectlyTo(target, source))
        skillConflict(target)
      unlinkSync(target)
    })
  }
  catch (error) {
    const fileSystemError = error as NodeJS.ErrnoException
    if (type === 'file' && fileSystemError.code === 'EPERM' && process.platform === 'win32') {
      cpSync(source, target, { force: false, errorOnExist: true })
      return
    }
    throw error
  }
}

export interface InstallPaths {
  userHome: string
  moluoHome: string
  repoRoot: string
  globalAgentSkillsHome: string
  [key: string]: string
}

export function getDefaultInstallPaths(userHome = os.homedir()): InstallPaths {
  const moluoHome = path.join(userHome, '.moluoxixi')
  return {
    userHome,
    moluoHome,
    repoRoot: moluoHome,
    globalAgentSkillsHome: agentsSkillsPath(userHome),
  }
}

export function ensureInstallRoot(paths: InstallPaths, rollback?: ProjectionRollback) {
  const directories = [
    paths.moluoHome,
    path.join(paths.moluoHome, 'vendor', 'repos'),
    vendorSkillsPath(paths.moluoHome),
  ]
  const root = paths.globalAgentSkillsHome
  assertProjectionDirectory(path.dirname(root))
  // A direct legacy link will be migrated after checking all targets.
  if (!linksDirectlyTo(root, vendorSkillsPath(paths.moluoHome)))
    directories.push(root)
  for (const directory of directories)
    assertProjectionDirectory(directory)
  for (const directory of directories)
    makeProjectionDirectory(directory, rollback)
}

function syncCanonicalSkills(userHome: string, moluoHome: string, hostRoot: string, rollback?: ProjectionRollback) {
  return syncFlattenedSkills(vendorSkillsPath(moluoHome), agentsSkillsPath(userHome), moluoHome, { rollback, hostRoots: [hostRoot] })
}

type ProjectionPaths = Pick<InstallPaths, 'moluoHome' | 'globalAgentSkillsHome' | 'userHome'>

// A switch can remove the old nested source before we recheck the live links.
// Scope that evidence to this installation and to the exact observed link inode.
interface LegacyLink {
  destination: string
  ino: number
  birthtimeMs: number
}
const projectionChecks = new WeakMap<ProjectionPaths, { links: Map<string, LegacyLink>, hostRoots: string[] }>()

function rememberNestedLinks(paths: ProjectionPaths, hostRoots: string[] = []) {
  const vendor = vendorSkillsPath(paths.moluoHome)
  const previous = new Map<string, LegacyLink>()
  for (const root of [paths.globalAgentSkillsHome, ...hostRoots]) {
    if (projectionDirectoryConflict(root) || !existsSync(root))
      continue
    for (const entry of readdirSync(root, { withFileTypes: true })) {
      if (!entry.isSymbolicLink())
        continue
      const target = path.join(root, entry.name)
      if (linksDirectlyTo(target, path.join(vendor, entry.name)) || !linksToSkillSource(target, [vendor]))
        continue
      const { ino, birthtimeMs } = lstatSync(target)
      previous.set(target, { destination: readlinkSync(target), ino, birthtimeMs })
    }
  }
  projectionChecks.set(paths, { links: previous, hostRoots })
}

export function ensureGlobalSkillLink(paths: InstallPaths, rollback?: ProjectionRollback) {
  const shared = paths.globalAgentSkillsHome
  const previous = projectionChecks.get(paths)
  const observed = (target: string) => {
    const old = previous?.links.get(target)
    if (!old || projectionDirectoryConflict(path.dirname(target)))
      return false
    const stats = lstatSync(target, { throwIfNoEntry: false })
    return stats?.isSymbolicLink() === true && old.ino === stats.ino && old.birthtimeMs === stats.birthtimeMs
      && readlinkSync(target) === old.destination
  }
  const retired = syncFlattenedSkills(vendorSkillsPath(paths.moluoHome), shared, paths.moluoHome, { rollback, observed, hostRoots: previous?.hostRoots })
  // Old hosts can point straight to the nested source without a canonical hop.
  for (const target of previous?.links.keys() ?? []) {
    if (path.dirname(target) !== shared && observed(target))
      removeSkillLink(target, rollback)
  }
  rememberNestedLinks(paths)
  return retired
}

interface SyncFlattenedSkillsOptions {
  rollback?: ProjectionRollback
  observed?: (target: string) => boolean
  hostRoots?: string[]
  excludedSkills?: string[]
  retired?: ReadonlySet<string>
}

// Creating the missing shared hop would make a personal link indistinguishable
// from an installed projection, even on a later retry. Stop before creating it.
function checkNewSharedLinks(sharedRoot: string, skills: FlattenedSkillSource[], hostRoots: string[]) {
  for (const root of hostRoots) {
    if (projectionDirectoryConflict(root) || !existsSync(root))
      continue
    for (const { name } of skills) {
      const target = path.join(root, name)
      const shared = path.join(sharedRoot, name)
      if (linksDirectlyTo(target, shared) && !lstatSync(shared, { throwIfNoEntry: false }))
        skillConflict(target)
    }
  }
}

/** Inspect all targets before creating the directory or cleaning even one obsolete link. */
function checkSkillTargets(
  targetDir: string,
  skills: FlattenedSkillSource[],
  managed: (target: string) => boolean,
  legacyRoot?: string,
  retiringCommands?: ReadonlySet<string>,
): void {
  assertProjectionDirectory(path.dirname(targetDir))
  const legacy = legacyRoot && linksDirectlyTo(targetDir, legacyRoot)
  if (!legacy)
    assertProjectionDirectory(targetDir)
  const existing = !legacy && existsSync(targetDir) ? readdirSync(targetDir) : []
  const names = new Map(existing.map(name => [name.toLowerCase(), name]))
  for (const { name, source } of skills) {
    if (!name || name === '.' || name === '..' || path.basename(name) !== name)
      throw new Error(`Invalid projected skill name: ${name}`)
    const alias = names.get(name.toLowerCase())
    if (alias && alias !== name)
      skillConflict(path.join(targetDir, alias))
    names.set(name.toLowerCase(), name)
    if (legacy)
      continue
    const target = path.join(targetDir, name)
    if (!retiringCommands?.has(target))
      checkLinkTarget(source, target, managed)
  }
}

function syncSkillTargets(
  targetDir: string,
  skills: FlattenedSkillSource[],
  managed: (target: string) => boolean,
  legacyRoot?: string,
  rollback?: ProjectionRollback,
  hostRoots: string[] = [],
): Set<string> {
  checkSkillTargets(targetDir, skills, managed, legacyRoot)
  checkNewSharedLinks(targetDir, skills, hostRoots)
  if (legacyRoot && linksDirectlyTo(targetDir, legacyRoot))
    removeSkillLink(targetDir, rollback)
  assertProjectionDirectory(targetDir)
  makeProjectionDirectory(targetDir, rollback)
  const wanted = new Set(skills.map(skill => skill.name))
  const retired = new Set<string>()
  for (const skill of skills)
    writeSkillLink(skill.source, path.join(targetDir, skill.name), linkTypeForCurrentPlatform(), managed, rollback)
  for (const entry of readdirSync(targetDir, { withFileTypes: true })) {
    if (!entry.isSymbolicLink() || wanted.has(entry.name))
      continue
    const target = path.join(targetDir, entry.name)
    if (managed(target)) {
      removeSkillLink(target, rollback)
      retired.add(entry.name)
    }
  }
  return retired
}

function availableSkills(directory: string): FlattenedSkillSource[] {
  assertProjectionDirectory(directory)
  if (!existsSync(directory))
    return []
  return collectFlattenedSkillSources(directory).filter(skill => existsSync(skill.source))
}

export function syncFlattenedSkills(
  sourceDir: string,
  targetDir: string,
  moluoHome: string,
  options: SyncFlattenedSkillsOptions = {},
) {
  if (!existsSync(sourceDir))
    return new Set<string>()
  const vendor = vendorSkillsPath(moluoHome)
  const shared = sourceDir === vendor ? undefined : sourceDir
  const skills = availableSkills(sourceDir).filter(skill => !options.excludedSkills?.includes(skill.name))
  const managed = (link: string) => managedSkillLink(link, vendor, shared, options.retired) || options.observed?.(link) === true
  return syncSkillTargets(targetDir, skills, managed, vendor, options.rollback, options.hostRoots)
}

/**
 * 将第一方 skills 源目录投影到 vendor/skills；v2 仅投影所选角色并拒绝共享目标冲突。
 * 该函数只清理曾经指向同一 source skills 根目录的过时链接，不会删除第三方 vendor 技能。
 */
export async function syncFirstPartySkillsToVendor(sourceRoot: string, moluoHome: string, role = DEFAULT_ROLE) {
  const legacySkillsDir = path.join(sourceRoot, 'skills')
  const sourceBundleRoots = BUNDLE_SOURCE_DIRECTORIES.map(directory => path.join(sourceRoot, directory)).filter(existsSync)
  const lineage = sourceBundleRoots.length > 0 ? await resolveRoleInheritance(sourceRoot, role) : []
  const isV2 = lineage.at(-1)?.contract?.schemaVersion === 2
  const selectedRoles = isV2 ? lineage.slice(-1) : lineage
  const sourceSkillRoots = selectedRoles
    .map(entry => path.join(bundleRootFromManifestPath(entry.manifestPath), (entry.contract?.assets as { skills?: string } | undefined)?.skills ?? 'skills'))
    .filter(existsSync)

  if (!isV2 && sourceSkillRoots.length === 0 && existsSync(legacySkillsDir)) {
    sourceSkillRoots.push(legacySkillsDir)
  }

  if (sourceSkillRoots.length === 0) {
    return
  }

  const vendorSkillsDir = vendorSkillsPath(moluoHome)
  assertProjectionDirectory(vendorSkillsDir)

  const seenSkillNames = new Map<string, { name: string, source: string, root: string }>()

  for (const sourceSkillsDir of sourceSkillRoots) {
    for (const source of discoverSkillDirectories(sourceSkillsDir, { followSymlinks: false })) {
      const name = flattenedSkillName(path.basename(source))
      const nameKey = name.toLowerCase()
      const previousSource = seenSkillNames.get(nameKey)
      if (
        previousSource
        && !isSamePath(previousSource.source, source)
        && isSamePath(previousSource.root, sourceSkillsDir)
      ) {
        throw new Error(`First-party skill name collision "${name}": ${previousSource.source} conflicts with ${source}`)
      }

      seenSkillNames.set(nameKey, { name, source, root: sourceSkillsDir })
    }
  }

  const skillSources = [...seenSkillNames.values()].map(({ name, source }) => ({ name, source }))
  if (isV2) {
    for (const skill of skillSources) {
      const target = path.join(vendorSkillsDir, skill.name)
      if (existsSync(target) && !isSamePath(realpathSync(target), skill.source))
        throw new Error(`Role/shared skill target conflict "${skill.name}": ${target} conflicts with ${skill.source}`)
    }
  }
  const roots = [...sourceSkillRoots, ...sourceBundleRoots.flatMap(directory => readdirSync(directory, { withFileTypes: true })
    .filter(entry => entry.isDirectory())
    .map(entry => path.join(directory, entry.name, 'skills')))]
  syncSkillTargets(vendorSkillsDir, skillSources, link => linksToSkillSource(link, roots))
}

export async function rebuildVendorSkillLinks({ homeDir, manifestPath }: { homeDir: string, manifestPath: string }): Promise<LinkEntry[]> {
  const manifest = await loadVendorManifest(manifestPath)
  // Command sources belong to the staging/projection pipeline, never vendor/skills.
  const plan = buildLinkPlan(manifest, homeDir).filter(entry => entry.kind !== 'commands-dir')
  const vendorSkillsDir = vendorSkillsPath(homeDir)
  const targetSources = new Map<string, string>()

  assertProjectionDirectory(vendorSkillsDir)
  const skills: FlattenedSkillSource[] = []

  for (const entry of plan) {
    if (!existsSync(entry.source)) {
      throw new Error(`Vendor "${entry.vendorId}" missing configured source directory: ${entry.source} -> ${entry.target}`)
    }

    const linkSources = entry.kind === 'namespace-dir'
      ? collectFlattenedSkillSources(entry.source).map(skill => ({
          source: skill.source,
          target: path.join(vendorSkillsDir, skill.name),
        }))
      : [{
          source: entry.source,
          target: path.join(vendorSkillsDir, flattenedSkillName(path.basename(entry.target))),
        }]

    for (const linkSource of linkSources) {
      rememberFlattenedTarget(targetSources, linkSource.target, linkSource.source)
      skills.push({ name: path.basename(linkSource.target), source: linkSource.source })
    }
  }

  const ignoreFile = path.join(vendorSkillsDir, '.gitignore')
  const repos = path.join(homeDir, 'vendor', 'repos')
  const managed = (link: string) => linksToSkillSource(link, [repos])
  const generated = (names: string[]) => [
    '# 由 rebuildVendorSkillLinks 自动生成，请勿手动编辑',
    '# 这些 vendor skill 软链接应被 git 忽略',
    ...names.filter(name => !name.startsWith('.')).sort(),
    '',
  ].join('\n')
  const previous = lstatSync(ignoreFile, { throwIfNoEntry: false })
  if (previous) {
    const owned = readdirSync(vendorSkillsDir).filter(name => managed(path.join(vendorSkillsDir, name)))
    if (!previous.isFile() || readFileSync(ignoreFile, 'utf8') !== generated(owned))
      skillConflict(ignoreFile)
  }
  syncSkillTargets(vendorSkillsDir, skills, managed)
  if (previous)
    unlinkSync(ignoreFile)
  writeFileSync(ignoreFile, generated([...new Set(skills.map(skill => skill.name))]), { flag: 'wx' })

  return plan
}

function checkSharedSkills(moluoHome: string, sharedRoot: string, skills: FlattenedSkillSource[]) {
  const vendor = vendorSkillsPath(moluoHome)
  checkSkillTargets(sharedRoot, skills, link => managedSkillLink(link, vendor), vendor)
}

function checkPrivateSkills(
  moluoHome: string,
  sharedRoot: string,
  hostRoot: string,
  skills: FlattenedSkillSource[],
  options: SyncFlattenedSkillsOptions,
  retiringCommands?: ReadonlySet<string>,
) {
  const vendor = vendorSkillsPath(moluoHome)
  const planned = new Map(skills.map(({ name }) => [name, path.join(sharedRoot, name)]))
  // The host also inherits personal canonical skills. Ignore only known obsolete projections.
  if (!linksDirectlyTo(sharedRoot, vendor)) {
    for (const { name, source } of availableSkills(sharedRoot)) {
      if (!managedSkillLink(source, vendor) && !planned.has(name))
        planned.set(name, source)
    }
  }
  const targets = [...planned]
    .filter(([name]) => !options.excludedSkills?.includes(name))
    .map(([name, source]) => ({ name, source }))
  checkSkillTargets(hostRoot, targets, link => managedSkillLink(link, vendor, sharedRoot, options.retired), vendor, retiringCommands)
}

/** Run against staged names before setup or a version switch. Actual writes check the live paths again. */
export function preflightInstallProjections(
  paths: ProjectionPaths,
  hosts: string[],
  stagedVendorRoot: string,
  skills: FlattenedSkillSource[],
  retired?: ReadonlySet<string>,
) {
  const { moluoHome, globalAgentSkillsHome, userHome } = paths
  const hostRoots: string[] = []
  checkSharedSkills(moluoHome, globalAgentSkillsHome, skills)
  for (const host of hosts) {
    const config = findHostConfig(host)!
    const { hostHome, projectSkills, skillsDirName, excludedSkills } = resolveHostPaths(config, userHome)
    const hostRoot = path.join(hostHome, skillsDirName)
    hostRoots.push(hostRoot)
    if (!existsSync(hostHome))
      continue
    const retiring = preflightCommands(config, moluoHome, userHome, stagedVendorRoot, retired)
    if (projectSkills)
      checkPrivateSkills(moluoHome, globalAgentSkillsHome, hostRoot, skills, { excludedSkills, retired }, retiring)
  }
  checkNewSharedLinks(globalAgentSkillsHome, skills, hostRoots)
  if (retired === undefined)
    rememberNestedLinks(paths, hostRoots)
}

/**
 * 将所有技能投影到宿主软件目录（如 .claude 或 .cursor）。
 * 链路：vendor/skills → ~/.agents/skills → 宿主/skills
 * ~/.agents 是行业标准共享层，始终存在（不存在则创建）。
 */
export function projectSkillsToHost(
  userHome: string,
  moluoHome: string,
  hostSkillsHome: string,
  options: SyncFlattenedSkillsOptions = {},
) {
  const agentsSkillsDir = agentsSkillsPath(userHome)

  const skills = availableSkills(vendorSkillsPath(moluoHome))
  checkSharedSkills(moluoHome, agentsSkillsDir, skills)
  checkPrivateSkills(moluoHome, agentsSkillsDir, hostSkillsHome, skills, options)
  const retired = syncCanonicalSkills(userHome, moluoHome, hostSkillsHome, options.rollback)
  syncFlattenedSkills(agentsSkillsDir, hostSkillsHome, moluoHome, {
    ...options,
    retired: new Set([...options.retired ?? [], ...retired]),
  })
}

/**
 * Remove only legacy AIRules skill links from a host that now reads the
 * canonical ~/.agents/skills layer itself. User files, real directories, and
 * links to unrelated locations remain untouched.
 */
export function cleanupLegacyHostSkillLinks(
  hostSkillsHome: string,
  userHome: string,
  moluoHome: string,
  retired?: ReadonlySet<string>,
  rollback?: ProjectionRollback,
) {
  if (projectionDirectoryConflict(hostSkillsHome))
    return
  const hostSkillsStats = lstatSync(hostSkillsHome, { throwIfNoEntry: false })
  // Never traverse a user-managed skills-directory symlink (or a non-directory
  // placeholder). The cleanup is limited to entries inside a real host skills
  // directory; replacing/removing the directory itself is outside its scope.
  if (!hostSkillsStats?.isDirectory() || hostSkillsStats.isSymbolicLink())
    return

  const canonicalSkillsHome = agentsSkillsPath(userHome)
  if (isSamePath(canonicalSkillsHome, hostSkillsHome))
    return
  for (const entry of readdirSync(hostSkillsHome, { withFileTypes: true })) {
    if (!entry.isSymbolicLink())
      continue

    const linkPath = path.join(hostSkillsHome, entry.name)
    if (managedSkillLink(linkPath, vendorSkillsPath(moluoHome), canonicalSkillsHome, retired))
      removeSkillLink(linkPath, rollback)
  }
}

function escapeTomlString(value: string): string {
  return value
    .replace(/\\/gu, '\\\\')
    .replace(/"/gu, '\\"')
    .replace(/\n/gu, '\\n')
    .replace(/\r/gu, '\\r')
    .replace(/\t/gu, '\\t')
    // eslint-disable-next-line no-control-regex -- TOML basic strings cannot contain raw C0 controls.
    .replace(/[\u0000-\u0008\v\f\u000E-\u001F]/gu, character => `\\u${character.charCodeAt(0).toString(16).padStart(4, '0')}`)
}

function tomlKey(key: string): string {
  return /^[\w-]+$/u.test(key) ? key : `"${escapeTomlString(key)}"`
}

function readVendorMcpServers(moluoHome: string): Record<string, unknown> {
  const root = path.join(moluoHome, 'vendor', 'mcps')
  if (!existsSync(root))
    return {}
  const servers = Object.create(null) as Record<string, unknown>
  const owners = new Map<string, McpServerOwner>()

  function visit(directory: string): void {
    const stats = lstatSync(directory)
    if (!stats.isDirectory() || stats.isSymbolicLink())
      throw new Error(`Managed MCP path must be a plain directory: ${directory}`)
    for (const entry of readdirSync(directory, { withFileTypes: true }).sort((left, right) => left.name.localeCompare(right.name))) {
      const entryPath = path.join(directory, entry.name)
      if (entry.isSymbolicLink())
        throw new Error(`Managed MCP path must not be a symbolic link: ${entryPath}`)
      if (entry.isDirectory()) {
        visit(entryPath)
      }
      else if (entry.isFile() && entry.name === 'mcp.json') {
        const fileServers = readMcpServerFile(entryPath)
        for (const [name, server] of Object.entries(fileServers)) {
          if (mergeMcpServer(owners, name, { server, setup: [] }, entryPath))
            servers[name] = server
        }
      }
    }
  }

  visit(root)
  return servers
}

export function readInstalledMcpServers(moluoHome: string, role: string): Record<string, unknown> | undefined {
  const servers = readVendorMcpServers(moluoHome)
  if (role) {
    const roleRoot = path.join(moluoHome, 'roles', requireRoleName(role))
    const contractPath = path.join(roleRoot, 'role.yaml')
    const assets = existsSync(contractPath) ? readRoleContract(contractPath).assets as { mcp?: string } | undefined : undefined
    const roleSource = path.resolve(roleRoot, assets?.mcp ?? 'mcp', 'mcp.json')
    if (!isPathInside(roleRoot, roleSource))
      throw new Error(`Role MCP source must stay inside the selected role: ${roleSource}`)
    if (existsSync(roleSource)) {
      const owners = new Map<string, McpServerOwner>(Object.entries(servers).map(([name, server]) => [name, { server, setup: [], owner: 'shared capabilities' }]))
      for (const [name, server] of Object.entries(readMcpServerFile(roleSource))) {
        if (mergeMcpServer(owners, name, { server, setup: [] }, `${role} (${roleSource})`))
          servers[name] = server
      }
    }
  }
  return Object.keys(servers).length > 0 ? servers : undefined
}

function readHostConfigForMerge(targetFile: string): string {
  if (existsSync(targetFile) && lstatSync(targetFile).isSymbolicLink()) {
    unlinkSync(targetFile)
    return ''
  }
  return existsSync(targetFile) ? readFileSync(targetFile, 'utf8').replace(/^\uFEFF/u, '') : ''
}

export function applyMcpServerProjection(
  servers: Record<string, unknown>,
  mcp: Pick<McpProjection, 'serverCommandFormat' | 'serverDefaults' | 'serverOverrides'>,
): Record<string, unknown> {
  const { serverCommandFormat, serverDefaults, serverOverrides } = mcp
  if (!serverDefaults && !serverOverrides && serverCommandFormat !== 'command-array')
    return servers
  return Object.fromEntries(Object.entries(servers).map(([name, value]) => {
    const base = typeof value === 'object' && value !== null && !Array.isArray(value) ? value as Record<string, unknown> : {}
    const projected = { ...serverDefaults, ...base, ...serverOverrides?.[name] }
    if (serverCommandFormat !== 'command-array')
      return [name, projected]
    if (typeof projected.url === 'string')
      return [name, { ...projected, type: 'remote' }]
    if (typeof projected.command !== 'string')
      return [name, projected]

    const { args, command, env, ...rest } = projected
    const commandArguments = Array.isArray(args) ? args.map(argument => String(argument)) : []
    const environment = typeof env === 'object' && env !== null && !Array.isArray(env)
      ? { environment: env }
      : {}
    return [name, { ...rest, command: [command, ...commandArguments], ...environment }]
  }))
}

function projectMcpToHost(moluoHome: string, role: string, mcpHome: string, mcp: McpProjection): void {
  const servers = readInstalledMcpServers(moluoHome, role)
  if (!servers)
    return
  const projectedServers = applyMcpServerProjection(servers, mcp)
  const targetDir = mcp.relDir === '.' ? mcpHome : path.join(mcpHome, mcp.relDir)
  const targetFile = path.join(targetDir, mcp.fileName)
  mkdirSync(targetDir, { recursive: true })

  if (mcp.format === 'json') {
    const previous = readHostConfigForMerge(targetFile)
    let existing: Record<string, unknown> = {}
    if (previous.trim()) {
      try {
        existing = JSON.parse(previous) as Record<string, unknown>
      }
      catch (error) {
        throw new Error(`Host MCP configuration is invalid JSON: ${targetFile}`, { cause: error })
      }
    }
    existing = { ...(mcp.defaultTopLevel ?? {}), ...existing }
    const existingServers = typeof existing[mcp.serversKey] === 'object' && existing[mcp.serversKey] !== null && !Array.isArray(existing[mcp.serversKey])
      ? existing[mcp.serversKey] as Record<string, unknown>
      : {}
    existing[mcp.serversKey] = { ...projectedServers, ...existingServers }
    writeFileSync(targetFile, `${JSON.stringify(existing, null, 2)}\n`, 'utf8')
    return
  }

  const previous = readHostConfigForMerge(targetFile)
  const cleaned = previous.replace(/\n*# >>> AIRULES MCP >>>[\s\S]*?(?:# <<< AIRULES MCP <<<|$)\n*/gu, '\n').trimEnd()
  const userDeclared = readTomlMcpServerNames(cleaned, mcp.serversKey)

  const lines: string[] = []
  for (const [name, value] of Object.entries(projectedServers)) {
    if (userDeclared.has(name))
      continue
    const server = value as {
      command?: string
      args?: string[]
      env?: Record<string, string>
      url?: string
      headers?: Record<string, string>
    }
    lines.push(`[${mcp.serversKey}.${tomlKey(name)}]`)
    if (server.url)
      lines.push(`url = "${escapeTomlString(server.url)}"`)
    if (server.command)
      lines.push(`command = "${escapeTomlString(server.command)}"`)
    if (Array.isArray(server.args))
      lines.push(`args = [${server.args.map(argument => `"${escapeTomlString(String(argument))}"`).join(', ')}]`)
    if (server.env && Object.keys(server.env).length > 0) {
      const environment = Object.entries(server.env)
        .map(([key, value]) => `${tomlKey(key)} = "${escapeTomlString(String(value))}"`)
        .join(', ')
      lines.push(`env = { ${environment} }`)
    }
    if (server.headers && Object.keys(server.headers).length > 0) {
      const headers = Object.entries(server.headers)
        .map(([key, value]) => `${tomlKey(key)} = "${escapeTomlString(String(value))}"`)
        .join(', ')
      lines.push(`http_headers = { ${headers} }`)
    }
    lines.push('')
  }
  if (lines.length === 0) {
    if (cleaned !== previous.trimEnd())
      writeFileSync(targetFile, cleaned ? `${cleaned}\n` : '', 'utf8')
    return
  }
  const block = `# >>> AIRULES MCP >>>\n${lines.join('\n')}# <<< AIRULES MCP <<<\n`
  writeFileSync(targetFile, cleaned ? `${cleaned}\n\n${block}` : block, 'utf8')
}

function decodeTomlBasicKey(value: string): string | undefined {
  const escapePattern = /\\(?:([btnfr"\\])|u([\dA-Fa-f]{4})|U([\dA-Fa-f]{8}))/gu
  let valid = true
  const decoded = value.replace(escapePattern, (_match, simple: string | undefined, shortHex: string | undefined, longHex: string | undefined) => {
    if (simple) {
      return {
        'b': '\b',
        't': '\t',
        'n': '\n',
        'f': '\f',
        'r': '\r',
        '"': '"',
        '\\': '\\',
      }[simple] ?? simple
    }
    const codePoint = Number.parseInt(shortHex ?? longHex ?? '', 16)
    if (codePoint > 0x10FFFF || (codePoint >= 0xD800 && codePoint <= 0xDFFF)) {
      valid = false
      return ''
    }
    return String.fromCodePoint(codePoint)
  })
  return valid ? decoded : undefined
}

export function readTomlMcpServerNames(content: string, serversKey: string): Set<string> {
  const names = new Set<string>()
  const escapedServersKey = serversKey.replace(/[.*+?^${}()|[\]\\]/gu, '\\$&')
  const basicKey = '"((?:[^"\\\\\\r\\n]|\\\\(?:[btnfr"\\\\]|u[\\dA-Fa-f]{4}|U[\\dA-Fa-f]{8}))*)"'
  const literalKey = `'([^'\\r\\n]*)'`
  const tablePattern = new RegExp(`^\\s*\\[${escapedServersKey}\\.(?:${basicKey}|${literalKey}|([\\w-]+))\\]\\s*(?:#.*)?$`, 'gmu')
  for (const match of content.matchAll(tablePattern)) {
    const name = match[1] === undefined ? (match[2] ?? match[3]) : decodeTomlBasicKey(match[1])
    if (name !== undefined)
      names.add(name)
  }
  return names
}

export function projectToHost({
  userHome,
  moluoHome,
  hostHome,
  customSkillsDirName = 'skills',
  excludedSkills = [],
  projectSkills = true,
  retired,
  rollback,
  role = DEFAULT_ROLE,
  mcpHome = hostHome,
  mcp,
}: {
  userHome: string
  moluoHome: string
  hostHome: string
  customSkillsDirName?: string
  excludedSkills?: string[]
  projectSkills?: boolean
  retired?: ReadonlySet<string>
  rollback?: ProjectionRollback
  role?: string
  mcpHome?: string
  mcp?: McpProjection
}) {
  if (projectSkills) {
    projectSkillsToHost(
      userHome,
      moluoHome,
      path.join(hostHome, customSkillsDirName),
      { excludedSkills, retired, rollback },
    )
  }
  else {
    const hostRoot = path.join(hostHome, customSkillsDirName)
    const removed = syncCanonicalSkills(userHome, moluoHome, hostRoot, rollback)
    cleanupLegacyHostSkillLinks(hostRoot, userHome, moluoHome, new Set([...retired ?? [], ...removed]), rollback)
  }
  if (mcp)
    projectMcpToHost(moluoHome, role, mcpHome, mcp)
}

/**
 * 将受管资产投影到指定宿主，并返回是否成功（宿主目录不存在则跳过）。
 */
export function projectHostById(
  host: string,
  userHome: string,
  moluoHome: string,
  role = DEFAULT_ROLE,
  retired?: ReadonlySet<string>,
  rollback?: ProjectionRollback,
): { success: boolean } {
  const config = findHostConfig(host)
  if (!config) {
    throw new Error(`Unknown host: ${host}`)
  }

  const { hostHome, projectSkills, skillsDirName, excludedSkills, mcpHome, mcp } = resolveHostPaths(config, userHome)
  const hostHomePath = path.resolve(hostHome)
  const hasHostHome = existsSync(hostHomePath)
  const hasMcpHome = Boolean(
    mcp
    && existsSync(path.resolve(mcpHome))
    && (mcp.requireHostHome !== true || hasHostHome),
  )

  if (!hasHostHome && !hasMcpHome) {
    console.warn(`[skip] 宿主目录不存在，跳过投影: ${host} (${hostHomePath})`)
    return { success: false }
  }

  // Clear obsolete command files before normal skills can take over the same name.
  // Preflight also preserves modified command files instead of overwriting them with a skill link.
  if (hasHostHome) {
    preflightInstallProjections(
      { userHome, moluoHome, globalAgentSkillsHome: agentsSkillsPath(userHome) },
      [host],
      path.join(moluoHome, 'vendor'),
      availableSkills(vendorSkillsPath(moluoHome)),
      retired,
    )
    projectCommandsToHost(config, moluoHome, userHome, retired, rollback)
  }

  projectToHost({
    userHome,
    moluoHome,
    hostHome,
    customSkillsDirName: skillsDirName,
    excludedSkills,
    projectSkills,
    retired,
    rollback,
    role,
    mcpHome,
    mcp: hasMcpHome ? mcp : undefined,
  })

  return { success: true }
}
