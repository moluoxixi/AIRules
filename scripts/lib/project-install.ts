import type { Composition } from './project-composition.js'
import type { ProjectAssets, ProjectManifest } from './project-hosts.js'
import type { ConfigEdit, McpState } from './project-mcp.js'
import type { VendorManifest } from './types/manifest.js'
import type { VendorStagingPlan } from './types/vendor-staging.js'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { isPathInside } from './canonical-path.js'
import { composeFiles, compositionBase, compositionDiff, stageComposition, validateLocalOwnership } from './project-composition.js'
import { declaredAssets, projectParents as parents, projectHost, projectSources, projectTargets, stageHost, stagePackages } from './project-hosts.js'
import { normalizeStandalone } from './project-legacy.js'
import { planMcp, projectServers, readConfig, verifyMcp } from './project-mcp.js'
import { checkScriptOutputs, runRequiredScripts, runtimePath } from './project-scripts.js'
import { requireRoleName } from './role-assets.js'
import { assertProjectionDirectory } from './skill-projection.js'
import { buildStagingPlan } from './vendor-staging.js'
import { ensureVendorRepo } from './vendor-sync.js'

type Action = 'install' | 'verify' | 'uninstall'
type Files = Record<string, string>
const legacyEntries = Symbol('legacyEntries')
interface Receipt {
  [legacyEntries]?: string[]
  distribution?: string
  retiredAgents?: Record<string, Record<string, number>>
  format: 1
  role: string
  version: string
  files: Files
  created: string[]
  hosts: string[]
  assets: ProjectAssets
  configs: Record<string, McpState>
}

const lockName = '.airules-install.lock'
function directories(entries: string[]) {
  return parents.filter(name => entries.some(entry => entry.startsWith(`${name}/`)))
}

function hash(file: string) {
  return createHash('sha256').update(fs.readFileSync(file)).digest('hex')
}

function exists(filename: string) {
  return fs.lstatSync(filename, { throwIfNoEntry: false }) !== undefined
}

function projectRoot(directory: string | undefined, role: string, userHome: string, moluoHome: string): string {
  if (!directory?.trim())
    throw new Error(`${role} requires --project <directory>. No user-level installation is available.`)
  assertProjectionDirectory(directory)
  if (!exists(directory))
    throw new Error(`Project directory does not exist: ${directory}`)
  const root = fs.realpathSync(directory)
  const homes = [os.homedir(), userHome]
  const hostPaths = ['.agents', '.codex', '.claude', '.moluoxixi', '.local/share/airules']
  const protectedDirs = [moluoHome, process.env.CODEX_HOME, process.env.CLAUDE_CONFIG_DIR, ...homes.flatMap(home => hostPaths.map(name => path.join(home, name)))]
  if (root === path.parse(root).root || homes.some(home => isPathInside(root, home))
    || protectedDirs.some(dir => dir && (isPathInside(dir, root)
      || parents.some(name => isPathInside(path.join(root, name), dir))))) {
    throw new Error(`Choose a project directory, not a user or host directory: ${root}`)
  }
  return root
}

function checkParents(root: string, entries: string[]) {
  const dirs = directories(entries)
  for (const name of dirs)
    assertProjectionDirectory(path.join(root, name))
  const listing = new Map<string, string[]>()
  for (const name of [...dirs, ...entries]) {
    const parent = path.dirname(path.join(root, name))
    const base = path.basename(name)
    if (!listing.has(parent))
      listing.set(parent, exists(parent) ? fs.readdirSync(parent) : [])
    if (listing.get(parent)!.some(n => n !== base && n.toLowerCase() === base.toLowerCase()))
      throw new Error(`Project path case collision: ${name}`)
  }
}

// Derive every target from the selected bundle. Paths in an on-disk receipt
// are compared as data and never used to choose what to replace or remove.
function inventory(root: string, entries: string[]): Files {
  const files: Files = {}
  function visit(relative: string) {
    const target = path.join(root, relative)
    const stat = fs.lstatSync(target, { throwIfNoEntry: false })
    if (!stat)
      throw new Error(`Project file missing: ${relative}`)
    if (stat.isDirectory()) {
      const children = fs.readdirSync(target)
      if (!children.length)
        throw new Error(`Unexpected empty directory: ${relative}`)
      for (const child of children)
        visit(`${relative}/${child}`)
    }
    else if (stat.isFile()) {
      files[relative] = hash(target)
    }
    else {
      throw new Error(`Project asset must not be a link or special file: ${relative}`)
    }
  }
  for (const entry of entries)
    visit(entry)
  return files
}

