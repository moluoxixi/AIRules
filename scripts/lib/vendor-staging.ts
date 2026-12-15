import type { VendorLink, VendorManifest } from './types/manifest.js'
import type { McpServerOwner } from './types/mcp.js'
import type {
  CanonicalRoleAssetRoots,
  ManagedEntryCommit,
  ManagedEntrySpec,
  MaterializedPlan,
  PlannedAsset,
  ProjectionRollback,
  RebuildVendorAssetsOptions,
  SourceKind,
  VendorAssetInventory,
  VendorStagingPlan,
} from './types/vendor-staging.js'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { parse, stringify } from 'yaml'
import { BUNDLE_SOURCE_DIRECTORIES } from './bundle-layout.js'
import { isPathInside } from './canonical-path.js'
import { discoverCommandSources } from './command-source.js'
import { loadMcpCatalog, mergeMcpServer, readMcpServerFile, setupIdentity } from './mcp-catalog.js'
import { requireRoleName } from './role-assets.js'
import { readRoleContract, requiredSkillFiles } from './role-contract.js'
import { collectFlattenedSkillSources } from './skill-projection.js'

export type { RebuildVendorAssetsOptions, VendorAssetInventory } from './types/vendor-staging.js'

const defaultCanonicalRoleAssetRoots: CanonicalRoleAssetRoots = {
  skills: 'skills',
  commands: 'commands',
  mcp: 'mcp',
}

function portablePath(value: string): string {
  return value.replace(/[\\/]+/gu, path.sep)
}

function requireSource(
  checkoutRoot: string,
  configuredPath: string,
  kind: SourceKind,
  vendorId: string,
): string {
  const requested = path.resolve(checkoutRoot, portablePath(configuredPath))
  if (!isPathInside(checkoutRoot, requested)) {
    throw new Error(`Vendor "${vendorId}" source resolves outside its checkout: ${configuredPath}`)
  }
  if (!fs.existsSync(requested)) {
    throw new Error(`Vendor "${vendorId}" is missing configured source: ${configuredPath}`)
  }

  const resolved = fs.realpathSync(requested)
  if (!isPathInside(checkoutRoot, resolved)) {
    throw new Error(`Vendor "${vendorId}" source resolves outside its checkout: ${configuredPath}`)
  }

  const stats = fs.statSync(resolved)
  if (kind === 'file' ? !stats.isFile() : !stats.isDirectory()) {
    throw new Error(`Vendor "${vendorId}" configured source has invalid type: ${configuredPath}`)
  }

  validateSourceTree(resolved, checkoutRoot, vendorId, new Set())
  return resolved
}

function validateSourceTree(
  source: string,
  checkoutRoot: string,
  vendorId: string,
  ancestors: Set<string>,
): void {
  const resolved = fs.realpathSync(source)
  if (!isPathInside(checkoutRoot, resolved)) {
    throw new Error(`Vendor "${vendorId}" source symlink escapes outside its checkout: ${source}`)
  }

  const stats = fs.statSync(resolved)
  if (stats.isFile()) {
    return
  }
  if (!stats.isDirectory()) {
    throw new Error(`Vendor "${vendorId}" source contains an unsupported filesystem entry: ${source}`)
  }

  const key = process.platform === 'win32' ? resolved.toLowerCase() : resolved
  if (ancestors.has(key)) {
    throw new Error(`Vendor "${vendorId}" source contains a recursive symlink cycle: ${source}`)
  }

  ancestors.add(key)
  for (const entry of fs.readdirSync(resolved, { withFileTypes: true })) {
    validateSourceTree(path.join(resolved, entry.name), checkoutRoot, vendorId, ancestors)
  }
  ancestors.delete(key)
}

function validateRoleSourceTree(source: string, roleRoot: string, vendorId: string): void {
  const relative = path.relative(roleRoot, source).replace(/\\/gu, '/')
  const segments = relative.split('/').filter(Boolean).map(segment => segment.toLowerCase())
  const airulesIndex = segments.indexOf('.airules')
  if (airulesIndex === 0) {
    throw new Error(`Vendor "${vendorId}" role source contains project instance state at its root: ${relative}`)
  }
  if (airulesIndex >= 0) {
    const statePath = segments.slice(airulesIndex + 1)
    const stateRoot = statePath[0]
    const stateFile = statePath.at(-1)
    const forbiddenRoot = new Set(['state', 'tasks', 'workspace', 'runtime', 'platform'])
    const forbiddenKnowledge = stateRoot === 'knowledge'
      && ['approved', 'candidates', 'reviews', 'tombstones', 'index'].includes(statePath[1] ?? '')
    const forbiddenEvidence = stateRoot === 'evidence'
      && ['logs', 'manifests', 'reports'].includes(statePath[1] ?? '')
    if (
      forbiddenRoot.has(stateRoot ?? '')
      || forbiddenKnowledge
      || forbiddenEvidence
      || stateFile === 'project.json'
      || stateFile === 'events.jsonl'
      || stateFile === 'snapshot.json'
      || stateFile === 'state.lock'
    ) {
      throw new Error(`Vendor "${vendorId}" role source contains forbidden project instance state: ${relative}`)
    }
  }
  const stats = fs.lstatSync(source)
  if (stats.isSymbolicLink()) {
    throw new Error(`Vendor "${vendorId}" role source must not contain symbolic links: ${source}`)
  }
  const resolved = fs.realpathSync(source)
  if (!isPathInside(roleRoot, resolved)) {
    throw new Error(`Vendor "${vendorId}" role source resolves outside the selected role: ${source}`)
  }
  if (stats.isFile()) {
    return
  }
  if (!stats.isDirectory()) {
    throw new Error(`Vendor "${vendorId}" role source contains an unsupported filesystem entry: ${source}`)
  }
  for (const entry of fs.readdirSync(source, { withFileTypes: true })) {
    validateRoleSourceTree(path.join(source, entry.name), roleRoot, vendorId)
  }
}

