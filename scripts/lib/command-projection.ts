import type { CommandSource } from './command-source.js'
import type { CommandProjection, HostConfig } from './types/hosts.js'
import type { ProjectionRollback } from './types/vendor-staging.js'
import { Buffer } from 'node:buffer'
import { createHash, randomUUID } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { parseDocument, stringify, visit } from 'yaml'
import { canonicalPath, isPathInside } from './canonical-path.js'
import { discoverCommandSources, readCommandSource } from './command-source.js'
import { resolveGlobalAgentSkillsPath, resolveHostPaths } from './hosts.js'
import { assertProjectionDirectory, collectFlattenedSkillSources, makeProjectionDirectory, managedSkillLink } from './skill-projection.js'

interface OutputFile {
  content: Buffer
  mode: number
}

interface FileRecord {
  hash: string
  mode: number
}

interface CommandState {
  version: 1
  hostHome: string
  files: Record<string, FileRecord>
}

interface CommandPlan {
  hostHome: string
  stateFile: string
  projection: CommandProjection
  sources: CommandSource[]
  files: Map<string, OutputFile>
  packageRoots: Set<string>
}

function hash(content: Buffer | string): string {
  return createHash('sha256').update(content).digest('hex')
}

function relativePath(value: string): string {
  if (!value || /[\\:]/u.test(value) || value.includes('\0') || path.posix.isAbsolute(value)
    || value.split('/').some(part => !part || part === '.' || part === '..')) {
    throw new Error(`Invalid managed command path: ${value}`)
  }
  return value
}

/** Never follow a user-owned symlink below the host root or alias a differently cased name. */
function safeTarget(root: string, relative: string, absent = new Set<string>()): string {
  const segments = relativePath(relative).split('/')
  let current = root
  for (const [index, segment] of segments.entries()) {
    const parent = fs.lstatSync(current, { throwIfNoEntry: false })
    if (parent?.isDirectory()) {
      const alias = fs.readdirSync(current).find(name => name.toLowerCase() === segment.toLowerCase() && name !== segment)
      if (alias)
        throw new Error(`Command path case collision: ${path.join(current, alias)} / ${segment}`)
    }
    current = path.join(current, segment)
    if (absent.has(segments.slice(0, index + 1).join('/')))
      return path.join(root, ...segments)
    const stats = fs.lstatSync(current, { throwIfNoEntry: false })
    if (stats?.isSymbolicLink())
      throw new Error(`Refusing to write commands through a symlink: ${current}`)
    if (stats && index < segments.length - 1 && !stats.isDirectory())
      throw new Error(`Command parent is not a directory: ${current}`)
  }
  return current
}

function parseMapping(content: string, filename: string): Record<string, unknown> {
  const document = parseDocument(content, { uniqueKeys: true, strict: true, merge: false })
  if (document.errors.length > 0)
    throw new Error(`Invalid command YAML ${filename}: ${document.errors.map(error => error.message).join('; ')}`)
  visit(document, {
    Alias() {
      throw new Error(`Command YAML aliases are not supported: ${filename}`)
    },
  })
  const value: unknown = document.toJS({ maxAliasCount: 0 })
  if (value !== null && (typeof value !== 'object' || Array.isArray(value)))
    throw new Error(`Command YAML must be a mapping: ${filename}`)
  return (value ?? {}) as Record<string, unknown>
}

function manualPolicy(content: Buffer | undefined, filename: string): Buffer {
  const metadata = content ? parseMapping(content.toString('utf8'), filename) : {}
  const policy = metadata.policy
  if (policy !== undefined && (policy === null || typeof policy !== 'object' || Array.isArray(policy)))
    throw new Error(`Command policy must be a mapping: ${filename}`)
  return Buffer.from(stringify({ ...metadata, policy: { ...(policy as Record<string, unknown> | undefined), allow_implicit_invocation: false } }))
}

