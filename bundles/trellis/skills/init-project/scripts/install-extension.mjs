#!/usr/bin/env node

import { Buffer } from 'node:buffer'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { openBackups } from './core/extension-backups.mjs'
import { assertProjectRoot, commitExtension, safeTarget, sha256 } from './core/extension-transaction.mjs'
import { editHook } from './core/hook-settings.mjs'

const SKILL_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const ASSET_ROOT = path.join(SKILL_ROOT, 'assets', 'project-extension')
const MANIFEST_PATH = '.trellis/airules-init-manifest.json'
const GENERATOR_VERSION = '1.1.0'
const BLOCK_START = '<!-- AIRULES:TRELLIS-EXTENSION:START -->'
const BLOCK_END = '<!-- AIRULES:TRELLIS-EXTENSION:END -->'
const HOOK_MARKER = '--airules-trellis-knowledge-hook'

const installedLayout = path.join(SKILL_ROOT, 'scripts/airules-hosts.json')
const skillContainer = path.resolve(SKILL_ROOT, '../..')
// A distribution keeps inputs/skills and hosts under the same root.
// Never fall back to an unrelated hosts/ above a damaged distribution.
const layoutRoot = path.basename(skillContainer) === 'inputs'
  ? path.dirname(skillContainer)
  : path.basename(path.dirname(skillContainer)) === 'bundles'
    ? path.resolve(skillContainer, '../..')
    : skillContainer
const projected = ['.agents', '.claude'].includes(path.basename(skillContainer))
const candidates = projected ? [installedLayout] : [installedLayout, path.join(layoutRoot, 'hosts/project.json')]
const layout = candidates.find(file => fs.existsSync(file))
if (!layout)
  throw new Error('Missing project host layout for the AIRules knowledge extension')
const layouts = JSON.parse(fs.readFileSync(layout, 'utf8'))
export const PLATFORM_ORDER = Object.keys(layouts)