function requireRoleAssetRoot(
  assets: Record<string, unknown> | undefined,
  key: string,
  roleManifest: string,
): string {
  const declared = assets?.[key]
  const configured = declared === undefined ? defaultCanonicalRoleAssetRoots[key as keyof CanonicalRoleAssetRoots] : declared
  if (typeof configured !== 'string' || configured.length === 0) {
    throw new Error(`AIRules role asset root "${key}" must be a non-empty relative path: ${roleManifest}`)
  }

  const normalized = path.posix.normalize(configured.replace(/\\/gu, '/'))
  if (/^[A-Za-z]:/u.test(normalized) || path.posix.isAbsolute(normalized) || normalized === '..' || normalized.startsWith('../') || normalized.split('/').includes('..')) {
    throw new Error(`AIRules role asset root "${key}" must stay inside the role: ${roleManifest}`)
  }
  return normalized
}

function requireCanonicalRoleContract(roleRoot: string, role: string, vendorId: string, sourceDir: string) {
  const roleManifest = path.join(roleRoot, 'role.yaml')
  const roleManifestStats = fs.lstatSync(roleManifest, { throwIfNoEntry: false })
  if (!roleManifestStats?.isFile() || roleManifestStats.isSymbolicLink()) {
    throw new Error(`Vendor "${vendorId}" canonical role manifest must be a plain file: ${roleManifest}`)
  }

  let contract
  try {
    contract = readRoleContract(roleManifest)
  }
  catch (error) {
    throw new Error(`Vendor "${vendorId}" role.yaml is invalid: ${String(error)}`, { cause: error })
  }
  if (contract.roleId !== role) {
    throw new Error(`Vendor "${vendorId}" role.yaml role_id must equal selected role "${role}"`)
  }
  if (contract.canonicalRoot !== undefined && contract.canonicalRoot !== sourceDir) {
    throw new Error(`Vendor "${vendorId}" role.yaml canonical_root must equal ${sourceDir}`)
  }

  if (contract.assets !== undefined && !isRecord(contract.assets))
    throw new Error(`Vendor "${vendorId}" role.yaml assets must be an object`)
  const assets = contract.assets as Record<string, unknown> | undefined
  const skillsPath = requireRoleAssetRoot(assets, 'skills', roleManifest)
  const skillsRoot = resolveRoleChild(roleRoot, skillsPath, 'directory')
  if (assets?.skills !== undefined && !skillsRoot)
    throw new Error(`Role "${role}" is missing its declared skills directory: ${skillsPath}`)
  const commandsPath = requireRoleAssetRoot(assets, 'commands', roleManifest)
  const commandsRoot = resolveRoleChild(roleRoot, commandsPath, 'directory')
  if (assets?.commands !== undefined && !commandsRoot)
    throw new Error(`Role "${role}" is missing its declared commands directory: ${commandsPath}`)
  return {
    skillsRoot,
    commandsRoot,
    requiredSkillFiles: requiredSkillFiles(contract),
    project: contract.project,
    skillsOnly: assets?.skills !== undefined && Object.keys(assets).length === 1,
    mcp: requireRoleAssetRoot(assets, 'mcp', roleManifest),
  }
}

function rejectSymbolicLinkPathSegments(checkoutRoot: string, configuredPath: string, vendorId: string): void {
  let current = checkoutRoot
  for (const segment of portablePath(configuredPath).split(path.sep).filter(Boolean)) {
    current = path.join(current, segment)
    const stats = fs.lstatSync(current, { throwIfNoEntry: false })
    if (!stats) {
      return
    }
    if (stats.isSymbolicLink()) {
      const relative = path.relative(checkoutRoot, current).replace(/\\/gu, '/')
      throw new Error(`Vendor "${vendorId}" selected role source path must not contain symbolic links: ${relative}`)
    }
  }
}