function checkFiles(expected: Files, actual: Files) {
  const changed = [...Object.keys(expected), ...Object.keys(actual)].find(key => expected[key] !== actual[key])
  if (changed)
    throw new Error(`Project file missing, modified or unmanaged; preserved: ${changed}`)
}

function receiptPath(role: string) {
  return `.airules/${role}.json`
}

function targets(role: string, hosts: string[], assets: ProjectAssets) {
  const paths = hosts.flatMap(host => projectTargets(projectHost(host), assets))
  if (hosts.length && assets.packages)
    paths.push(`.airules/${role}.packages`)
  if (hosts.length && assets.runtime)
    paths.push(runtimePath(role))
  return paths
}

function entries(state?: Receipt) {
  return state ? [...targets(state.role, state.hosts, state.assets), ...(state[legacyEntries] ?? [])] : []
}

function subset(files: Files, entry: string) {
  return Object.fromEntries(Object.entries(files).filter(([file]) => file === entry || file.startsWith(`${entry}/`)))
}

function withOptionalSkills(manifest: ProjectManifest, optional: string[]): ProjectManifest {
  if (!optional.length)
    return manifest
  return {
    ...manifest,
    requiredSkillFiles: { ...manifest.requiredSkillFiles, ...Object.fromEntries(optional.map(skill => [skill, ['SKILL.md']])) },
  }
}

function installedOptions(manifest: ProjectManifest, state?: Receipt) {
  const optional = manifest.scope?.optionalSkills ?? []
  return optional.some(name => state?.assets.skills.includes(name)) ? optional : []
}

function validateAssets(state: Receipt, manifest: ProjectManifest, action: Action) {
  const declared = declaredAssets(manifest)
  const current = state.version === manifest.project.version
  if (state.assets.packages !== declared.packages)
    throw new Error(`Invalid project package declaration: ${state.role}`)
  if ((current || state.assets.runtime) && state.assets.runtime !== declared.runtime)
    throw new Error(`Invalid project runtime declaration: ${state.role}`)
  if ((current || state.assets.localSkills) && !!state.assets.localSkills !== !!declared.localSkills)
    throw new Error(`Invalid project composition declaration: ${state.role}`)
  if (current) {
    for (const script of manifest.project.requiredScripts ?? []) {
      if (script.retain && state.files[`${runtimePath(state.role)}/${path.basename(script.path)}`] !== script.sha256)
        throw new Error(`Missing or modified retained script: ${script.path}`)
    }
  }
  if (!current && action === 'verify') {
    const hint = manifest.scope ? 'Run install.mjs to update or restore the previous distribution.' : 'Run install --project again.'
    throw new Error(`Installed ${state.role} ${state.version}, expected ${manifest.project.version}. ${hint}`)
  }
  function checkScope(key: string, names: string[], allowed: string[]) {
    if (names.some(n => !allowed.includes(n)) || (current && names.length !== allowed.length))
      throw new Error(`Unexpected project ${key} in installation receipt for ${state.role}. Restore the previous distribution to verify or uninstall.`)
  }
  for (const key of ['agents', 'commands', 'skills', 'resources'] as const) {
    if ((key === 'skills' && !manifest.requiredSkillFiles) || (key === 'resources' && !manifest.scope))
      continue
    checkScope(key, state.assets[key], declared[key])
  }
  for (const id of state.hosts) {
    const host = projectHost(id)
    if (manifest.scope)
      checkScope('MCP servers', Object.keys(state.configs[id]?.servers ?? {}), manifest.scope.servers)
    for (const name of state.assets.skills) {
      for (const file of ['SKILL.md', ...((current && manifest.requiredSkillFiles?.[name]) || [])]) {
        if (!state.files[`${host.skills}/${name}/${file}`])
          throw new Error(`Incomplete project skill: ${name}/${file}`)
      }
    }
    if (host.command.format === 'skill') {
      for (const command of state.assets.commands) {
        if (!state.files[`${host.skills}/${command}/agents/openai.yaml`] || !state.files[`${host.skills}/${command}/SKILL.md`])
          throw new Error(`Incomplete project command: ${command}`)
      }
    }
  }
}