export function installExtension({ project, platforms, force = false, dryRun = false, uninstall = false, failAfter } = {}) {
  const projectRoot = assertProjectRoot(project ?? process.cwd())
  if (uninstall && (force || platforms?.length))
    throw new Error('Extension uninstall removes all managed hosts. Omit --platform and --force.')
  const selected = uninstall ? PLATFORM_ORDER : normalizePlatforms(platforms ?? [])
  const python = uninstall ? 'python3' : ensurePythonCommand().command
  if (!fs.lstatSync(path.join(projectRoot, '.trellis'), { throwIfNoEntry: false })?.isDirectory())
    throw new Error('Run the Trellis project initializer before installing the AIRules extension')

  const plan = buildPlan(PLATFORM_ORDER, python)
  const { manifest, currentManifest, manifestTarget } = readManifest(projectRoot, plan)
  const backups = openBackups(projectRoot, '.trellis/.airules-init-backups', manifest.entries)
  const result = {
    projectRoot,
    platforms: uninstall ? manifest.platforms : selected,
    manifest: MANIFEST_PATH,
    dryRun,
    created: [],
    updated: [],
    removed: [],
    skipped: [],
    uncheckedHooks: [],
    unchanged: [],
    preserved: [],
    conflicts: [],
  }
  const operations = []
  const nextEntries = { ...manifest.entries }
  const createdDirectories = new Set(manifest.createdDirectories)
  let runtimeReady = true
  // The plan orders runtime files before consumers and hooks. Reverse this
  // order on uninstall so a failed transaction never leaves a dangling hook.
  for (const [relativePath, item] of uninstall ? [...plan].reverse() : plan) {
    const existing = manifest.entries[relativePath]
    if (uninstall ? !existing : item.platform && !selected.includes(item.platform)) {
      if (!runtimeReady && existing && item.kind === 'json-hook')
        result.uncheckedHooks.push(relativePath)
      continue
    }
    const revoke = !runtimeReady && item.kind === 'json-hook'
    if (!uninstall && !runtimeReady && item.platform && !(revoke && existing)) {
      result.skipped.push(relativePath)
      continue
    }

    const target = safeTarget(projectRoot, relativePath)
    const stats = fs.lstatSync(target, { throwIfNoEntry: false })
    const current = stats?.isFile() ? fs.readFileSync(target) : undefined
    const remove = uninstall || revoke
    const prepared = stats && !stats.isFile()
      ? { conflict: true }
      : remove
        ? prepareRemoval(current, item, existing, backups.originals.get(relativePath))
        : prepareItem(current, item, existing, force, backups, relativePath, stats?.mode)

    if (item.runtime && !remove && !(prepared.desired ?? current)?.equals(item.content)) {
      prepared.conflict = true
      runtimeReady = false
    }
    if (prepared.conflict) {
      result.conflicts.push(relativePath)
      continue
    }
    if (remove)
      delete nextEntries[relativePath]
    else if (prepared.entry)
      nextEntries[relativePath] = prepared.entry
    if (prepared.preserved) {
      result.preserved.push(relativePath)
      continue
    }
    const desired = prepared.desired
    // Older backups lack a mode. Never restore their contents with group or
    // other access, even if the installed replacement has been made public.
    const restoring = existing?.ownership.backup && (remove || !prepared.entry?.ownership.backup)
    const restoreMode = restoring ? existing.ownership.originalMode ?? 0o600 : undefined
    const restrict = restoring && process.platform !== 'win32' && (stats.mode & 0o777 & ~restoreMode)
    const status = !desired ? 'removed' : !current ? 'created' : current.equals(desired) && !restrict ? 'unchanged' : 'updated'
    if (status === 'created') {
      for (const directory of parents(relativePath)) {
        if (!fs.existsSync(safeTarget(projectRoot, directory)))
          createdDirectories.add(directory)
      }
    }
    const operation = { current, desired, status, target, restoreMode, mode: item.kind === 'json-hook' ? 0o600 : 0o644 }
    if (!remove && item.kind === 'json-hook')
      operation.beforeWrite = () => checkRuntime(projectRoot, plan)
    operations.push(operation)
    result[status].push(relativePath)
  }

  if (uninstall && result.conflicts.length) {
    // Leave all originals and the receipt available for a safe retry.
    result.updated = []
    result.removed = []
    return result
  }
  if (!uninstall) {
    prepareKnowledgeData(projectRoot, operations, result, 'index.md')
    prepareKnowledgeData(projectRoot, operations, result, 'relations.json')
  }
  const nextManifest = uninstall
    ? undefined
    : Buffer.from(`${JSON.stringify({
        schemaVersion: 1,
        generatorVersion: GENERATOR_VERSION,
        createdDirectories: [...createdDirectories].sort(),
        platforms: [...new Set([...manifest.platforms, ...selected])].sort(),
        entries: Object.fromEntries(Object.entries(nextEntries).sort(([left], [right]) => left.localeCompare(right))),
      }, null, 2)}\n`)
  const privateManifest = currentManifest && (process.platform === 'win32' || !(fs.lstatSync(manifestTarget).mode & 0o177))
  const status = uninstall
    ? currentManifest ? 'removed' : 'unchanged'
    : privateManifest && currentManifest.equals(nextManifest) ? 'unchanged' : currentManifest ? 'updated' : 'created'
  const manifestOperation = { current: currentManifest, desired: nextManifest, status, target: manifestTarget, private: true }
  const { writes, removals, emptyDirectory } = backups.plan(nextEntries)
  if (!dryRun) {
    commitExtension(
      projectRoot,
      [...writes, ...operations, ...removals],
      manifestOperation,
      uninstall ? [] : ['.trellis/knowledge/sources', '.trellis/knowledge/library'],
      { failAfter },
    )
    if (emptyDirectory && !fs.readdirSync(emptyDirectory).length)
      fs.rmdirSync(emptyDirectory)
    if (uninstall) {
      for (const relative of [...createdDirectories].sort().reverse()) {
        const directory = safeTarget(projectRoot, relative)
        if (fs.lstatSync(directory, { throwIfNoEntry: false })?.isDirectory() && !fs.readdirSync(directory).length)
          fs.rmdirSync(directory)
      }
    }
  }
  return result
}

function* parents(relativePath) {
  for (let directory = path.posix.dirname(relativePath); directory !== '.' && directory !== '/'; directory = path.posix.dirname(directory))
    yield directory
}

function checkRuntime(projectRoot, plan) {
  for (const [key, item] of plan) {
    if (!item.runtime)
      continue
    const target = safeTarget(projectRoot, key)
    if (!fs.lstatSync(target, { throwIfNoEntry: false })?.isFile() || !item.content.equals(fs.readFileSync(target)))
      throw new Error(`Knowledge runtime changed before hook registration: ${key}`)
  }
}