function requireManagedTarget(homeDir: string, kind: PlannedAsset['kind'], configuredTarget: string): string {
  const vendorRoot = path.resolve(homeDir, 'vendor')
  const target = path.resolve(homeDir, portablePath(configuredTarget))
  const skillsRoot = path.join(vendorRoot, 'skills')
  const commandsRoot = path.join(vendorRoot, 'commands')
  const mcpsRoot = path.join(vendorRoot, 'mcps')
  const validSkillTarget = (kind === 'skill' || kind === 'namespace-dir')
    && isPathInside(skillsRoot, target) && target !== skillsRoot
  const validMcpTarget = kind === 'mcp-file'
    && isPathInside(mcpsRoot, target) && target !== mcpsRoot && path.basename(target) === 'mcp.json'
  const validCommandTarget = kind === 'commands-dir'
    ? target === commandsRoot
    : kind === 'command' && isPathInside(commandsRoot, target) && target !== commandsRoot
  const valid = validSkillTarget || validMcpTarget || validCommandTarget

  if (!valid) {
    throw new Error(`Vendor target resolves outside its managed staging root: ${configuredTarget}`)
  }

  const relative = path.relative(vendorRoot, target)
  return relative
}

function requireSkill(source: string, checkoutRoot: string, vendorId: string): void {
  const skillFile = path.join(source, 'SKILL.md')
  if (!fs.existsSync(skillFile)) {
    throw new Error(`Vendor "${vendorId}" skill is missing SKILL.md: ${source}`)
  }
  requireSource(checkoutRoot, path.relative(checkoutRoot, skillFile), 'file', vendorId)
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function compareStable(left: string, right: string): number {
  const leftKey = left.toLowerCase()
  const rightKey = right.toLowerCase()
  if (leftKey !== rightKey) {
    return leftKey < rightKey ? -1 : 1
  }
  return left === right ? 0 : left < right ? -1 : 1
}

function expandCommands(
  sourceRoot: string,
  vendorId: string,
  setup: NonNullable<VendorLink['setup']>,
  origin: string,
): PlannedAsset[] {
  return discoverCommandSources(sourceRoot).map(({ name, source }) => ({
    vendorId,
    kind: 'command',
    commandName: name,
    source,
    target: path.join('commands', fs.statSync(source).isFile() ? `${name}.md` : name),
    setup,
    origin,
  }))
}

function expandOrdinaryLink(
  homeDir: string,
  vendorId: string,
  link: VendorLink,
  setup: NonNullable<VendorLink['setup']>,
  origin: string,
): PlannedAsset[] {
  const checkoutRoot = path.resolve(homeDir, 'vendor', 'repos', vendorId)

  if (link.kind === 'commands-dir') {
    requireManagedTarget(homeDir, link.kind, link.target)
    const commandsRoot = requireSource(checkoutRoot, link.source, 'directory', vendorId)
    return expandCommands(commandsRoot, vendorId, setup, origin)
  }

  if (link.kind === 'namespace-dir') {
    const namespaceRoot = requireSource(checkoutRoot, link.source, 'directory', vendorId)
    return collectFlattenedSkillSources(namespaceRoot).map(({ name, source }) => {
      requireSkill(source, checkoutRoot, vendorId)
      return {
        vendorId,
        kind: 'skill',
        source,
        target: requireManagedTarget(homeDir, 'skill', path.posix.join('vendor', 'skills', name)),
        setup,
        origin,
      }
    })
  }

  if (link.kind === 'role-assets-dir') {
    throw new Error('role-assets must be expanded through the canonical role staging path')
  }

  if (link.kind === 'mcp-file') {
    return [{
      vendorId,
      kind: link.kind,
      source: requireSource(checkoutRoot, link.source, 'file', vendorId),
      target: requireManagedTarget(homeDir, link.kind, link.target),
      setup,
      origin,
    }]
  }

  const source = requireSource(checkoutRoot, link.source, 'directory', vendorId)
  requireSkill(source, checkoutRoot, vendorId)

  return [{
    vendorId,
    kind: link.kind,
    source,
    target: requireManagedTarget(homeDir, link.kind, link.target),
    setup,
    origin,
  }]
}

function conflicts(left: string, right: string): boolean {
  const leftKey = left.replace(/\\/gu, '/').toLowerCase()
  const rightKey = right.replace(/\\/gu, '/').toLowerCase()
  return leftKey === rightKey
    || leftKey.startsWith(`${rightKey}/`)
    || rightKey.startsWith(`${leftKey}/`)
}

function requireNoTargetConflicts(assets: PlannedAsset[], label: string): PlannedAsset[] {
  const accepted: PlannedAsset[] = []
  const callableName = (asset: PlannedAsset): string | undefined => asset.kind === 'command'
    ? asset.commandName?.toLowerCase()
    : asset.kind === 'skill' ? path.basename(asset.target).toLowerCase() : undefined
  for (const asset of assets) {
    const name = callableName(asset)
    const previous = accepted.find(candidate => conflicts(candidate.target, asset.target)
      || (name !== undefined && (asset.kind === 'command' || candidate.kind === 'command') && callableName(candidate) === name))
    if (previous) {
      // A skill selected by a base role can also be included in a child namespace.
      if (previous.vendorId === asset.vendorId && previous.kind === asset.kind
        && previous.source === asset.source && previous.target === asset.target
        && setupIdentity(previous.setup) === setupIdentity(asset.setup)) {
        continue
      }
      throw new Error(`${label} at "${asset.target}": ${previous.origin} (${previous.vendorId}, ${previous.source}) conflicts with ${asset.origin} (${asset.vendorId}, ${asset.source})`)
    }
    accepted.push(asset)
  }
  return accepted
}

function resolveRoleChild(
  roleRoot: string,
  relativePath: string,
  kind: SourceKind,
): string | undefined {
  const requested = path.join(roleRoot, portablePath(relativePath))
  if (!fs.existsSync(requested)) {
    return undefined
  }

  const resolved = fs.realpathSync(requested)
  if (!isPathInside(roleRoot, resolved)) {
    throw new Error(`Role asset resolves outside the selected role: ${relativePath}`)
  }
  const stats = fs.statSync(resolved)
  if (kind === 'file' ? !stats.isFile() : !stats.isDirectory()) {
    throw new Error(`Role asset has invalid type: ${relativePath}`)
  }
  return resolved
}

function resolveRoleSource(
  homeDir: string,
  role: string,
  vendorId: string,
  sourceDir: string,
): string {
  const expectedSources = BUNDLE_SOURCE_DIRECTORIES.map(directory => path.posix.join(directory, role))
  if (!expectedSources.includes(sourceDir)) {
    throw new Error(`Vendor "${vendorId}" role-assets source must be exactly ${expectedSources.join(' or ')}`)
  }

  const checkoutRoot = path.resolve(homeDir, 'vendor', 'repos', vendorId)
  rejectSymbolicLinkPathSegments(checkoutRoot, sourceDir, vendorId)
  const roleRoot = requireSource(checkoutRoot, sourceDir, 'directory', vendorId)
  validateRoleSourceTree(roleRoot, roleRoot, vendorId)
  return roleRoot
}

function expandRoleAssets(roleRoot: string, skillsRoot: string | undefined, commandsRoot: string | undefined, vendorId: string, setup: NonNullable<VendorLink['setup']>, origin: string): PlannedAsset[] {
  const roleAssets: PlannedAsset[] = []
  if (skillsRoot) {
    for (const { name, source } of collectFlattenedSkillSources(skillsRoot)) {
      requireSkill(source, roleRoot, vendorId)
      roleAssets.push({
        vendorId,
        kind: 'skill',
        source,
        target: path.join('skills', name),
        setup,
        origin,
      })
    }
  }
  if (commandsRoot)
    roleAssets.push(...expandCommands(commandsRoot, vendorId, setup, origin))

  return requireNoTargetConflicts(roleAssets, 'Canonical role-assets target conflict')
}

export function buildStagingPlan(
  manifest: VendorManifest,
  homeDir: string,
  role: string,
): VendorStagingPlan {
  const ordinary: PlannedAsset[] = []
  const roleDeclarations: Array<{ vendorId: string, source: string, setup: NonNullable<VendorLink['setup']>, origin: string }> = []

  for (const [vendorId, vendor] of Object.entries(manifest.vendors)) {
    for (const [index, link] of vendor.links.entries()) {
      const setup = [...(vendor.setup ?? []), ...(link.setup ?? [])]
      const origin = manifest.origins?.[vendorId]?.links[index]?.join(', ') ?? vendorId
      if (link.kind === 'role-assets-dir') {
        roleDeclarations.push({ vendorId, source: link.source, setup, origin })
        continue
      }
      ordinary.push(...expandOrdinaryLink(homeDir, vendorId, link, setup, origin))
    }
  }

  const uniqueOrdinary = requireNoTargetConflicts(ordinary, 'Ordinary vendor target conflict')

  if (roleDeclarations.length > 1) {
    throw new Error('A vendor manifest may declare at most one canonical role-assets source')
  }

  const roleDeclaration = roleDeclarations[0]
  let roleSource: string | undefined
  let roleVendorId: string | undefined
  let roleMcpPath: string | undefined
  let roleAssets: PlannedAsset[] = []
  let sourceRequiredFiles: VendorManifest['requiredSkillFiles']
  if (roleDeclaration !== undefined) {
    roleSource = resolveRoleSource(homeDir, role, roleDeclaration.vendorId, roleDeclaration.source)
    roleVendorId = roleDeclaration.vendorId
    const roots = requireCanonicalRoleContract(roleSource, role, roleVendorId, roleDeclaration.source)
    if (Boolean(roots.project) !== Boolean(manifest.project))
      throw new Error(`Project installation scope mismatch for "${role}". Update the AIRules installer and distribution together.`)
    sourceRequiredFiles = roots.requiredSkillFiles
    roleAssets = expandRoleAssets(roleSource, roots.skillsRoot, roots.commandsRoot, roleVendorId, roleDeclaration.setup, roleDeclaration.origin)
    if (roots.skillsOnly && !roleAssets.some(asset => asset.kind === 'skill') && !uniqueOrdinary.some(asset => asset.kind === 'skill'))
      throw new Error(`Role "${role}" declares only skills but its distribution contains no SKILL.md`)
    const mcpRoot = resolveRoleChild(roleSource, roots.mcp, 'directory')
    roleMcpPath = mcpRoot ? path.join(mcpRoot, 'mcp.json') : undefined
  }
  const assets = requireNoTargetConflicts([...uniqueOrdinary, ...roleAssets], 'Role/shared managed target conflict')
  for (const declaration of [manifest.requiredSkillFiles, sourceRequiredFiles]) {
    for (const [skill, files] of Object.entries(declaration ?? {})) {
      const asset = assets.find(item => item.kind === 'skill' && item.target === path.join('skills', skill))
      if (!asset)
        throw new Error(`Missing skill "${skill}" required by role "${role}"`)
      for (const file of files)
        requireSource(asset.source, file, 'file', asset.vendorId)
    }
  }
  return {
    assets,
    ...(roleSource === undefined ? {} : { roleSource }),
    ...(roleVendorId === undefined ? {} : { roleVendorId }),
    ...(roleMcpPath === undefined ? {} : { roleMcpPath }),
    ...(roleDeclaration === undefined ? {} : { roleSetup: roleDeclaration.setup, roleOrigin: roleDeclaration.origin }),
  }
}

export function copyStagedAsset(source: string, target: string, dereference: boolean): void {
  // Node 22 on Windows can write a different path for non-ASCII names
  // (nodejs/node#61878). Accept every entry to use the Unicode-safe walk
  // instead of the native recursive copy, including for nested filenames.
  fs.cpSync(source, target, {
    recursive: true,
    dereference,
    filter: process.platform === 'win32' ? () => true : undefined,
  })
}

/** Compile the distribution copy only. Upstream checkouts and their headers are immutable. */
export function copyStagedSkill(source: string, target: string, owned: boolean, field = 'x-lw'): void {
  copyStagedAsset(source, target, true)
  if (!owned)
    return
  const file = path.join(target, 'SKILL.md')
  const input = fs.readFileSync(file, 'utf8')
  const front = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/u.exec(input)
  if (!front || !front[1].includes(field))
    return
  const meta = parse(front[1])
  if (isRecord(meta) && Object.hasOwn(meta, field)) {
    delete meta[field]
    fs.writeFileSync(file, `---\n${stringify(meta, { lineWidth: 0 })}---\n${input.slice(front[0].length)}`)
  }
}

function copyPlannedAsset(
  stagingRoot: string,
  asset: PlannedAsset,
  roleVendorId: string | undefined,
  mcpServers?: Record<string, unknown>,
): void {
  const target = path.join(stagingRoot, asset.target)
  fs.mkdirSync(path.dirname(target), { recursive: true })
  if (asset.kind === 'mcp-file') {
    fs.writeFileSync(target, `${JSON.stringify({ mcpServers }, null, 2)}\n`, 'utf8')
    return
  }
  if (asset.kind === 'skill')
    copyStagedSkill(asset.source, target, asset.vendorId === roleVendorId)
  else
    copyStagedAsset(asset.source, target, true)
}

function materializePlan(plan: VendorStagingPlan, role: string): MaterializedPlan {
  const buildRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-vendor-build-'))
  const stagingRoot = path.join(buildRoot, 'vendor')
  fs.mkdirSync(stagingRoot)

  try {
    const mcpServerOwners = new Map<string, McpServerOwner>()
    for (const asset of plan.assets) {
      const mcpCatalog = asset.kind === 'mcp-file' ? loadMcpCatalog(asset.source) : undefined
      const servers: Record<string, unknown> = Object.create(null)
      for (const [name, server] of Object.entries(mcpCatalog?.servers ?? {})) {
        if (mergeMcpServer(mcpServerOwners, name, {
          server,
          setup: [...(asset.setup ?? []), ...(mcpCatalog!.serverSetup[name] ?? [])],
        }, `${asset.origin} (${asset.vendorId}, ${asset.source})`)) {
          servers[name] = server
        }
      }
      copyPlannedAsset(stagingRoot, asset, plan.roleVendorId, servers)
    }
    if (plan.roleMcpPath && fs.existsSync(plan.roleMcpPath)) {
      for (const [name, server] of Object.entries(readMcpServerFile(plan.roleMcpPath))) {
        mergeMcpServer(mcpServerOwners, name, {
          server,
          setup: plan.roleSetup ?? [],
        }, `${plan.roleOrigin ?? `${role} [installation]`} (${plan.roleMcpPath})`)
      }
    }
    let roleStagingRoot: string | undefined
    if (plan.roleSource !== undefined && plan.roleVendorId !== undefined) {
      roleStagingRoot = path.join(buildRoot, 'roles', role)
      fs.mkdirSync(path.dirname(roleStagingRoot), { recursive: true })
      copyStagedAsset(plan.roleSource, roleStagingRoot, false)
      validateSourceTree(roleStagingRoot, buildRoot, 'staged-role', new Set())
    }
    return { buildRoot, stagingRoot, roleStagingRoot }
  }
  catch (error) {
    removeBestEffort(buildRoot)
    throw new Error(`Failed to materialize vendor staging: ${String(error)}`, { cause: error })
  }
}

function validateInventory(
  stagingRoot: string,
  finalVendorRoot: string,
  role: string,
  roleStagingRoot?: string,
): VendorAssetInventory {
  const skillsRoot = path.join(stagingRoot, 'skills')
  const skills = fs.existsSync(skillsRoot)
    ? fs.readdirSync(skillsRoot, { withFileTypes: true })
        .sort((left, right) => compareStable(left.name, right.name))
        .map((entry) => {
          const skillRoot = path.join(skillsRoot, entry.name)
          const skillFile = path.join(skillRoot, 'SKILL.md')
          if (!fs.statSync(skillRoot).isDirectory() || !fs.existsSync(skillFile) || !fs.statSync(skillFile).isFile()) {
            throw new Error(`Staged skill is missing SKILL.md: ${skillRoot}`)
          }
          return entry.name
        })
    : []

  return {
    role,
    ...(roleStagingRoot === undefined
      ? {}
      : { roleRoot: path.join(path.dirname(finalVendorRoot), 'roles', role) }),
    skills,
    commands: discoverCommandSources(path.join(stagingRoot, 'commands')).map(command => command.name),
  }
}

const managedEntryNames = ['skills', 'mcps', 'commands'] as const

function requirePlainDirectoryOrMissing(target: string, label: string): void {
  const stats = fs.lstatSync(target, { throwIfNoEntry: false })
  if (stats && (!stats.isDirectory() || stats.isSymbolicLink())) {
    throw new Error(`${label} has invalid type: ${target}`)
  }
}

function removeBestEffort(target: string): void {
  try {
    fs.rmSync(target, { recursive: true, force: true })
  }
  catch {
    // Cleanup happens after the semantic result is known and cannot change it.
  }
}

function rollbackManagedEntries(entries: ManagedEntryCommit[]): Error[] {
  const rollbackErrors: Error[] = []

  for (const entry of [...entries].reverse()) {
    try {
      if (entry.installedNext && fs.existsSync(entry.current)) {
        fs.rmSync(entry.current, { recursive: true, force: true })
      }
      if (entry.movedCurrent) {
        fs.renameSync(entry.backup, entry.current)
      }
    }
    catch (error) {
      rollbackErrors.push(error instanceof Error ? error : new Error(String(error)))
    }
  }

  return rollbackErrors
}

function managedChildNames(currentRoot: string | undefined, nextRoot: string | undefined, label: string): string[] {
  const names = new Map<string, string>()
  for (const root of [currentRoot, nextRoot]) {
    if (root === undefined || !fs.existsSync(root))
      continue
    requirePlainDirectoryOrMissing(root, label)
    for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
      if (!entry.isDirectory() && !entry.isFile())
        throw new Error(`${label} has unsupported filesystem type: ${path.join(root, entry.name)}`)
      const key = entry.name.toLowerCase()
      const previous = names.get(key)
      if (previous !== undefined && previous !== entry.name)
        throw new Error(`${label} names differ only by case: ${previous}, ${entry.name}`)
      names.set(key, entry.name)
    }
  }
  return [...names.values()].sort(compareStable)
}

