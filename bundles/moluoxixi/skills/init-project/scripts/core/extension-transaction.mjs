import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'

// Node resolves links in the module URL, but argv can retain a linked parent.
export function isMainModule(url) {
  const entry = process.argv[1]
  if (!entry || !path.isAbsolute(entry))
    return false
  const file = fileURLToPath(url)
  return entry === file || (fs.existsSync(entry) && fs.realpathSync(entry) === file)
}

export function sha256(content) {
  return createHash('sha256').update(content).digest('hex')
}

export function assertProjectRoot(value) {
  const root = path.resolve(value)
  const stats = fs.lstatSync(root, { throwIfNoEntry: false })
  if (!stats?.isDirectory() || stats.isSymbolicLink())
    throw new Error(`Project root must be a real directory: ${root}`)
  if ([fs.realpathSync(os.homedir()), path.parse(root).root].includes(fs.realpathSync(root)))
    throw new Error('Refusing to initialize the user home directory')
  return root
}

export function safeTarget(projectRoot, relativePath) {
  const normalized = path.posix.normalize(String(relativePath).replace(/\\/gu, '/'))
  if (!normalized || normalized === '.' || normalized === '..' || normalized.startsWith('../') || path.posix.isAbsolute(normalized) || normalized.includes('\0'))
    throw new Error(`Unsafe extension path: ${relativePath}`)
  const target = path.resolve(projectRoot, ...normalized.split('/'))
  const relative = path.relative(projectRoot, target)
  if (!relative || relative === '..' || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative))
    throw new Error(`Extension path escapes the project: ${relativePath}`)

  let current = projectRoot
  for (const segment of normalized.split('/').slice(0, -1)) {
    current = path.join(current, segment)
    const stats = fs.lstatSync(current, { throwIfNoEntry: false })
    if (!stats)
      break
    if (!stats.isDirectory() || stats.isSymbolicLink())
      throw new Error(`Extension path contains an unsafe parent: ${relativePath}`)
  }
  return target
}

export function commitExtension(projectRoot, operations, manifestOperation, directories = [], options = {}) {
  const journal = []
  const createdDirectories = []
  let writes = 0
  try {
    for (const relativePath of directories)
      ensureDirectory(safeTarget(projectRoot, `${relativePath}/.keep-placeholder`), projectRoot, createdDirectories)
    for (const operation of [...operations, manifestOperation]) {
      if (!['created', 'updated', 'removed'].includes(operation.status))
        continue
      if (Number.isInteger(options.failAfter) && writes >= options.failAfter)
        throw new Error('Injected extension transaction failure')
      operation.beforeWrite?.()
      transactionalWrite(operation, projectRoot, createdDirectories, journal)
      writes += 1
    }
  }
  catch (error) {
    const rollbackErrors = rollback(journal, createdDirectories)
    const suffix = rollbackErrors.length > 0 ? `; rollback errors: ${rollbackErrors.join('; ')}` : ''
    throw new Error(`Knowledge extension installation failed and was rolled back: ${String(error)}${suffix}`)
  }
  for (const entry of journal) {
    fs.rmSync(entry.backup, { force: true })
    fs.rmdirSync(entry.directory)
  }
}

function ensureDirectory(target, projectRoot, createdDirectories, privateDirectory = false) {
  const directory = path.dirname(target)
  if (directory === projectRoot || fs.existsSync(directory))
    return
  ensureDirectory(directory, projectRoot, createdDirectories)
  fs.mkdirSync(directory, { mode: privateDirectory ? 0o700 : 0o755 })
  createdDirectories.push(directory)
}

function transactionalWrite(operation, projectRoot, createdDirectories, journal) {
  const { target, current, desired } = operation
  safeTarget(projectRoot, path.relative(projectRoot, target))
  ensureDirectory(target, projectRoot, createdDirectories, operation.privateDirectory)
  const stats = fs.lstatSync(target, { throwIfNoEntry: false })
  if (stats ? !stats.isFile() || !current?.equals(fs.readFileSync(target)) : current !== undefined)
    throw new Error(`Extension target changed during installation: ${target}`)

  // Neither the original nor a partially written replacement is exposed by
  // the transaction. Keep each rename on the destination's filesystem.
  const directory = fs.mkdtempSync(path.join(path.dirname(target), '.airules-write-'))
  const temporary = path.join(directory, 'next')
  const backup = path.join(directory, 'previous')
  const entry = { backup, directory, installed: false, moved: false, target, temporary }
  journal.push(entry)
  if (desired !== undefined) {
    const handle = fs.openSync(temporary, 'wx', 0o600)
    try {
      fs.writeFileSync(handle, desired)
      const mode = stats ? stats.mode & 0o777 : (operation.mode ?? 0o644) & ~process.umask()
      fs.fchmodSync(handle, mode & (operation.private ? 0o600 : operation.restoreMode ?? 0o777))
      fs.fsyncSync(handle)
    }
    finally {
      fs.closeSync(handle)
    }
  }
  if (stats) {
    fs.renameSync(target, backup)
    entry.moved = true
  }
  if (desired !== undefined) {
    fs.renameSync(temporary, target)
    entry.installed = true
  }
}

function rollback(journal, createdDirectories) {
  const errors = []
  for (const entry of [...journal].reverse()) {
    try {
      if (entry.installed)
        fs.rmSync(entry.target, { force: true })
      if (entry.moved)
        fs.renameSync(entry.backup, entry.target)
      fs.rmSync(entry.temporary, { force: true })
      fs.rmdirSync(entry.directory)
    }
    catch (error) {
      errors.push(String(error))
    }
  }
  for (const directory of [...createdDirectories].reverse()) {
    try {
      fs.rmdirSync(directory)
    }
    catch {}
  }
  return errors
}
