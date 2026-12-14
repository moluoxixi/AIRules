import type { ProjectInstallation, VendorManifest } from './types/manifest.js'
import type { VendorStagingPlan } from './types/vendor-staging.js'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { isPathInside } from './canonical-path.js'
import { renderCommandFiles } from './command-projection.js'
import { readRoleContract } from './role-contract.js'
import { assertProjectionDirectory } from './skill-projection.js'
import { buildStagingPlan } from './vendor-staging.js'
import { ensureVendorRepo } from './vendor-sync.js'

type ProjectManifest = VendorManifest & { project: ProjectInstallation }
type Action = 'install' | 'verify' | 'uninstall'
type Files = Record<string, string>
interface Receipt {
  format: 1
  role: string
  version: string
  files: Files
  created: string[]
}

const lockName = '.airules-install.lock'
const parents = ['.agents', '.agents/skills', '.codex', '.codex/agents', '.airules']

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
  const hostPaths = ['.agents', '.codex', '.moluoxixi', '.local/share/airules']
  const protectedDirs = [moluoHome, process.env.CODEX_HOME, ...homes.flatMap(home => hostPaths.map(name => path.join(home, name)))]
  if (root === path.parse(root).root || homes.some(home => isPathInside(root, home))
    || protectedDirs.some(dir => dir && (isPathInside(dir, root)
      || parents.some(name => isPathInside(path.join(root, name), dir))))) {
    throw new Error(`Choose a project directory, not a user or host directory: ${root}`)
  }
  return root
}

// Both the command and the ordinary skills must be discoverable from this
// project alone. Never use the host command directory or its global registry.
function units(manifest: ProjectManifest): string[] {
  const { agents, commands } = manifest.project
  const skills = [...Object.keys(manifest.requiredSkillFiles ?? {}), ...commands]
  if (new Set(skills).size !== skills.length || skills.some(name => !/^[a-z0-9][a-z0-9-]*$/u.test(name)))
    throw new Error('Invalid or conflicting project skill names')
  return [...skills.map(name => `.agents/skills/${name}`), ...agents.map(name => `.codex/agents/${name}.toml`)]
}

