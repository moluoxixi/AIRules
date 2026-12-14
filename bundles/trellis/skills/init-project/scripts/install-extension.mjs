#!/usr/bin/env node

import { Buffer } from 'node:buffer'
import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { assertProjectRoot, commitExtension, safeTarget } from './core/extension-transaction.mjs'

const SKILL_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const ASSET_ROOT = path.join(SKILL_ROOT, 'assets', 'project-extension')
const MANIFEST_PATH = '.trellis/airules-init-manifest.json'
const GENERATOR_VERSION = '1.0.0'
const BLOCK_START = '<!-- AIRULES:TRELLIS-EXTENSION:START -->'
const BLOCK_END = '<!-- AIRULES:TRELLIS-EXTENSION:END -->'
const HOOK_MARKER = '--airules-trellis-knowledge-hook'

const installedLayout = path.join(SKILL_ROOT, 'scripts/airules-hosts.json')
const sourceLayout = path.resolve(SKILL_ROOT, '../../../../hosts/project.json')
const layouts = JSON.parse(fs.readFileSync(fs.existsSync(installedLayout) ? installedLayout : sourceLayout, 'utf8'))
export const PLATFORM_ORDER = Object.keys(layouts)

export function installExtension({ project, platforms, force = false, dryRun = false, failAfter } = {}) {
  const projectRoot = assertProjectRoot(project ?? process.cwd())
  const selected = normalizePlatforms(platforms ?? [])
  const python = ensurePythonCommand().command
  if (!fs.statSync(path.join(projectRoot, '.trellis'), { throwIfNoEntry: false })?.isDirectory())
    throw new Error('Run the Trellis project initializer before installing the AIRules extension')

  const manifest = readManifest(projectRoot)
  const plan = new Map()
  addStatic(plan, '.trellis/scripts/airules-dashboard.mjs', 'runtime/airules-dashboard.mjs')
  addStatic(plan, '.trellis/scripts/common/knowledge.py', 'runtime/common/knowledge.py')
  addStatic(plan, '.trellis/scripts/knowledge.py', 'runtime/knowledge.py')
  addStatic(plan, '.trellis/scripts/knowledge-hook.py', 'runtime/knowledge-hook.py')
  addStatic(plan, '.trellis/knowledge/.gitignore', 'knowledge/gitignore.txt')
  for (const skillRoot of new Set(selected.map(platform => layouts[platform].skills))) {
    addStatic(plan, `${skillRoot}/trellis-knowledge/SKILL.md`, 'skill/SKILL.md', {
      '{{PYTHON_COMMAND}}': python,
    })
    addStatic(plan, `${skillRoot}/trellis-knowledge/references/organization.md`, 'skill/references/organization.md')
  }
  const instructions = renderAsset('AGENTS.md', { '{{PYTHON_COMMAND}}': python })
  for (const platform of selected)
    addBlock(plan, layouts[platform].instructions, instructions)
  for (const hook of hooksFor(selected, python))
    addJsonHook(plan, hook)

  const result = {
    projectRoot,
    platforms: selected,
    manifest: MANIFEST_PATH,
    dryRun,
    created: [],
    updated: [],
    unchanged: [],
    preserved: [],
    conflicts: [],
  }
  const operations = []
  const nextEntries = { ...manifest.entries }
  for (const [relativePath, item] of [...plan].sort(([left], [right]) => left.localeCompare(right))) {
    const prepared = prepareItem(projectRoot, relativePath, item, manifest.entries[relativePath], force)
    operations.push(prepared.operation)
    result[prepared.operation.status].push(relativePath)
    if (prepared.entry)
      nextEntries[relativePath] = prepared.entry
  }

  prepareKnowledgeData(projectRoot, operations, result, 'index.md')
  prepareKnowledgeData(projectRoot, operations, result, 'relations.json')
  const nextManifest = Buffer.from(`${JSON.stringify({
    schemaVersion: 1,
    generatorVersion: GENERATOR_VERSION,
    platforms: [...new Set([...(manifest.platforms ?? []), ...selected])].sort(),
    entries: Object.fromEntries(Object.entries(nextEntries).sort(([left], [right]) => left.localeCompare(right))),
  }, null, 2)}\n`)
  const manifestTarget = safeTarget(projectRoot, MANIFEST_PATH)
  const manifestExists = fs.existsSync(manifestTarget)
  const currentManifest = manifestExists ? fs.readFileSync(manifestTarget) : undefined
  const manifestStatus = currentManifest?.equals(nextManifest) ? 'unchanged' : manifestExists ? 'updated' : 'created'
  const manifestOperation = { desired: nextManifest, status: manifestStatus, target: manifestTarget }

  if (!dryRun) {
    commitExtension(
      projectRoot,
      operations,
      manifestOperation,
      ['.trellis/knowledge/sources', '.trellis/knowledge/library'],
      { failAfter },
    )
  }
  return result
}