function isPlainDirectory(target: string): boolean {
  const stats = fs.lstatSync(target, { throwIfNoEntry: false })
  return stats !== undefined && stats.isDirectory() && !stats.isSymbolicLink()
}

function preflightDirectoryContents(currentRoot: string | undefined, nextRoot: string | undefined, label: string): void {
  for (const name of managedChildNames(currentRoot, nextRoot, label)) {
    const currentChild = currentRoot === undefined ? undefined : path.join(currentRoot, name)
    const nextChild = nextRoot === undefined ? undefined : path.join(nextRoot, name)
    const currentDirectory = currentChild !== undefined && isPlainDirectory(currentChild) ? currentChild : undefined
    const nextDirectory = nextChild !== undefined && isPlainDirectory(nextChild) ? nextChild : undefined
    if (currentDirectory !== undefined || nextDirectory !== undefined)
      preflightDirectoryContents(currentDirectory, nextDirectory, label)
  }
}

function requireManagedDirectory(target: string, label: string): void {
  requirePlainDirectoryOrMissing(target, label)
  const parent = path.dirname(target)
  requirePlainDirectoryOrMissing(parent, `${label} parent`)
  if (!fs.existsSync(parent))
    return
  const name = path.basename(target)
  const caseAlias = fs.readdirSync(parent).find(child => child.toLowerCase() === name.toLowerCase() && child !== name)
  if (caseAlias !== undefined)
    throw new Error(`${label} names differ only by case: ${caseAlias}, ${name}`)
}