function resources(source: CommandSource): Map<string, OutputFile> {
  const files = new Map<string, OutputFile>()
  if (!fs.statSync(source.source).isDirectory())
    return files
  const root = fs.realpathSync(source.source)
  const ancestors = new Set<string>()
  function walk(directory: string): void {
    const real = fs.realpathSync(directory)
    if (!isPathInside(root, real) || ancestors.has(real))
      throw new Error(`Command resource escapes its package or contains a cycle: ${directory}`)
    ancestors.add(real)
    for (const name of fs.readdirSync(directory).sort()) {
      const filename = path.join(directory, name)
      if (filename === source.entryFile)
        continue
      if (!isPathInside(root, filename))
        throw new Error(`Command resource escapes its package: ${filename}`)
      const stats = fs.statSync(filename)
      if (stats.isDirectory()) {
        walk(filename)
      }
      else if (stats.isFile()) {
        const relative = path.relative(source.source, filename).split(path.sep).join('/')
        files.set(relativePath(relative), { content: fs.readFileSync(filename), mode: stats.mode & 0o777 })
      }
      else {
        throw new Error(`Command resource must be a regular file: ${filename}`)
      }
    }
    ancestors.delete(real)
  }
  walk(source.source)
  return files
}

export function renderCommandFiles(hostHome: string, projection: CommandProjection, sources: CommandSource[]) {
  const files = new Map<string, OutputFile>()
  const names = new Set<string>()
  const packageRoots = new Set<string>()
  function add(relative: string, file: OutputFile): void {
    relativePath(relative)
    if (names.has(relative.toLowerCase()))
      throw new Error(`Command output collision: ${relative}`)
    names.add(relative.toLowerCase())
    files.set(relative, file)
  }
  for (const source of sources) {
    const { metadata, body } = readCommandSource(source.entryFile)
    const description = typeof metadata.description === 'string' && metadata.description.trim()
      ? metadata.description
      : `Manually run the ${source.name} command. Use only when explicitly requested.`
    const fallback = projection.format === 'skill'
    const entry = path.posix.join(projection.relDir, fallback ? `${source.name}/SKILL.md` : `${source.name}.md`)
    const bundled = fs.statSync(source.source).isDirectory()
    const resourceRoot = fallback
      ? path.posix.dirname(entry)
      : bundled ? `.airules-command-assets/${source.name}` : projection.relDir
    const data = resources(source)
    if (fallback || bundled)
      packageRoots.add(resourceRoot)
    const header: Record<string, unknown> = { ...metadata, description }
    if (fallback) {
      header.name = source.name
      header['disable-model-invocation'] = true
      header['user-invocable'] = true
      const policyFile = 'agents/openai.yaml'
      data.set(policyFile, { content: manualPolicy(data.get(policyFile)?.content, source.entryFile), mode: 0o644 })
    }
    else {
      delete header.name
      delete header.paths
      if (projection.invocationPolicy === 'frontmatter') {
        header['disable-model-invocation'] = true
        header['user-invocable'] = true
      }
    }
    const directory = path.join(hostHome, resourceRoot).split(path.sep).join('/')
    const resourceHint = bundled && !fallback && data.size > 0
      ? `Command resources: ${directory}. Resolve relative resource paths from this directory.\n\n`
      : ''
    add(entry, { content: Buffer.from(`---\n${stringify(header)}---\n${resourceHint}${body.replaceAll('{{COMMAND_DIR}}', directory)}`), mode: 0o644 })
    for (const [relative, file] of data)
      add(path.posix.join(resourceRoot, relative), file)
  }
  return { files, packageRoots }
}