function agentPaths(hosts: string[], assets: ProjectAssets) {
  return hosts.flatMap(id => assets.agents.map(name => projectHost(id).agent(name)))
}

// A retired digest identifies earlier host events. It never grants ownership
// of files, and is discarded when that host or agent is removed.
function agentHistory(previous: Receipt | undefined, paths: string[], files: Files) {
  if (!previous)
    return {}
  const retiredAgents: NonNullable<Receipt['retiredAgents']> = {}
  const until = Date.now()
  for (const name of paths) {
    const prior = previous.files[name]
    const entries = { ...previous.retiredAgents?.[name] }
    if (prior && files[name] && prior !== files[name])
      entries[prior] = until
    if (Object.keys(entries).length)
      retiredAgents[name] = entries
  }
  return Object.keys(retiredAgents).length ? { retiredAgents } : {}
}

function inspect(root: string, role: string, manifest?: ProjectManifest, action: Action = 'install'): Receipt | undefined {
  const receipt = receiptPath(role)
  checkParents(root, [receipt])
  const text = readConfig(root, receipt)
  if (text === undefined) {
    if (action !== 'install')
      throw new Error(`Missing project installation: ${receipt}`)
    return
  }
  const state: Receipt = JSON.parse(text)
  if (!manifest && (state?.format !== 1 || (!Object.hasOwn(state, 'role') && !Object.hasOwn(state, 'files'))))
    return
  if (state?.format !== 1 || state.role !== role || typeof state.version !== 'string' || !state.version
    || !state.files || typeof state.files !== 'object' || Array.isArray(state.files)
    || !Array.isArray(state.created) || !state.created.every(name => parents.includes(name))) {
    throw new Error(`Invalid installation receipt: ${receipt}`)
  }
  // Upgrade original, Codex-only receipts without trusting arbitrary paths.
  if (!state.hosts && !state.assets && !state.configs && !manifest) {
    // A legacy peer only owned Codex skills (including commands) and agents.
    // Reconstruct the units for sharing, then check the complete inventory.
    const files = Object.keys(state.files)
    const codex = projectHost('codex')
    const skillPrefix = `${codex.skills}/`
    const agentPrefix = `${path.posix.dirname(codex.agent('role'))}/`
    state.hosts = [codex.id]
    state.assets = {
      skills: files.filter(f => f.startsWith(skillPrefix) && f.endsWith('/SKILL.md'))
        .map(f => f.slice(skillPrefix.length, -'/SKILL.md'.length))
        .filter(name => !name.includes('/')),
      agents: files.filter(f => f.startsWith(agentPrefix) && f.endsWith('.toml'))
        .map(f => f.slice(agentPrefix.length, -'.toml'.length)),
      commands: [],
      resources: [],
    }
    state.configs = {}
  }
  if (!state.hosts && !state.assets && !state.configs && manifest) {
    state.hosts = ['codex']
    state.assets = declaredAssets(manifest)
    if (state.version !== manifest.project.version) {
      for (const kind of ['skills', 'commands', 'agents'] as const) {
        state.assets[kind] = state.assets[kind].filter(name =>
          Object.hasOwn(state.files, kind === 'agents' ? projectHost('codex').agent(name) : `${projectHost('codex').skills}/${name}/SKILL.md`))
      }
    }
    state.configs = {}
  }
  if (!Array.isArray(state.hosts) || !state.hosts.length || new Set(state.hosts).size !== state.hosts.length
    || !state.assets || !state.configs || typeof state.configs !== 'object' || Array.isArray(state.configs)
    || Object.keys(state.configs).some(id => !state.hosts.includes(id))) {
    throw new Error(`Invalid project targets in receipt: ${receipt}`)
  }
  if (state.distribution !== undefined && (typeof state.distribution !== 'string' || !/^[a-f0-9]{64}$/u.test(state.distribution)))
    throw new Error(`Invalid distribution identity: ${receipt}`)
  if (state.assets.resources === undefined)
    state[legacyEntries] = normalizeStandalone(state, manifest)
  const owned = entries(state)
  if (state.retiredAgents !== undefined) {
    const agents = new Set(agentPaths(state.hosts, state.assets))
    if (!state.retiredAgents || typeof state.retiredAgents !== 'object' || Array.isArray(state.retiredAgents)
      || Object.entries(state.retiredAgents).some(([key, records]) =>
        !agents.has(key) || !records || typeof records !== 'object' || Array.isArray(records)
        || Object.entries(records).some(([digest, until]) =>
          !/^[a-f0-9]{64}$/u.test(digest) || !Number.isSafeInteger(until) || until <= 0 || until > Date.now()))) {
      throw new Error(`Invalid agent history: ${receipt}`)
    }
  }
  // A peer contributes ownership claims. Only intersecting files and MCP
  // servers are checked on disk, under the lock, before we rely on them.
  if (!manifest && action === 'install')
    return state
  checkParents(root, [...owned, ...Object.keys(state.configs).map(id => projectHost(id).mcp.path)])
  if (manifest)
    validateAssets(state, withOptionalSkills(manifest, installedOptions(manifest, state)), action)
  checkFiles(state.files, inventory(root, owned))
  validateLocalOwnership(role, state.assets, state.hosts, state.files)
  for (const [id, config] of Object.entries(state.configs))
    verifyMcp(root, projectHost(id), config)
  return state
}