/** Validate every managed destination before setup can produce side effects. */
function preflightManagedEntries(stagingRoot: string, roleStagingRoot: string | undefined, homeDir: string, role: string): void {
  const resolvedHome = path.resolve(homeDir)
  const vendorRoot = path.join(resolvedHome, 'vendor')
  requireManagedDirectory(vendorRoot, 'Vendor staging root')
  for (const name of managedEntryNames) {
    const current = path.join(vendorRoot, name)
    const next = path.join(stagingRoot, name)
    requireManagedDirectory(current, `Managed vendor ${name} root`)
    preflightDirectoryContents(current, next, `Managed vendor ${name} directory`)
  }
  if (roleStagingRoot !== undefined) {
    const rolesRoot = path.join(resolvedHome, 'roles')
    requireManagedDirectory(rolesRoot, 'AIRules roles root')
    const currentRole = path.join(rolesRoot, role)
    requireManagedDirectory(currentRole, 'Installed AIRules role')
    preflightDirectoryContents(currentRole, roleStagingRoot, 'Installed AIRules role directory')
  }
}

function commitDirectoryContents(
  currentRoot: string,
  nextRoot: string,
  backupRoot: string,
  committedEntries: ManagedEntryCommit[],
  emptiedRoots: string[],
): void {
  const childNames = managedChildNames(currentRoot, nextRoot, 'Managed vendor skill directory')
  for (const name of childNames) {
    const currentChild = path.join(currentRoot, name)
    const nextChild = path.join(nextRoot, name)
    const hasNextChild = fs.existsSync(nextChild)
    if (isPlainDirectory(currentChild) && (!hasNextChild || isPlainDirectory(nextChild))) {
      commitDirectoryContents(
        currentChild,
        nextChild,
        path.join(backupRoot, name),
        committedEntries,
        emptiedRoots,
      )
      if (!hasNextChild)
        emptiedRoots.push(currentChild)
      continue
    }

    const entry: ManagedEntryCommit = {
      current: currentChild,
      backup: path.join(backupRoot, name),
      movedCurrent: false,
      installedNext: false,
    }
    committedEntries.push(entry)

    if (fs.existsSync(entry.current)) {
      fs.mkdirSync(path.dirname(entry.backup), { recursive: true })
      fs.renameSync(entry.current, entry.backup)
      entry.movedCurrent = true
    }
    if (fs.existsSync(nextChild)) {
      fs.renameSync(nextChild, entry.current)
      entry.installedNext = true
    }
  }
}