function createPlan(config: HostConfig, moluoHome: string, userHome: string, vendorRoot = path.join(moluoHome, 'vendor')): CommandPlan {
  const resolved = resolveHostPaths(config, userHome)
  assertProjectionDirectory(resolved.hostHome)
  const hostHome = canonicalPath(resolved.hostHome)
  const projection: CommandProjection = resolved.commands ?? {
    format: 'skill',
    relDir: resolved.skillsDirName,
    invocationPolicy: 'unverified',
  }
  const sources = discoverCommandSources(path.join(vendorRoot, 'commands'))
  const { files, packageRoots } = renderCommandFiles(hostHome, projection, sources)
  const stateRelative = `state/command-projections/${config.id}-${hash(hostHome).slice(0, 16)}.json`
  return {
    hostHome,
    projection,
    sources,
    files,
    packageRoots,
    stateFile: safeTarget(canonicalPath(moluoHome), stateRelative),
  }
}

function readState(plan: CommandPlan): CommandState | undefined {
  if (!fs.existsSync(plan.stateFile))
    return undefined
  const value = JSON.parse(fs.readFileSync(plan.stateFile, 'utf8')) as CommandState
  if (value?.version !== 1 || value.hostHome !== plan.hostHome || !value.files
    || typeof value.files !== 'object' || Array.isArray(value.files)) {
    throw new Error(`Invalid command ownership manifest: ${plan.stateFile}`)
  }
  for (const [relative, record] of Object.entries(value.files)) {
    relativePath(relative)
    if (!record || !/^[a-f0-9]{64}$/u.test(record.hash) || !Number.isInteger(record.mode) || record.mode < 0 || record.mode > 0o777)
      throw new Error(`Invalid command ownership record: ${plan.stateFile}`)
  }
  return value
}

function readOutput(filename: string): OutputFile | undefined {
  const stats = fs.lstatSync(filename, { throwIfNoEntry: false })
  if (!stats)
    return undefined
  if (!stats.isFile())
    throw new Error(`Command output is not a regular file: ${filename}`)
  return { content: fs.readFileSync(filename), mode: stats.mode & 0o777 }
}

function fileRecord(file: OutputFile): FileRecord {
  return { hash: hash(file.content), mode: file.mode }
}

function matches(file: OutputFile, record: FileRecord): boolean {
  return hash(file.content) === record.hash && (process.platform === 'win32' || file.mode === record.mode)
}

function rejectSharedSkillDuplicates(plan: CommandPlan, config: HostConfig, moluoHome: string, userHome: string, owned: Record<string, FileRecord>, stagedSkills: string, retired?: ReadonlySet<string>): void {
  const { skillsDirName } = resolveHostPaths(config, userHome)
  const roots = [resolveGlobalAgentSkillsPath(userHome)]
  if (plan.projection.format === 'markdown')
    roots.push(path.join(plan.hostHome, skillsDirName))
  for (const root of roots) {
    if (!fs.existsSync(root))
      continue
    for (const source of plan.sources) {
      const name = fs.readdirSync(root).find(entry => entry.toLowerCase() === source.name.toLowerCase())
      if (!name)
        continue
      const target = path.join(root, name)
      const stats = fs.lstatSync(target)
      if (stats.isDirectory() && !fs.existsSync(path.join(target, 'SKILL.md')))
        continue
      const relative = path.relative(plan.hostHome, target).split(path.sep).join('/')
      if (Object.keys(owned).some(filename => filename.startsWith(`${relative}/`)))
        continue
      // The ordinary skills sync removes stale AIRules links after a role switch.
      if (stats.isSymbolicLink() && name === source.name
        && managedSkillLink(target, path.join(moluoHome, 'vendor', 'skills'), roots[0], retired)
        && !fs.existsSync(path.join(stagedSkills, name, 'SKILL.md'))) {
        continue
      }
      throw new Error(`Command "${source.name}" conflicts with an existing skill: ${target}`)
    }
  }
}