function prepareKnowledgeData(projectRoot, operations, result, name) {
  const relativePath = `.trellis/knowledge/${name}`
  const target = safeTarget(projectRoot, relativePath)
  const stats = fs.lstatSync(target, { throwIfNoEntry: false })
  if (stats && (!stats.isFile() || stats.isSymbolicLink())) {
    result.conflicts.push(relativePath)
    operations.push({ relativePath, status: 'conflicts', target })
    return
  }
  if (stats) {
    result.preserved.push(relativePath)
    operations.push({ relativePath, status: 'preserved', target })
    return
  }
  result.created.push(relativePath)
  operations.push({ desired: readAsset(`knowledge/${name}`), relativePath, status: 'created', target })
}

function prepareItem(projectRoot, relativePath, item, existingEntry, force) {
  const target = safeTarget(projectRoot, relativePath)
  const stats = fs.lstatSync(target, { throwIfNoEntry: false })
  if (stats && (!stats.isFile() || stats.isSymbolicLink()))
    return conflictOperation(relativePath, target)
  const current = stats ? fs.readFileSync(target) : undefined

  if (item.kind === 'file')
    return prepareStatic(relativePath, target, current, item, existingEntry, force)
  if (item.kind === 'block')
    return prepareBlock(relativePath, target, current, item, existingEntry, force)
  return prepareJson(relativePath, target, current, item, existingEntry)
}

function prepareStatic(relativePath, target, current, item, existingEntry, force) {
  if (!current) {
    if (!existingEntry)
      return managedOperation(relativePath, target, current, item.content, item, 'created', createdOwnership(current))
    if (existingEntry.ownership?.type === 'created')
      return managedOperation(relativePath, target, current, item.content, item, 'created', existingEntry.ownership)
    return preservedOperation(relativePath, target)
  }
  if (current.equals(item.content)) {
    if (!existingEntry)
      return preservedOperation(relativePath, target)
    return managedOperation(relativePath, target, current, item.content, item, 'unchanged', existingEntry.ownership)
  }
  if (!existingEntry && !force)
    return conflictOperation(relativePath, target)
  if (existingEntry && sha256(current) !== existingEntry.installedHash && !force)
    return conflictOperation(relativePath, target)
  const ownership = existingEntry?.ownership ?? createdOwnership(current)
  return managedOperation(relativePath, target, current, item.content, item, 'updated', ownership)
}

function prepareBlock(relativePath, target, current, item, existingEntry, force) {
  const source = current?.toString('utf8') ?? ''
  const located = locateBlock(source)
  if (located.malformed)
    return conflictOperation(relativePath, target)
  const desiredBlock = `${BLOCK_START}\n${item.content.toString('utf8').trim()}\n${BLOCK_END}`
  if (located.content && !existingEntry && located.content !== desiredBlock && !force)
    return conflictOperation(relativePath, target)
  if (located.content && existingEntry?.installedBlockHash && sha256(Buffer.from(located.content)) !== existingEntry.installedBlockHash && !force)
    return conflictOperation(relativePath, target)
  const desiredText = located.content
    ? `${source.slice(0, located.start)}${desiredBlock}${source.slice(located.end)}`
    : `${source.trimEnd()}${source.trim() ? '\n\n' : ''}${desiredBlock}\n`
  const desired = Buffer.from(desiredText)
  const status = !current ? 'created' : current.equals(desired) ? 'unchanged' : 'updated'
  const ownership = existingEntry?.ownership ?? createdOwnership(current)
  return {
    operation: { desired, relativePath, status, target },
    entry: {
      kind: 'block',
      installedHash: sha256(desired),
      installedBlockHash: sha256(Buffer.from(desiredBlock)),
      ownership,
      sourceHash: sha256(item.content),
    },
  }
}

function prepareJson(relativePath, target, current, item, existingEntry) {
  let parsed = {}
  if (current) {
    try {
      parsed = JSON.parse(current.toString('utf8'))
    }
    catch {
      return conflictOperation(relativePath, target)
    }
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
      return conflictOperation(relativePath, target)
  }
  const desired = Buffer.from(`${JSON.stringify(upsertJsonHook(parsed, item), null, 2)}\n`)
  const status = !current ? 'created' : current.equals(desired) ? 'unchanged' : 'updated'
  return {
    operation: { desired, relativePath, status, target },
    entry: {
      kind: 'json-hook',
      installedHash: sha256(desired),
      ownership: existingEntry?.ownership ?? createdOwnership(current),
      sourceHash: sha256(Buffer.from(JSON.stringify(item.hook))),
    },
  }
}