function checkParents(root: string, entries: string[]) {
  for (const name of parents)
    assertProjectionDirectory(path.join(root, name))
  const listing = new Map<string, string[]>()
  for (const name of [...parents, ...entries]) {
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

function owns(state: Receipt, entry: string) {
  const file = entry.startsWith('.agents/') ? `${entry}/SKILL.md` : entry
  return Object.hasOwn(state.files, file)
}

function inspect(root: string, role: string, manifest: ProjectManifest, action: Action): Receipt | undefined {
  const entries = units(manifest)
  const receipt = receiptPath(role)
  checkParents(root, [...entries, receipt])
  const filename = path.join(root, receipt)
  if (!exists(filename)) {
    if (action !== 'install')
      throw new Error(`Missing project installation: ${filename}`)
    const conflict = entries.find(entry => exists(path.join(root, entry)))
    if (conflict)
      throw new Error(`Unmanaged project asset preserved: ${conflict}`)
    return
  }
  if (!fs.lstatSync(filename).isFile())
    throw new Error(`Invalid installation receipt: ${filename}`)
  let state: Receipt
  try {
    state = JSON.parse(fs.readFileSync(filename, 'utf8'))
  }
  catch (cause) {
    throw new Error(`Cannot read project installation receipt: ${filename}`, { cause })
  }
  if (state?.format !== 1 || state.role !== role || typeof state.version !== 'string' || !state.version
    || !state.files || typeof state.files !== 'object' || Array.isArray(state.files)
    || !Array.isArray(state.created) || !state.created.every(name => parents.includes(name))) {
    throw new Error(`Invalid installation receipt: ${filename}`)
  }
  if (state.version !== manifest.project.version && action === 'verify')
    throw new Error(`Installed ${role} ${state.version}, expected ${manifest.project.version}. Run install --project again.`)
  // A newer bootstrap may add targets. It cannot claim an existing, unrelated
  // directory or silently remove a retired target it no longer declares.
  const upgrading = state.version !== manifest.project.version && action !== 'verify'
  const owned = entries.filter(entry => owns(state, entry))
  if (!owned.length)
    throw new Error(`No declared assets found in project receipt: ${filename}`)
  for (const entry of entries) {
    if (!owned.includes(entry) && (!upgrading || exists(path.join(root, entry))))
      throw new Error(`Missing declaration or unmanaged project asset preserved: ${entry}`)
  }
  checkFiles(state.files, inventory(root, owned))
  if (upgrading)
    return state
  for (const command of manifest.project.commands) {
    if (!state.files[`.agents/skills/${command}/agents/openai.yaml`])
      throw new Error(`Incomplete project command: ${command}`)
  }
  for (const [skill, files] of Object.entries(manifest.requiredSkillFiles ?? {})) {
    for (const file of ['SKILL.md', ...files]) {
      if (!state.files[`.agents/skills/${skill}/${file}`])
        throw new Error(`Incomplete project skill: ${skill}/${file}`)
    }
  }
  return state
}

function stage(plan: VendorStagingPlan, manifest: ProjectManifest, root: string, next: string) {
  if (!plan.roleSource || plan.roleMcpPath || plan.assets.some(asset => !['skill', 'command'].includes(asset.kind)))
    throw new Error('Project installation needs a bundle of skills, commands and agents')
  const source = readRoleContract(path.join(plan.roleSource, 'role.yaml'))
  if (JSON.stringify(source.project) !== JSON.stringify(manifest.project))
    throw new Error('Project bundle version or asset list differs from installer. Update the installer and distribution together.')
  const commands = plan.assets.filter(asset => asset.kind === 'command').map((asset) => {
    const { source, commandName } = asset
    return { name: commandName!, source, entryFile: fs.statSync(source).isFile() ? source : path.join(source, 'COMMAND.md') }
  })
  const projection = { format: 'skill', relDir: '.agents/skills', invocationPolicy: 'codex' } as const
  const { files } = renderCommandFiles(root, projection, commands)
  const skillNames = plan.assets.filter(asset => asset.kind === 'skill').map(asset => path.basename(asset.target))
  const expected = Object.keys(manifest.requiredSkillFiles ?? {}).sort()
  if (JSON.stringify(skillNames.sort()) !== JSON.stringify(expected)
    || JSON.stringify(commands.map(c => c.name).sort()) !== JSON.stringify([...manifest.project.commands].sort())) {
    throw new Error('Project skills or commands differ from the declared list')
  }
  for (const asset of plan.assets) {
    if (asset.kind === 'skill') {
      const destination = path.join(next, '.agents/skills', path.basename(asset.target))
      fs.cpSync(asset.source, destination, { recursive: true, dereference: true, filter: () => true })
    }
  }
  for (const [relative, file] of files) {
    const destination = path.join(next, relative)
    fs.mkdirSync(path.dirname(destination), { recursive: true })
    fs.writeFileSync(destination, file.content, { flag: 'wx', mode: file.mode })
  }
  for (const name of manifest.project.agents) {
    const filename = path.join(plan.roleSource, 'agents', `${name}.toml`)
    const content = fs.readFileSync(filename)
    if (!content.toString().startsWith(`name = "${name}"`))
      throw new Error(`Invalid project role: ${filename}`)
    fs.mkdirSync(path.join(next, '.codex/agents'), { recursive: true })
    fs.writeFileSync(path.join(next, '.codex/agents', `${name}.toml`), content, { flag: 'wx' })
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
function commit(root: string, role: string, manifest: ProjectManifest, previous: Receipt | undefined, plan?: VendorStagingPlan) {
  const work = path.join(root, lockName)
  const next = path.join(work, 'next')
  const backup = path.join(work, 'previous')
  const receipt = receiptPath(role)
  const entries = units(manifest)
  const undo: (() => void)[] = []
  const created: string[] = []
  let cleanup = true
  assertProjectionDirectory(root)
  fs.mkdirSync(work, { mode: 0o700 })
  try {
    if (plan)
      stage(plan, manifest, root, next)
    // A download can outlive a different install or uninstall in this project.
    const current = inspect(root, role, manifest, plan ? 'install' : 'uninstall')
    if (JSON.stringify(current) !== JSON.stringify(previous))
      throw new Error('Project installation changed while fetching sources. Check the current version and retry.')
    if (plan) {
      for (const name of parents) {
        const directory = path.join(root, name)
        if (!exists(directory)) {
          fs.mkdirSync(directory)
          created.push(name)
        }
      }
      const state: Receipt = {
        format: 1,
        role,
        version: manifest.project.version,
        files: inventory(next, entries),
        created: [...new Set([...(previous?.created ?? []), ...created])],
      }
      if (previous && JSON.stringify(state) === JSON.stringify(previous))
        return
      fs.mkdirSync(path.join(next, '.airules'))
      fs.writeFileSync(path.join(next, receipt), `${JSON.stringify(state, null, 2)}\n`, { flag: 'wx' })
      inspect(next, role, manifest, 'verify')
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

    for (const entry of [...entries, receipt]) {
      const target = path.join(root, entry)
      assertProjectionDirectory(path.dirname(target))
      if (previous && (entry === receipt || owns(previous, entry))) {
        const saved = path.join(backup, entry)
        fs.mkdirSync(path.dirname(saved), { recursive: true })
        move(target, saved)
      }
      if (plan)
        move(path.join(next, entry), target)
    }
    if (previous) {
      const saved = inspect(backup, role, manifest, 'uninstall')
      if (JSON.stringify(saved) !== JSON.stringify(previous))
        throw new Error('Project receipt changed during installation')
    }
    if (plan)
      inspect(root, role, manifest, 'verify')
    else if (previous)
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

export function runProject(
  action: Action,
  manifest: VendorManifest,
  paths: { role: string, userHome: string, moluoHome: string },
  directory?: string,
  skipVendors = false,
): string {
  const { role, userHome, moluoHome } = paths
  if (!manifest.project)
    throw new Error(`${role} does not support --project or project uninstall`)
  const selected = { ...manifest, project: manifest.project }
  const root = projectRoot(directory, role, userHome, moluoHome)
  if (exists(path.join(root, lockName)))
    throw new Error(`Project installation in progress or interrupted. Check ${path.join(root, lockName)}`)
  const previous = inspect(root, role, selected, action)
  if (action === 'install') {
    if (skipVendors)
      throw new Error('Project installation requires fresh vendor sources. Remove --skip-vendors.')
    const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-project-'))
    try {
      for (const vendor of Object.values(manifest.vendors))
        ensureVendorRepo(scratch, vendor)
      commit(root, role, selected, previous, buildStagingPlan(selected, scratch, role))
    }
    finally {
      fs.rmSync(scratch, { recursive: true, force: true })
    }
  }
  else if (action === 'uninstall') {
    commit(root, role, selected, previous)
  }
  return root
}