function otherReceipts(root: string, role: string): Receipt[] {
  const dir = path.join(root, '.airules')
  if (!exists(dir))
    return []
  const others: Receipt[] = []
  for (const filename of fs.readdirSync(dir)) {
    if (!/^[\w-]+\.json$/u.test(filename) || filename === `${role}.json`)
      continue
    const receipt = inspect(root, filename.slice(0, -5))
    if (receipt)
      others.push(receipt)
  }
  return others
}

function verifyShared(root: string, peers: Receipt[], touched: Set<string>) {
  for (const peer of peers) {
    const declared = new Set(entries(peer))
    const shared: string[] = []
    for (const entry of touched) {
      const recorded = Object.keys(peer.files).some(file => file === entry || file.startsWith(`${entry}/`))
      if (declared.has(entry) !== recorded)
        throw new Error(`Inconsistent ownership in ${receiptPath(peer.role)}, preserved: ${entry}`)
      if (recorded)
        shared.push(entry)
    }
    if (!shared.length)
      continue
    checkParents(root, shared)
    const actual = inventory(root, shared)
    for (const entry of shared)
      checkFiles(subset(peer.files, entry), subset(actual, entry))
    validateLocalOwnership(peer.role, peer.assets, peer.hosts, peer.files)
  }
}

function checkDestinations(root: string, paths: string[], known: Receipt[], staged?: Files) {
  checkParents(root, paths)
  for (const entry of paths) {
    if (!exists(path.join(root, entry)))
      continue
    const owner = known.find(state => entries(state).includes(entry))
    if (!owner)
      throw new Error(`Unmanaged project asset preserved: ${entry}`)
    if (staged)
      checkFiles(subset(owner.files, entry), subset(staged, entry))
  }
}

function prune(root: string, created: string[], undo?: (() => void)[]) {
  for (const name of [...parents].reverse()) {
    if (!created.includes(name))
      continue
    const directory = path.join(root, name)
    assertProjectionDirectory(directory)
    if (exists(directory) && !fs.readdirSync(directory).length) {
      const mode = fs.statSync(directory).mode
      fs.rmdirSync(directory)
      undo?.push(() => fs.mkdirSync(directory, { mode }))
    }
  }
}