function buildPlan(platforms, python) {
  const plan = new Map()
  const file = (key, asset, runtime = false) => plan.set(key, { kind: 'file', content: readAsset(asset), runtime })
  file('.trellis/scripts/common/knowledge.py', 'runtime/common/knowledge.py', true)
  file('.trellis/scripts/knowledge.py', 'runtime/knowledge.py', true)
  file('.trellis/scripts/knowledge-hook.py', 'runtime/knowledge-hook.py', true)
  file('.trellis/scripts/airules-dashboard.mjs', 'runtime/airules-dashboard.mjs')
  file('.trellis/knowledge/.gitignore', 'knowledge/gitignore.txt')
  const replacements = { '{{PYTHON_COMMAND}}': python }
  const instructions = renderAsset('AGENTS.md.tmpl', replacements)
  const skill = renderAsset('skill/SKILL.md.tmpl', replacements)
  const organization = readAsset('skill/references/organization.md')
  for (const platform of platforms) {
    const root = `${layouts[platform].skills}/trellis-knowledge`
    plan.set(`${root}/SKILL.md`, { platform, kind: 'file', content: skill })
    plan.set(`${root}/references/organization.md`, { platform, kind: 'file', content: organization })
    plan.set(layouts[platform].instructions, { platform, kind: 'block', content: instructions })
  }
  for (const hook of hooksFor(platforms, python))
    plan.set(hook.relativePath, { kind: 'json-hook', ...hook })
  return plan
}

function prepareKnowledgeData(projectRoot, operations, result, name) {
  const relativePath = `.trellis/knowledge/${name}`
  const target = safeTarget(projectRoot, relativePath)
  const stats = fs.lstatSync(target, { throwIfNoEntry: false })
  if (stats) {
    result[stats.isFile() ? 'preserved' : 'conflicts'].push(relativePath)
    return
  }
  result.created.push(relativePath)
  operations.push({ desired: readAsset(`knowledge/${name}`), status: 'created', target })
}

function prepareItem(current, item, existing, force, backups, relativePath, mode) {
  let ownership = existing?.ownership ?? { type: current ? 'modified' : 'created' }
  let desired = item.content
  let installedBlockHash
  if (!current && ownership.type !== 'created')
    return item.kind === 'json-hook' && ownership.backup ? { conflict: true } : { preserved: true }
  if (item.kind === 'file') {
    if (current && !existing && current.equals(desired))
      return { preserved: true }
    if (current && !current.equals(desired) && !force && sha256(current) !== existing?.installedHash)
      return { conflict: true }
    if (current && !existing)
      ownership = backups.save(relativePath, current, 'file', mode)
  }
  else if (item.kind === 'block') {
    const source = current?.toString('utf8') ?? ''
    const located = locateBlock(source)
    if (located.malformed || (current && !current.equals(Buffer.from(source))))
      return { conflict: true }
    const block = `${BLOCK_START}\n${item.content.toString('utf8').trim()}\n${BLOCK_END}`
    if (located.content && !existing && located.content === block)
      return { preserved: true }
    if (located.content && !force && sha256(located.content) !== existing?.installedBlockHash)
      return { conflict: true }
    if (located.content && !existing)
      ownership = backups.save(relativePath, Buffer.from(located.content), 'block', mode)
    if (!located.content)
      ownership = { ...ownership, appended: !!source }
    desired = Buffer.from(located.content
      ? `${source.slice(0, located.start)}${block}${source.slice(located.end)}`
      : `${source}${source ? '\n\n' : ''}${block}\n`)
    installedBlockHash = sha256(block)
  }
  else {
    const edited = editHook(current, item, HOOK_MARKER, existing, backups.originals.get(relativePath))
    if (edited.conflict || edited.preserved)
      return edited
    desired = edited.desired
    ownership = edited.migrated ? { type: 'modified', depth: edited.depth } : { ...ownership, depth: edited.depth }
  }
  const entry = {
    kind: item.kind,
    installedHash: sha256(desired),
    installedBlockHash,
    ownership,
    sourceHash: sha256(item.content ?? JSON.stringify(item.hook)),
  }
  return { desired, entry }
}