function commitManagedChildren(
  spec: ManagedEntrySpec,
  committedEntries: ManagedEntryCommit[],
  createdRoots: string[],
  emptiedRoots: string[],
): void {
  requirePlainDirectoryOrMissing(spec.current, 'Managed vendor skills root')
  requirePlainDirectoryOrMissing(spec.next, 'Staged vendor skills root')
  const childNames = managedChildNames(spec.current, spec.next, 'Managed vendor skill')
  if (!fs.existsSync(spec.current)) {
    if (!fs.existsSync(spec.next))
      return
    fs.mkdirSync(spec.current, { recursive: true })
    createdRoots.push(spec.current)
  }

  if (childNames.length > 0)
    commitDirectoryContents(spec.current, spec.next, spec.backup, committedEntries, emptiedRoots)
}

async function commitManagedEntries(
  stagingRoot: string,
  roleStagingRoot: string | undefined,
  homeDir: string,
  role: string,
  projectAndVerify: RebuildVendorAssetsOptions['projectAndVerify'],
): Promise<void> {
  preflightManagedEntries(stagingRoot, roleStagingRoot, homeDir, role)
  const resolvedHome = path.resolve(homeDir)
  const vendorRoot = path.join(resolvedHome, 'vendor')
  const rolesRoot = path.join(resolvedHome, 'roles')
  requirePlainDirectoryOrMissing(vendorRoot, 'Vendor staging root')
  if (roleStagingRoot !== undefined) {
    requirePlainDirectoryOrMissing(rolesRoot, 'AIRules roles root')
  }
  fs.mkdirSync(vendorRoot, { recursive: true })
  if (roleStagingRoot !== undefined) {
    fs.mkdirSync(rolesRoot, { recursive: true })
    requirePlainDirectoryOrMissing(path.join(rolesRoot, role), 'Installed AIRules role')
  }

  const nextWorkspace = fs.mkdtempSync(path.join(resolvedHome, '.airules-vendor-next-'))
  const nextRoot = path.join(nextWorkspace, 'vendor')
  const backupRoot = fs.mkdtempSync(path.join(resolvedHome, '.airules-vendor-backup-'))
  const committedEntries: ManagedEntryCommit[] = []
  const createdRoots: string[] = []
  const emptiedRoots: string[] = []
  const rollback: ProjectionRollback = []

  try {
    fs.mkdirSync(nextRoot)
    copyStagedAsset(stagingRoot, nextRoot, true)
    const specs: ManagedEntrySpec[] = managedEntryNames.map(name => ({
      current: path.join(vendorRoot, name),
      next: path.join(nextRoot, name),
      backup: path.join(backupRoot, 'vendor', name),
      preserveRoot: name === 'skills',
    }))
    if (roleStagingRoot !== undefined) {
      const nextRole = path.join(nextWorkspace, 'roles', role)
      fs.mkdirSync(path.dirname(nextRole), { recursive: true })
      copyStagedAsset(roleStagingRoot, nextRole, true)
      specs.unshift({
        current: path.join(rolesRoot, role),
        next: nextRole,
        backup: path.join(backupRoot, 'roles', role),
      })
    }

    for (const spec of specs) {
      if (spec.preserveRoot) {
        commitManagedChildren(spec, committedEntries, createdRoots, emptiedRoots)
        continue
      }
      const entry: ManagedEntryCommit = {
        current: spec.current,
        backup: spec.backup,
        movedCurrent: false,
        installedNext: false,
      }
      committedEntries.push(entry)

      if (fs.existsSync(spec.current)) {
        fs.mkdirSync(path.dirname(spec.backup), { recursive: true })
        fs.renameSync(spec.current, spec.backup)
        entry.movedCurrent = true
      }
      if (fs.existsSync(spec.next)) {
        fs.mkdirSync(path.dirname(spec.current), { recursive: true })
        fs.renameSync(spec.next, spec.current)
        entry.installedNext = true
      }
    }
    // Retired directories cannot appear in the inventory used by projections.
    for (const root of emptiedRoots)
      removeEmptyDirectoryBestEffort(root, rollback)
    await projectAndVerify?.(rollback)
  }
  catch (error) {
    const rollbackErrors: Error[] = []
    for (const restore of rollback.reverse()) {
      try {
        restore()
      }
      catch (failure) {
        rollbackErrors.push(failure instanceof Error ? failure : new Error(String(failure)))
      }
    }
    rollbackErrors.push(...rollbackManagedEntries(committedEntries))
    for (const root of [...createdRoots].reverse()) {
      try {
        fs.rmdirSync(root)
      }
      catch (rollbackError) {
        rollbackErrors.push(rollbackError instanceof Error ? rollbackError : new Error(String(rollbackError)))
      }
    }
    removeBestEffort(nextWorkspace)
    if (rollbackErrors.length > 0) {
      throw new AggregateError(
        [error, ...rollbackErrors],
        `Role and vendor staging commit failed and rollback did not restore every managed asset: ${String(error)}; backups: ${backupRoot}; ${rollbackErrors.join('; ')}`,
      )
    }

    removeBestEffort(backupRoot)
    throw new Error(`Role and vendor staging commit failed; previous managed assets restored: ${String(error)}`, { cause: error })
  }

  removeBestEffort(nextWorkspace)
  removeBestEffort(backupRoot)
}