// Stage on the destination filesystem. Serialise the short commit window across
// bundles, and keep backups if a second writer prevents safe rollback.
function commit(root: string, role: string, manifest: ProjectManifest, previous: Receipt | undefined, hosts: string[], plan?: VendorStagingPlan, installed = manifest, refresh?: Composition, distribution = plan ? undefined : previous?.distribution) {
  const work = path.join(root, lockName)
  const next = path.join(work, 'next')
  const backup = path.join(work, 'previous')
  const receipt = receiptPath(role)
  const undo: (() => void)[] = []
  const created: string[] = []
  let cleanup = true
  assertProjectionDirectory(root)
  fs.mkdirSync(work, { mode: 0o700 })
  try {
    const action = plan ? 'install' : refresh ? 'verify' : 'uninstall'
    const current = inspect(root, role, installed, action)
    if (JSON.stringify(current) !== JSON.stringify(previous))
      throw new Error('Project installation changed while fetching sources. Check the current version and retry.')
    const peers = otherReceipts(root, role)
    const shared = new Set(peers.flatMap(entries))
    const sources = plan && projectSources(plan, manifest)
    const assets = { ...(sources?.assets ?? previous!.assets) }
    const old = entries(previous)
    const configs: Receipt['configs'] = {}
    const edits: ConfigEdit[] = []
    const servers = plan ? projectServers(plan) : {}
    for (const id of new Set([...hosts, ...Object.keys(previous?.configs ?? {})])) {
      const host = projectHost(id)
      const prior = previous?.configs[id]
      if (!plan && hosts.includes(id)) {
        if (prior)
          configs[id] = prior
        continue
      }
      if (!prior && !Object.keys(servers).length)
        continue
      checkParents(root, [host.mcp.path])
      const others = peers.flatMap(p => p.configs[id] ? [p.configs[id]] : [])
      for (const peer of others) {
        const shared = Object.entries(peer.servers).filter(([name]) =>
          Object.hasOwn(servers, name) || Object.hasOwn(prior?.servers ?? {}, name))
        if (shared.length)
          verifyMcp(root, host, { ...peer, servers: Object.fromEntries(shared) })
      }
      const { state, edit } = planMcp(root, host, servers, prior, others)
      if (state)
        configs[id] = state
      if (edit)
        edits.push(edit)
    }

    if (sources) {
      stagePackages(next, sources.roleSource, role, manifest)
      for (const id of hosts)
        stageHost(projectHost(id), root, next, sources)
      runRequiredScripts(next, role, hosts, manifest, sources)
    }
    const composition = refresh ?? (sources && manifest.project.orchestration
      ? composeFiles(root, compositionBase(next, role, manifest), hosts)
      : undefined)
    if (composition) {
      assets.localSkills = composition.localSkills
      stageComposition(next, composition)
    }
    const staged = targets(role, hosts, assets)
    if (sources && manifest.project.requiredScripts)
      checkScriptOutputs(next, staged)
    // A local refresh produces only agents and project extensions. Preserve
    // everything else in place, including MCP, packages and shared skills.
    const refreshed = new Set(refresh
      ? hosts.flatMap(id => projectTargets(projectHost(id), {
          agents: assets.agents,
          skills: refresh.localSkills,
          commands: [],
          resources: [],
        }))
      : [])
    const files = refresh
      ? Object.assign({}, ...staged.map(entry => refreshed.has(entry) ? inventory(next, [entry]) : subset(previous!.files, entry))) as Files
      : inventory(sources ? next : root, staged)
    verifyShared(root, peers, new Set([...old, ...staged]))
    checkDestinations(root, staged.filter(entry => !old.includes(entry) || shared.has(entry)), peers, files)
    const needed = directories([receipt, ...staged, ...Object.keys(configs).map(id => projectHost(id).mcp.path)])
    for (const name of needed) {
      const directory = path.join(root, name)
      if (!exists(directory)) {
        fs.mkdirSync(directory)
        created.push(name)
      }
    }
    if (hosts.length) {
      const state: Receipt = {
        format: 1,
        role,
        version: plan ? manifest.project.version : previous!.version,
        ...(distribution ? { distribution } : {}),
        ...agentHistory(previous, agentPaths(hosts, assets), files),
        hosts,
        assets,
        configs,
        files,
        created: needed.filter(name => created.includes(name) || previous?.created.includes(name) || peers.some(p => p.created.includes(name))),
      }
      validateAssets(state, manifest, plan || refresh ? 'verify' : 'uninstall')
      validateLocalOwnership(role, assets, hosts, files)
      if (previous && !edits.length && JSON.stringify(state) === JSON.stringify(previous))
        return
      fs.mkdirSync(path.join(next, '.airules'), { recursive: true })
      fs.writeFileSync(path.join(next, receipt), `${JSON.stringify(state, null, 2)}\n`, { flag: 'wx' })
    }
    for (const edit of edits) {
      if (edit.after === undefined)
        continue
      const destination = path.join(next, edit.relative)
      fs.mkdirSync(path.dirname(destination), { recursive: true })
      const mode = edit.before === undefined ? 0o600 : fs.statSync(path.join(root, edit.relative)).mode & 0o777
      fs.writeFileSync(destination, edit.after, { flag: 'wx', mode })
    }

    function move(from: string, to: string) {
      assertProjectionDirectory(path.dirname(to))
      if (exists(to))
        throw new Error(`Project path already exists, preserved: ${to}`)
      fs.renameSync(from, to)
      undo.push(() => {
        assertProjectionDirectory(path.dirname(from))
        if (exists(from))
          throw new Error(`Cannot restore occupied path: ${from}`)
        fs.renameSync(to, from)
      })
    }

    function replace(entry: string, remove: boolean, add: boolean) {
      const target = path.join(root, entry)
      assertProjectionDirectory(path.dirname(target))
      if (remove) {
        const saved = path.join(backup, entry)
        fs.mkdirSync(path.dirname(saved), { recursive: true })
        move(target, saved)
      }
      if (add)
        move(path.join(next, entry), target)
    }

    const original = readConfig(root, receipt)
    if (JSON.stringify(inspect(root, role, installed, action)) !== JSON.stringify(previous))
      throw new Error('Project installation changed during staging')
    for (const entry of new Set([...old, ...staged])) {
      if (shared.has(entry) || (!plan && staged.includes(entry) && !refreshed.has(entry)))
        continue
      if (refresh && old.includes(entry) && staged.includes(entry)
        && JSON.stringify(subset(previous!.files, entry)) === JSON.stringify(subset(files, entry))) {
        continue
      }
      replace(entry, old.includes(entry), staged.includes(entry))
      if (old.includes(entry))
        checkFiles(subset(previous!.files, entry), inventory(backup, [entry]))
    }
    for (const edit of edits) {
      replace(edit.relative, edit.before !== undefined, edit.after !== undefined)
      if (edit.before !== undefined && readConfig(backup, edit.relative) !== edit.before)
        throw new Error(`Project configuration changed during installation: ${edit.relative}`)
    }
    replace(receipt, !!previous, !!hosts.length)
    if (previous && readConfig(backup, receipt) !== original)
      throw new Error('Project receipt changed during installation')
    if (hosts.length) {
      const saved = inspect(root, role, manifest, plan || refresh ? 'verify' : 'uninstall')!
      if (composition) {
        // Re-read the inputs while rollback is still possible. Someone may
        // have edited a project skill while the two hosts were being swapped.
        const latest = composeFiles(root, compositionBase(root, role, manifest), hosts)
        checkComposition(compositionDiff(root, latest, saved))
      }
    }
    if (previous)
      prune(root, previous.created, undo)
  }
  catch (error) {
    const failures: unknown[] = []
    for (const restore of undo.reverse()) {
      try {
        restore()
      }
      catch (failure) {
        failures.push(failure)
      }
    }
    if (failures.length) {
      cleanup = false
      throw new AggregateError([error, ...failures], `Project rollback incomplete. Preserved backups at ${work}: ${String(error)}`)
    }
    prune(root, created)
    throw error
  }
  finally {
    if (cleanup)
      fs.rmSync(work, { recursive: true, force: true })
  }
}

