import { Buffer } from 'node:buffer'
import fs from 'node:fs'
import process from 'node:process'
import { safeTarget, sha256 } from './extension-transaction.mjs'

// Ordinary hook and instruction merges are reversible in place. Only forced
// replacements and legacy manifests need a separate copy of original bytes.
export function openBackups(projectRoot, relativeRoot, entries) {
  const originals = new Map()
  const stored = new Map()
  const directory = safeTarget(projectRoot, relativeRoot)
  const filename = key => safeTarget(projectRoot, `${relativeRoot}/${sha256(key)}.bak`)
  const ignore = Buffer.from('*\n')
  const ignorePath = safeTarget(projectRoot, `${relativeRoot}/.gitignore`)

  function readPrivate(target) {
    const stats = fs.lstatSync(target, { throwIfNoEntry: false })
    if (!stats?.isFile() || stats.nlink !== 1 || (process.platform !== 'win32' && (stats.mode & 0o077)))
      throw new Error(`Missing or unsafe extension backup: ${target}`)
    return fs.readFileSync(target)
  }

  for (const [key, entry] of Object.entries(entries)) {
    const owner = entry.ownership
    if ('originalContent' in owner) {
      const original = Buffer.from(owner.originalContent, 'base64')
      originals.set(key, original)
      delete owner.originalContent
      owner.backup = 'legacy'
      owner.restoreHash = entry.installedHash
    }
    else if (owner.backup) {
      const original = readPrivate(filename(key))
      stored.set(key, original)
      originals.set(key, original)
    }
    if (owner.backup && sha256(originals.get(key)) !== owner.originalHash)
      throw new Error(`Extension backup does not match the manifest: ${key}`)
    if (entry.kind === 'json-hook' && owner.depth === undefined) {
      let prior
      try {
        prior = originals.has(key) ? JSON.parse(originals.get(key).toString('utf8')) : {}
      }
      catch {
        throw new Error(`Invalid settings backup: ${key}`)
      }
      if (!prior || typeof prior !== 'object' || Array.isArray(prior))
        throw new Error(`Invalid settings backup: ${key}`)
      owner.depth = !Object.hasOwn(prior, 'hooks') ? 0 : prior.hooks?.UserPromptSubmit === undefined ? 1 : 2
    }
  }

  function save(key, original, backup, mode) {
    originals.set(key, original)
    return { type: 'modified', backup, originalHash: sha256(original), originalMode: mode & 0o777 }
  }

  function plan(nextEntries) {
    const writes = []
    const removals = []
    const operation = (target, current, desired) => ({
      target,
      current,
      desired,
      private: true,
      privateDirectory: true,
      status: desired ? 'created' : 'removed',
    })
    if (stored.size) {
      const stats = fs.lstatSync(directory)
      if ((process.platform !== 'win32' && (stats.mode & 0o077)) || !ignore.equals(readPrivate(ignorePath)))
        throw new Error(`Unsafe extension backup directory: ${directory}`)
    }
    for (const [key, original] of originals) {
      if (nextEntries[key]?.ownership.backup) {
        if (!stored.has(key))
          writes.push(operation(filename(key), undefined, original))
      }
      else if (stored.has(key)) {
        removals.push(operation(filename(key), original))
      }
    }
    if (writes.length && !stored.size) {
      if (fs.lstatSync(directory, { throwIfNoEntry: false }))
        throw new Error(`Extension backup directory already exists: ${directory}`)
      writes.unshift(operation(ignorePath, undefined, ignore))
    }
    const cleanup = removals.length > 0 && stored.size === removals.length && !writes.length && fs.readdirSync(directory).length === stored.size + 1
    if (cleanup)
      removals.push(operation(ignorePath, ignore))
    return { writes, removals, emptyDirectory: cleanup ? directory : undefined }
  }
  return { originals, save, plan }
}
