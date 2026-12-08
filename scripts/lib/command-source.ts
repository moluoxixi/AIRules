import fs from 'node:fs'
import path from 'node:path'
import { parseDocument, visit } from 'yaml'
import { isPathInside } from './canonical-path.js'

export interface CommandSource {
  name: string
  source: string
  entryFile: string
}

const commandEntryFile = 'COMMAND.md'
const supportDirectories = new Set(['assets', 'docs', 'examples', 'references', 'resources', 'scripts', 'templates'])

function compareStable(left: string, right: string): number {
  const leftKey = left.toLowerCase()
  const rightKey = right.toLowerCase()
  if (leftKey !== rightKey)
    return leftKey < rightKey ? -1 : 1
  return left === right ? 0 : left < right ? -1 : 1
}

function commandName(entryFile: string): string {
  return path.basename(entryFile) === commandEntryFile
    ? path.basename(path.dirname(entryFile))
    : path.basename(entryFile, path.extname(entryFile))
}

function requireCommandName(name: string, entryFile: string): void {
  if (name.length > 64 || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/u.test(name))
    throw new Error(`Command "${entryFile}" path name "${name}" must use 1-64 lowercase letters or digits separated by single hyphens`)
}

/** Parse optional frontmatter without expanding aliases or changing body bytes. */
export function readCommandSource(entryFile: string): { metadata: Record<string, unknown>, body: string } {
  const name = commandName(entryFile)
  requireCommandName(name, entryFile)
  if (path.basename(entryFile) === commandEntryFile
    && fs.readdirSync(path.dirname(entryFile)).some(entry => entry.toLowerCase() === 'skill.md')) {
    throw new Error(`Command package "${path.dirname(entryFile)}" must not contain the reserved SKILL.md entry`)
  }
  const contents = fs.readFileSync(entryFile, 'utf8')
  const opening = /^\uFEFF?---[\t ]*\r?\n/u.exec(contents)
  if (!opening)
    return { metadata: {}, body: contents }

  const remainder = contents.slice(opening[0].length)
  const closing = /^---[\t ]*(?:\r?\n|$)/mu.exec(remainder)
  if (!closing)
    throw new Error(`Command "${entryFile}" has unterminated YAML frontmatter`)

  const document = parseDocument(remainder.slice(0, closing.index), {
    merge: false,
    prettyErrors: true,
    strict: true,
    uniqueKeys: true,
  })
  if (document.errors.length > 0)
    throw new Error(`Command "${entryFile}" has invalid YAML frontmatter: ${document.errors.map(error => error.message).join('; ')}`)
  visit(document, {
    Alias() {
      throw new Error(`Command "${entryFile}" frontmatter must not use YAML aliases`)
    },
  })
  const value = document.toJS({ maxAliasCount: 0 }) as unknown
  if (value !== null && (typeof value !== 'object' || Array.isArray(value)))
    throw new TypeError(`Command "${entryFile}" frontmatter must be a YAML mapping`)
  const metadata = (value ?? {}) as Record<string, unknown>
  if (metadata.name !== undefined && metadata.name !== name)
    throw new Error(`Command "${entryFile}" frontmatter name must equal its path name "${name}"`)
  if (metadata.description !== undefined && metadata.description !== null && typeof metadata.description !== 'string')
    throw new TypeError(`Command "${entryFile}" frontmatter description must be a string`)

  return { metadata, body: remainder.slice(closing.index + closing[0].length) }
}

/** Find Markdown commands and COMMAND.md packages, flattening only command names. */
export function discoverCommandSources(root: string): CommandSource[] {
  if (!fs.existsSync(root))
    return []
  if (!fs.statSync(root).isDirectory())
    throw new Error(`Command source root must be a directory: ${root}`)

  const rootPath = fs.realpathSync(root)
  const commands: CommandSource[] = []
  const names = new Map<string, string>()
  const ancestors = new Set<string>()
  function add(source: string, entryFile: string): void {
    const name = commandName(entryFile)
    const previous = names.get(name.toLowerCase())
    if (previous !== undefined)
      throw new Error(`Flattened command name collision "${name}": ${previous} conflicts with ${source}`)
    names.set(name.toLowerCase(), source)
    commands.push({ name, source, entryFile })
  }

  function resolveInsideRoot(source: string): string {
    const resolved = fs.realpathSync(source)
    if (!isPathInside(rootPath, resolved))
      throw new Error(`Command source resolves outside its directory: ${source}`)
    return resolved
  }

  function walk(directory: string, isRoot = false): void {
    const resolved = resolveInsideRoot(directory)
    if (ancestors.has(resolved))
      throw new Error(`Command source contains a recursive symlink cycle: ${directory}`)
    ancestors.add(resolved)
    const entryFile = path.join(directory, commandEntryFile)
    if (!isRoot && fs.existsSync(entryFile)) {
      resolveInsideRoot(entryFile)
      if (!fs.statSync(entryFile).isFile())
        throw new Error(`Command package entry must be a file: ${entryFile}`)
      add(directory, entryFile)
    }
    else {
      const entries = fs.readdirSync(directory, { withFileTypes: true }).sort((left, right) => compareStable(left.name, right.name))
      for (const entry of entries) {
        if (entry.name.startsWith('.'))
          continue
        const source = path.join(directory, entry.name)
        resolveInsideRoot(source)
        const stats = entry.isSymbolicLink() ? fs.statSync(source) : entry
        if (stats.isDirectory()) {
          if (!supportDirectories.has(entry.name.toLowerCase()) || fs.existsSync(path.join(source, commandEntryFile)))
            walk(source)
        }
        else if (stats.isFile() && /\.md$/iu.test(entry.name)
          && !/^readme(?:[.-]|$)/iu.test(entry.name) && entry.name !== commandEntryFile && entry.name !== 'SKILL.md') {
          add(source, source)
        }
      }
    }
    ancestors.delete(resolved)
  }

  walk(root, true)
  commands.sort((left, right) => compareStable(left.name, right.name))
  for (const command of commands)
    readCommandSource(command.entryFile)
  return commands
}