function prepareRemoval(current, item, entry, original) {
  if (!current)
    return original ? { conflict: true } : { preserved: true }
  const { ownership } = entry
  if (item.kind === 'file')
    return sha256(current) === entry.installedHash ? { desired: original } : { conflict: true }
  if (item.kind === 'json-hook')
    return editHook(current, item, HOOK_MARKER, entry, original, true)

  const source = current.toString('utf8')
  const located = locateBlock(source)
  if (located.malformed || !current.equals(Buffer.from(source)))
    return { conflict: true }
  if (!located.content)
    return original ? { conflict: true } : { preserved: true }
  if (sha256(located.content) !== entry.installedBlockHash)
    return { conflict: true }
  const prior = original?.toString('utf8')
  const priorBlock = original && locateBlock(prior).content
  if (ownership.backup === 'legacy' && !priorBlock) {
    const legacy = `${prior.trimEnd()}${prior.trim() ? '\n\n' : ''}${located.content}\n`
    if (source === legacy)
      return { desired: original }
  }
  let before = source.slice(0, located.start)
  let after = source.slice(located.end)
  if (!priorBlock) {
    if (ownership.appended && before.endsWith('\n\n'))
      before = before.slice(0, -2)
    if (after.startsWith('\n'))
      after = after.slice(1)
  }
  const remaining = before + (priorBlock ?? '') + after
  return { desired: !remaining && ownership.type === 'created' ? undefined : Buffer.from(remaining) }
}

function hooksFor(platforms, python) {
  const script = '.trellis/scripts/knowledge-hook.py'
  const command = (platform, event = 'prompt') => `${python} -X utf8 ${script} --platform ${platform} --event ${event} ${HOOK_MARKER}`
  const grouped = (platform, event = 'prompt') => ({ hooks: [{ type: 'command', command: command(platform, event), timeout: 15 }] })
  return platforms.map(platform => ({
    platform,
    script,
    relativePath: layouts[platform].hooks,
    objectPath: ['hooks', 'UserPromptSubmit'],
    hook: grouped(platform),
  }))
}

function readAsset(relativePath) {
  const normalized = path.posix.normalize(relativePath)
  if (!normalized || normalized === '..' || normalized.startsWith('../') || path.posix.isAbsolute(normalized))
    throw new Error(`Unsafe extension asset: ${relativePath}`)
  const target = path.join(ASSET_ROOT, ...normalized.split('/'))
  const stats = fs.lstatSync(target, { throwIfNoEntry: false })
  if (!stats?.isFile() || stats.isSymbolicLink())
    throw new Error(`Missing extension asset: ${relativePath}`)
  return fs.readFileSync(target)
}

function renderAsset(relativePath, replacements) {
  let content = readAsset(relativePath).toString('utf8')
  for (const [placeholder, value] of Object.entries(replacements))
    content = content.replaceAll(placeholder, value)
  return Buffer.from(content)
}

function locateBlock(source) {
  const start = source.indexOf(BLOCK_START)
  const endMarker = source.indexOf(BLOCK_END)
  if ((start < 0) !== (endMarker < 0) || (start >= 0 && source.includes(BLOCK_START, start + 1)) || (endMarker >= 0 && source.includes(BLOCK_END, endMarker + 1)) || (start >= 0 && endMarker < start))
    return { malformed: true }
  if (start < 0)
    return { malformed: false }
  const end = endMarker + BLOCK_END.length
  return { content: source.slice(start, end), end, malformed: false, start }
}

function readManifest(projectRoot, plan) {
  const manifestTarget = safeTarget(projectRoot, MANIFEST_PATH)
  const stats = fs.lstatSync(manifestTarget, { throwIfNoEntry: false })
  if (!stats)
    return { manifest: { schemaVersion: 1, entries: {}, platforms: [] }, manifestTarget }
  if (!stats.isFile() || stats.nlink !== 1)
    throw new Error(`Unsafe extension manifest: ${manifestTarget}`)
  const currentManifest = fs.readFileSync(manifestTarget)
  let manifest
  try {
    manifest = JSON.parse(currentManifest.toString('utf8'))
  }
  catch {
    throw new Error(`Cannot read extension manifest: ${manifestTarget}`)
  }
  if (manifest?.schemaVersion !== 1 || !manifest.entries || typeof manifest.entries !== 'object' || Array.isArray(manifest.entries)
    || !Array.isArray(manifest.platforms) || manifest.platforms.some(platform => !PLATFORM_ORDER.includes(platform))) {
    throw new Error(`Unsupported extension manifest: ${manifestTarget}`)
  }

  const approvedDirectories = new Set([...plan.keys()].flatMap(key => [...parents(key)]))
  if (manifest.createdDirectories !== undefined
    && (!Array.isArray(manifest.createdDirectories) || manifest.createdDirectories.some(directory => !approvedDirectories.has(directory)))) {
    throw new Error(`Unsafe directory in extension manifest: ${manifestTarget}`)
  }
  const digest = value => typeof value === 'string' && /^[\da-f]{64}$/u.test(value)
  for (const [key, entry] of Object.entries(manifest.entries)) {
    const owner = entry?.ownership
    if (!plan.has(key) || plan.get(key).kind !== entry?.kind || !digest(entry.installedHash) || !digest(entry.sourceHash)
      || (entry.kind === 'block' && !digest(entry.installedBlockHash))
      || !['modified', 'created'].includes(owner?.type)
      || (owner.depth !== undefined && ![0, 1, 2].includes(owner.depth))
      || ('originalContent' in owner && (owner.type !== 'modified' || owner.backup || typeof owner.originalContent !== 'string' || !digest(owner.originalHash)))
      || (owner.backup && (owner.type !== 'modified' || ![entry.kind, 'legacy'].includes(owner.backup)))
      || (owner.backup && !digest(owner.originalHash))
      || (owner.originalMode !== undefined && (!['file', 'block'].includes(owner.backup)
        || !Number.isInteger(owner.originalMode) || owner.originalMode < 0 || owner.originalMode > 0o777))
      || (owner.backup === 'legacy' && !digest(owner.restoreHash))
      || (owner.type === 'modified' && entry.kind === 'file' && !owner.backup && !('originalContent' in owner))) {
      throw new Error(`Unsupported extension manifest entry: ${key}`)
    }
  }
  return { currentManifest, manifest, manifestTarget }
}