function upsertJsonHook(parsed, item) {
  const cloned = structuredClone(parsed)
  let cursor = cloned
  for (const key of item.objectPath.slice(0, -1)) {
    if (!cursor[key] || typeof cursor[key] !== 'object' || Array.isArray(cursor[key]))
      cursor[key] = {}
    cursor = cursor[key]
  }
  const key = item.objectPath.at(-1)
  const existing = Array.isArray(cursor[key]) ? cursor[key] : []
  cursor[key] = [...stripManagedHooks(existing), item.hook]
  return cloned
}

function stripManagedHooks(entries) {
  const output = []
  for (const entry of entries) {
    if (hasHookMarker(entry))
      continue
    if (entry && typeof entry === 'object' && Array.isArray(entry.hooks)) {
      const hooks = entry.hooks.filter(child => !hasHookMarker(child))
      if (hooks.length > 0)
        output.push({ ...entry, hooks })
      else if (!entry.hooks.some(hasHookMarker))
        output.push(entry)
      continue
    }
    output.push(entry)
  }
  return output
}

function hasHookMarker(value) {
  if (!value || typeof value !== 'object')
    return false
  return ['command', 'bash', 'powershell'].some(key => typeof value[key] === 'string' && value[key].includes(HOOK_MARKER))
}

function hooksFor(platforms, python) {
  const command = (platform, event = 'prompt') => `${python} -X utf8 .trellis/scripts/knowledge-hook.py --platform ${platform} --event ${event} ${HOOK_MARKER}`
  const grouped = (platform, event = 'prompt') => ({ hooks: [{ type: 'command', command: command(platform, event), timeout: 15 }] })
  return platforms.map(platform => ({
    platform,
    relativePath: layouts[platform].hooks,
    objectPath: ['hooks', 'UserPromptSubmit'],
    hook: grouped(platform),
  }))
}

function addStatic(plan, relativePath, assetPath, replacements) {
  const content = replacements ? renderAsset(assetPath, replacements) : readAsset(assetPath)
  plan.set(relativePath, { kind: 'file', content })
}

function addBlock(plan, relativePath, content) {
  plan.set(relativePath, { kind: 'block', content })
}

function addJsonHook(plan, hook) {
  plan.set(hook.relativePath, { kind: 'json-hook', ...hook })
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

function managedOperation(relativePath, target, current, desired, item, status, ownership) {
  return {
    operation: { desired, relativePath, status, target },
    entry: {
      kind: item.kind,
      installedHash: sha256(desired),
      ownership,
      sourceHash: sha256(item.content),
    },
  }
}

function conflictOperation(relativePath, target) {
  return { operation: { relativePath, status: 'conflicts', target } }
}

function preservedOperation(relativePath, target) {
  return { operation: { relativePath, status: 'preserved', target } }
}

function createdOwnership(current) {
  if (!current)
    return { type: 'created' }
  return { type: 'modified', originalContent: current.toString('base64'), originalHash: sha256(current) }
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

function readManifest(projectRoot) {
  const target = safeTarget(projectRoot, MANIFEST_PATH)
  if (!fs.existsSync(target))
    return { schemaVersion: 1, entries: {}, platforms: [] }
  let parsed
  try {
    parsed = JSON.parse(fs.readFileSync(target, 'utf8'))
  }
  catch (error) {
    throw new Error(`Cannot read extension manifest: ${error}`)
  }
  if (parsed?.schemaVersion !== 1 || !parsed.entries || typeof parsed.entries !== 'object' || Array.isArray(parsed.entries))
    throw new Error(`Unsupported extension manifest: ${target}`)
  return parsed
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

function sha256(content) {
  return createHash('sha256').update(content).digest('hex')
}

function probeCommand(executable) {
  return spawnSync(executable, ['--version'], { stdio: 'ignore', timeout: 10000, windowsHide: true }).status === 0
}

function parseCli(argv) {
  const options = { platforms: [] }
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index]
    if (arg === '--project')
      options.project = argv[++index]
    else if (arg === '--platform')
      options.platforms.push(argv[++index])
    else if (arg === '--force')
      options.force = true
    else if (arg === '--dry-run')
      options.dryRun = true
    else throw new Error(`Unknown extension option: ${arg}`)
  }
  return options
}

if (path.resolve(process.argv[1] ?? '') === fileURLToPath(import.meta.url)) {
  try {
    const options = parseCli(process.argv.slice(2))
    const python = ensurePythonCommand()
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