function removeEmptyDirectoryBestEffort(target: string, rollback?: ProjectionRollback): void {
  try {
    const mode = fs.statSync(target).mode & 0o777
    fs.rmdirSync(target)
    rollback?.push(() => fs.mkdirSync(target, { mode }))
  }
  catch {
    // Host junctions can keep an empty skill directory locked until projection finishes.
  }
}

function cleanupEmptyDirectoryTree(root: string, rollback?: ProjectionRollback): void {
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    if (entry.isDirectory())
      cleanupEmptyDirectoryTree(path.join(root, entry.name), rollback)
  }
  removeEmptyDirectoryBestEffort(root, rollback)
}

export function cleanupEmptyVendorSkillDirectories(homeDir: string, rollback?: ProjectionRollback): void {
  const skillsRoot = path.resolve(homeDir, 'vendor', 'skills')
  if (!fs.existsSync(skillsRoot))
    return
  requirePlainDirectoryOrMissing(skillsRoot, 'Managed vendor skills root')
  for (const entry of fs.readdirSync(skillsRoot, { withFileTypes: true })) {
    if (entry.isDirectory())
      cleanupEmptyDirectoryTree(path.join(skillsRoot, entry.name), rollback)
  }
}

export async function rebuildVendorAssets(options: RebuildVendorAssetsOptions): Promise<VendorAssetInventory> {
  const role = requireRoleName(options.role)
  // Manifest loading discovers the entire distribution registry. Local-only
  // project tools reuse staging utilities without shipping that registry.
  const manifest = options.manifest ?? await (await import('./vendors.js')).loadVendorManifest(options.manifestPath)
  if (manifest.project)
    throw new Error(`${role} requires --project and cannot be staged in a user installation`)
  const plan = buildStagingPlan(manifest, options.homeDir, role)
  const { buildRoot, stagingRoot, roleStagingRoot } = materializePlan(plan, role)
  const finalVendorRoot = path.resolve(options.homeDir, 'vendor')

  try {
    const inventory = validateInventory(stagingRoot, finalVendorRoot, role, roleStagingRoot)
    preflightManagedEntries(stagingRoot, roleStagingRoot, options.homeDir, role)
    await options.beforeCommit?.(inventory, stagingRoot)
    await commitManagedEntries(stagingRoot, roleStagingRoot, options.homeDir, role, options.projectAndVerify)
    return inventory
  }
  finally {
    removeBestEffort(buildRoot)
  }
}