/** Only old AIRules skill links are replaceable; arbitrary user symlinks stay protected. */
function staleSkillLinks(plan: CommandPlan, moluoHome: string, userHome: string, stagedSkills: string, retired?: ReadonlySet<string>): Map<string, string> {
  const links = new Map<string, string>()
  if (plan.projection.format !== 'skill')
    return links
  const vendor = path.join(moluoHome, 'vendor', 'skills')
  const shared = resolveGlobalAgentSkillsPath(userHome)
  for (const source of plan.sources) {
    const relative = path.posix.join(plan.projection.relDir, source.name)
    safeTarget(plan.hostHome, path.posix.dirname(relative))
    const target = path.join(plan.hostHome, relative)
    if (!fs.lstatSync(target, { throwIfNoEntry: false })?.isSymbolicLink())
      continue
    if (managedSkillLink(target, vendor, shared, retired)
      && !fs.existsSync(path.join(stagedSkills, source.name, 'SKILL.md'))) {
      links.set(relative, fs.readlinkSync(target))
    }
  }
  return links
}

function assertReplaceableDirectory(directory: string, root: string, removable: Set<string>): void {
  for (const name of fs.readdirSync(directory)) {
    const target = path.join(directory, name)
    const stats = fs.lstatSync(target)
    if (stats.isDirectory()) {
      const relative = path.relative(root, target).split(path.sep).join('/')
      if (![...removable].some(file => file.startsWith(`${relative}/`)))
        throw new Error(`Command directory contains an unmanaged directory; preserved: ${target}`)
      assertReplaceableDirectory(target, root, removable)
    }
    else if (stats.isSymbolicLink() || !removable.has(path.relative(root, target).split(path.sep).join('/'))) {
      throw new Error(`Command directory contains unmanaged files; preserved: ${target}`)
    }
  }
}

/** Only a fully owned, unmodified command package can make way for a skill. */
function protectSkillTakeover(plan: CommandPlan, config: HostConfig, stagedSkills: string, userHome: string, removable: Set<string>): Set<string> {
  const retiring = new Set<string>()
  const { hostHome, projectSkills, skillsDirName, excludedSkills } = resolveHostPaths(config, userHome)
  if (!projectSkills || removable.size === 0)
    return retiring
  // Private host skills also include user-owned canonical skills, not just vendor output.
  const sourceRoots = [stagedSkills, resolveGlobalAgentSkillsPath(userHome)]
  const skills = sourceRoots.filter(root => fs.existsSync(root)).flatMap(root => collectFlattenedSkillSources(root))
  for (const skill of skills) {
    const relative = path.posix.join(skillsDirName, skill.name)
    if (excludedSkills.includes(skill.name) || ![...removable].some(file => file.startsWith(`${relative}/`)))
      continue
    const target = safeTarget(plan.hostHome, relative)
    if (fs.lstatSync(target, { throwIfNoEntry: false })?.isDirectory()) {
      assertReplaceableDirectory(target, plan.hostHome, removable)
      retiring.add(path.join(hostHome, relative))
    }
  }
  return retiring
}

function removeEmptyTree(directory: string): void {
  for (const name of fs.readdirSync(directory)) {
    const child = path.join(directory, name)
    if (!fs.lstatSync(child).isDirectory())
      throw new Error(`Command directory is not empty; preserved: ${child}`)
    removeEmptyTree(child)
  }
  fs.rmdirSync(directory)
}

function atomicWrite(filename: string, file: OutputFile, rollback?: ProjectionRollback): void {
  makeProjectionDirectory(path.dirname(filename), rollback)
  const temporary = path.join(path.dirname(filename), `.airules-command-${randomUUID()}.tmp`)
  try {
    fs.writeFileSync(temporary, file.content, { mode: file.mode, flag: 'wx' })
    fs.chmodSync(temporary, file.mode)
    fs.renameSync(temporary, filename)
  }
  finally {
    fs.rmSync(temporary, { force: true })
  }
}

function pruneEmptyParents(filename: string, root: string, rollback: ProjectionRollback): void {
  let directory = path.dirname(filename)
  while (directory !== root && isPathInside(root, directory)) {
    if (!fs.existsSync(directory) || fs.readdirSync(directory).length > 0)
      return
    const removed = directory
    const mode = fs.statSync(removed).mode & 0o777
    fs.rmdirSync(removed)
    rollback.push(() => {
      assertProjectionDirectory(path.dirname(removed))
      fs.mkdirSync(removed, { mode })
    })
    directory = path.dirname(directory)
  }
}