interface ProjectOptions {
  // Never infer permission to remove retired assets from a receipt alone.
  previous?: Pick<ProjectManifest, 'project' | 'requiredSkillFiles'>
  explicitHosts?: boolean
  distribution?: string
  extensions?: boolean
}

interface ProjectPaths { role: string, userHome: string, moluoHome: string }

export function runProject(
  action: Action,
  manifest: VendorManifest,
  paths: ProjectPaths,
  targetsForHost: string[],
  directory?: string,
  skipVendors = false,
  all = false,
  options: ProjectOptions = {},
): string {
  return runPreparedProject(action, manifest, paths, targetsForHost, directory, all, (apply) => {
    if (skipVendors)
      throw new Error('Project installation requires fresh vendor sources. Remove --skip-vendors.')
    const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-project-'))
    try {
      for (const vendor of Object.values(manifest.vendors))
        ensureVendorRepo(scratch, vendor)
      apply(buildStagingPlan(manifest, scratch, paths.role))
    }
    finally {
      fs.rmSync(scratch, { recursive: true, force: true })
    }
  }, options)
}

// Both sources use the same preflight, transaction and receipts. Only the
// remote CLI supplies a fetcher. The bundled runtime has no remote fallback.
export function runPreparedProject(
  action: Action,
  manifest: VendorManifest,
  paths: ProjectPaths,
  targetsForHost: string[],
  directory: string | undefined,
  all: boolean,
  withPlan: (apply: (plan: VendorStagingPlan) => void, optional: string[]) => void,
  options: ProjectOptions = {},
): string {
  const { role, userHome, moluoHome } = paths
  requireRoleName(role)
  if (!manifest.project)
    throw new Error(`${role} does not support --project or project uninstall`)
  const selected: ProjectManifest = { ...manifest, project: manifest.project }
  const root = projectRoot(directory, role, userHome, moluoHome)
  if (exists(path.join(root, lockName)))
    throw new Error(`Project installation in progress or interrupted. Check ${path.join(root, lockName)}`)
  const installed = action === 'install' && options.previous
    ? { ...selected, project: options.previous.project, requiredSkillFiles: options.previous.requiredSkillFiles }
    : selected
  const previous = inspect(root, role, installed, installed === selected ? action : 'verify')
  const active = installedOptions(selected, previous)
  const optional = options.extensions ? selected.scope?.optionalSkills ?? [] : active
  const effective = withOptionalSkills(selected, optional)
  if (action === 'verify' && options.extensions && !active.length)
    throw new Error('Optional skills not installed. Run install --extensions.')
  if (action === 'verify' && previous?.distribution && options.distribution && previous.distribution !== options.distribution)
    throw new Error(`Installed ${role} differs from this distribution. Run install to update or restore the previous package.`)
  if (action !== 'install' && !all && targetsForHost.some(id => !previous!.hosts.includes(id)))
    throw new Error(`Missing project installation for ${targetsForHost.join(', ')}: ${role}`)
  if (action === 'install') {
    if (options.explicitHosts && previous?.hosts.some(id => !targetsForHost.includes(id)))
      throw new Error('This project shares one distribution across hosts. Select all installed hosts with --host all.')
    const hosts = [...new Set([...(previous?.hosts ?? []), ...targetsForHost])].sort()
    if (!hosts.length)
      hosts.push('codex')
    const allowed = manifest.hosts
    if (allowed && hosts.some(id => !allowed.includes(id)))
      throw new Error(`Unsupported host for ${role}: ${hosts.join(', ')}`)
    const existing = [...otherReceipts(root, role), ...(previous ? [previous] : [])]
    checkDestinations(root, targets(role, hosts, declaredAssets(effective)), existing)
    withPlan(plan => commit(root, role, effective, previous, hosts, plan, installed, undefined, options.distribution), optional)
  }
  else if (action === 'uninstall') {
    const remaining = all ? [] : previous!.hosts.filter(id => !targetsForHost.includes(id))
    if (previous?.[legacyEntries] && remaining.length)
      throw new Error('Run install to migrate the legacy distribution before removing one host.')
    commit(root, role, effective, previous, remaining)
  }
  else if (selected.project.orchestration) {
    const composed = composeFiles(root, compositionBase(root, role, effective), previous!.hosts)
    checkComposition(compositionDiff(root, composed, previous!))
  }
  return root
}