export function normalizePlatforms(values) {
  const aliases = { 'claude-code': 'claude' }
  const requested = values.flatMap(value => String(value).split(',')).filter(Boolean)
  const expanded = requested.flatMap(value => value === 'all' ? PLATFORM_ORDER : [aliases[value] ?? value])
  const unique = [...new Set(expanded)]
  if (unique.length === 0)
    throw new Error('At least one platform is required for the knowledge extension')
  for (const platform of unique) {
    if (!PLATFORM_ORDER.includes(platform))
      throw new Error(`Unsupported platform: ${platform}`)
  }
  return PLATFORM_ORDER.filter(platform => unique.includes(platform))
}

function findExecutable(command, env, platform) {
  const entries = (env.PATH ?? '').split(path.delimiter).filter(Boolean)
  const extensions = platform === 'win32' ? (env.PATHEXT ?? '.COM;.EXE;.BAT;.CMD').split(';').filter(Boolean) : ['']
  for (const entry of entries) {
    for (const extension of extensions) {
      const candidate = path.join(entry, `${command}${extension}`)
      const stats = fs.statSync(candidate, { throwIfNoEntry: false })
      if (!stats?.isFile())
        continue
      if (platform !== 'win32') {
        try {
          fs.accessSync(candidate, fs.constants.X_OK)
        }
        catch {
          continue
        }
      }
      return candidate
    }
  }
  return undefined
}

export function ensurePythonCommand({ env = process.env, platform = process.platform } = {}) {
  for (const command of ['python3', 'python']) {
    const executable = findExecutable(command, env, platform)
    if (executable && probeCommand(executable))
      return { command, status: 'available' }
  }
  throw new Error('Neither "python3" nor "python" is available on PATH. Install Python 3 first.')
}

function probeCommand(executable) {
  return spawnSync(executable, ['--version'], { stdio: 'ignore', timeout: 10000, windowsHide: true }).status === 0
}

function parseCli(argv) {
  const options = { platforms: [] }
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index]
    if (arg === '--project' || arg === '--platform') {
      const value = argv[++index]
      if (!value || value.startsWith('--'))
        throw new Error(`${arg} requires a value`)
      if (arg === '--project')
        options.project = value
      else
        options.platforms.push(value)
    }
    else if (arg === '--uninstall') {
      options.uninstall = true
    }
    else if (arg === '--force') {
      options.force = true
    }
    else if (arg === '--dry-run') {
      options.dryRun = true
    }
    else {
      throw new Error(`Unknown extension option: ${arg}`)
    }
  }
  return options
}

if (path.resolve(process.argv[1] ?? '') === fileURLToPath(import.meta.url)) {
  try {
    const options = parseCli(process.argv.slice(2))
    const python = options.uninstall ? undefined : ensurePythonCommand()
    const result = installExtension(options)
    result.python = python
    process.stdout.write(`${JSON.stringify(result, null, 2)}\n`)
    if (result.conflicts.length > 0)
      process.exitCode = 2
  }
  catch (error) {
    process.stderr.write(`Error: ${error instanceof Error ? error.message : String(error)}\n`)
    process.exitCode = 1
  }
}