function prepareCommands(
  config: HostConfig,
  moluoHome: string,
  userHome: string,
  vendorRoot = path.join(moluoHome, 'vendor'),
  retired?: ReadonlySet<string>,
) {
  const plan = createPlan(config, moluoHome, userHome, vendorRoot)
  const previous = readState(plan)
  if (plan.sources.length === 0 && !previous)
    return
  const stagedSkills = path.join(vendorRoot, 'skills')
  const previousFiles = previous?.files ?? {}
  rejectSharedSkillDuplicates(plan, config, moluoHome, userHome, previousFiles, stagedSkills, retired)
  const staleLinks = staleSkillLinks(plan, moluoHome, userHome, stagedSkills, retired)
  const removable = new Set(Object.keys(previousFiles).filter(relative => !plan.files.has(relative)))
  const retiring = protectSkillTakeover(plan, config, stagedSkills, userHome, removable)
  const absent = new Set([...removable, ...staleLinks.keys()])
  for (const root of plan.packageRoots) {
    const target = safeTarget(plan.hostHome, root, absent)
    if (!staleLinks.has(root) && fs.existsSync(target) && !Object.keys(previousFiles).some(relative => relative.startsWith(`${root}/`)))
      throw new Error(`Command package conflicts with an unmanaged directory: ${target}`)
  }

  // Check every update and deletion before touching any host file.
  const backups = new Map<string, OutputFile | undefined>()
  for (const [relative, owned] of Object.entries(previousFiles)) {
    const target = safeTarget(plan.hostHome, relative)
    const actual = readOutput(target)
    if (actual && !matches(actual, owned))
      throw new Error(`Command file is unmanaged or locally modified; preserved: ${target}`)
    backups.set(relative, actual)
  }
  const replacementDirectories = new Set<string>()
  for (const relative of plan.files.keys()) {
    if (backups.has(relative))
      continue
    const target = safeTarget(plan.hostHome, relative, absent)
    const behindRemoval = [...absent].some(parent => relative.startsWith(`${parent}/`))
    const stats = behindRemoval ? undefined : fs.lstatSync(target, { throwIfNoEntry: false })
    if (stats?.isDirectory() && [...removable].some(child => child.startsWith(`${relative}/`))) {
      assertReplaceableDirectory(target, plan.hostHome, removable)
      replacementDirectories.add(relative)
    }
    else if (stats) {
      throw new Error(`Command file is unmanaged or locally modified; preserved: ${target}`)
    }
    backups.set(relative, undefined)
  }
  return { plan, staleLinks, removable, retiring, backups, replacementDirectories }
}

/** Validate staged commands, including transitions between ordinary skills and commands. */
export function preflightCommands(config: HostConfig, moluoHome: string, userHome: string, vendorRoot: string, retired?: ReadonlySet<string>) {
  return prepareCommands(config, moluoHome, userHome, vendorRoot, retired)?.retiring
}

/** Refuse to overwrite a change made after preflight, including during recovery. */
function checkCommandFile(target: string, expected: OutputFile | undefined) {
  assertProjectionDirectory(path.dirname(target))
  const actual = readOutput(target)
  if (actual ? !expected || !matches(actual, fileRecord(expected)) : expected)
    throw new Error(`Command target changed, preserved: ${target}`)
}

function installCommandFile(target: string, desired: OutputFile, previous: OutputFile | undefined, undo: ProjectionRollback) {
  checkCommandFile(target, previous)
  if (previous && matches(previous, fileRecord(desired)))
    return
  atomicWrite(target, desired, undo)
  undo.push(() => {
    checkCommandFile(target, desired)
    if (previous)
      atomicWrite(target, previous)
    else
      fs.unlinkSync(target)
  })
}