function checkComposition(diff: ReturnType<typeof compositionDiff>) {
  if (diff.changed.length || diff.deleted.length)
    throw new Error(`项目编排有待应用的改动，请预览后运行 --write。${[...diff.changed, ...diff.deleted].join(' ')}`)
}

/** Local-only command used by retained bundle scripts. No fetch or project setup. */
export function composeProject(directory: string, role: string, action: '--preview' | '--write' | '--check') {
  requireRoleName(role)
  const root = projectRoot(directory, role, os.homedir(), path.join(os.homedir(), '.moluoxixi'))
  if (exists(path.join(root, lockName)))
    throw new Error(`Project installation in progress or interrupted. Check ${path.join(root, lockName)}`)
  const state = inspect(root, role, undefined, 'verify')
  if (!state?.assets.localSkills)
    throw new Error(`No project composition runtime for ${role}`)
  const base = compositionBase(root, role)
  const manifest: ProjectManifest = {
    version: 1,
    vendors: {},
    project: base.project,
    packages: base.packages,
    requiredSkillFiles: base.requiredSkillFiles,
  }
  validateAssets(state, manifest, 'verify')
  const composition = composeFiles(root, base, state.hosts)
  const custom = targets(role, state.hosts, { ...state.assets, localSkills: composition.localSkills })
  checkDestinations(root, custom, [state])
  const diff = compositionDiff(root, composition, state)
  if (action === '--check')
    checkComposition(diff)
  if (action === '--write' && (diff.changed.length || diff.deleted.length))
    commit(root, role, manifest, state, state.hosts, undefined, manifest, composition)
  return {
    action,
    role,
    hosts: state.hosts,
    source: `.airules/${role}`,
    field: base.project.orchestration!.field,
    availableAgents: base.project.agents,
    ...diff,
  }
}