/** Project once per host; never put command wrappers in the shared skills directory. */
export function projectCommandsToHost(config: HostConfig, moluoHome: string, userHome: string, retired?: ReadonlySet<string>, rollback?: ProjectionRollback): number {
  const prepared = prepareCommands(config, moluoHome, userHome, undefined, retired)
  if (!prepared)
    return 0
  const { plan, staleLinks, removable, backups, replacementDirectories } = prepared
  const oldState = readOutput(plan.stateFile)
  const state: CommandState = {
    version: 1,
    hostHome: plan.hostHome,
    files: Object.fromEntries([...plan.files].map(([relative, file]) => [relative, fileRecord(file)])),
  }
  // A full install owns rollback until every host has passed verification.
  const undo: ProjectionRollback = rollback ?? []
  try {
    for (const [relative, source] of staleLinks) {
      const target = path.join(plan.hostHome, relative)
      assertProjectionDirectory(path.dirname(target))
      if (fs.readlinkSync(target) !== source)
        throw new Error(`Command target changed, preserved: ${target}`)
      fs.unlinkSync(target)
      undo.push(() => {
        assertProjectionDirectory(path.dirname(target))
        fs.symlinkSync(source, target, process.platform === 'win32' ? 'junction' : 'dir')
      })
    }
    for (const relative of removable) {
      const target = safeTarget(plan.hostHome, relative)
      const previous = backups.get(relative)
      checkCommandFile(target, previous)
      if (previous) {
        fs.unlinkSync(target)
        undo.push(() => {
          checkCommandFile(target, undefined)
          atomicWrite(target, previous)
        })
      }
      pruneEmptyParents(target, plan.hostHome, undo)
    }
    for (const relative of replacementDirectories) {
      const target = safeTarget(plan.hostHome, relative)
      if (fs.existsSync(target))
        removeEmptyTree(target)
    }
    for (const [relative, desired] of plan.files)
      installCommandFile(safeTarget(plan.hostHome, relative), desired, backups.get(relative), undo)
    installCommandFile(plan.stateFile, { content: Buffer.from(`${JSON.stringify(state, null, 2)}\n`), mode: 0o600 }, oldState, undo)
  }
  catch (error) {
    if (rollback)
      throw new Error(`Command projection failed: ${String(error)}`, { cause: error })
    const failures: string[] = []
    for (const restore of undo.reverse()) {
      try {
        restore()
      }
      catch (rollbackError) { failures.push(String(rollbackError)) }
    }
    throw new Error(`Command projection failed: ${String(error)}${failures.length ? `; rollback errors: ${failures.join('; ')}` : ''}`)
  }
  if (plan.sources.length > 0 && plan.projection.invocationPolicy === 'unverified') {
    console.warn(`[commands] ${config.id}: 已回退到私有 skills 并写入手动调用标记；该宿主是否加载此目录、是否执行禁止自动调用策略尚未确认。`)
  }
  console.log(`[commands] ${config.id}: ${plan.sources.length} command(s) → ${plan.projection.relDir} (${plan.projection.format})`)
  return plan.sources.length
}

/** Check current sources, generated policies, resources, and ownership; missing output is a failure. */
export function verifyCommandsForHost(config: HostConfig, moluoHome: string, userHome: string): void {
  const plan = createPlan(config, moluoHome, userHome)
  const state = readState(plan)
  if (plan.files.size === 0 && !state)
    return
  if (!state || Object.keys(state.files).length !== plan.files.size)
    throw new Error(`Command ownership inventory differs for ${config.id}; run sync`)
  for (const [relative, expected] of plan.files) {
    const target = safeTarget(plan.hostHome, relative)
    const actual = readOutput(target)
    const owned = state.files[relative]
    if (!actual || !owned || !matches(expected, owned) || !matches(actual, owned))
      throw new Error(`Missing or changed command output: ${target}`)
  }
  console.log(`[info] ${config.id} commands 验证通过: ${plan.sources.length}`)
}
