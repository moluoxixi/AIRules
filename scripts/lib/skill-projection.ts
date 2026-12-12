import type { ProjectionRollback } from './types/vendor-staging.js'
import { existsSync, lstatSync, mkdirSync, readdirSync, readlinkSync, rmdirSync, statSync } from 'node:fs'
import path from 'node:path'

const SKILL_FILE_NAME = 'SKILL.md'

export interface FlattenedSkillSource {
  name: string
  source: string
}

export interface DiscoverSkillOptions {
  followSymlinks?: boolean
}

const SKIPPABLE_LINK_ERROR_CODES = new Set(['ENOENT', 'ELOOP', 'ENOTDIR'])

function isSkippableLinkError(error: unknown): boolean {
  return SKIPPABLE_LINK_ERROR_CODES.has((error as NodeJS.ErrnoException).code ?? '')
}

function isTraversableDirectory(entry: import('node:fs').Dirent, childDir: string, followSymlinks: boolean): boolean {
  if (entry.isDirectory()) {
    return true
  }

  if (!followSymlinks || !entry.isSymbolicLink()) {
    return false
  }

  try {
    return statSync(childDir).isDirectory()
  }
  catch (error) {
    if (isSkippableLinkError(error)) {
      return false
    }

    throw error
  }
}

/**
 * vendor/skills 是分发边界，只暴露叶子 skill 名称，不继承源仓库分类路径。
 */
export function flattenedSkillName(value: string): string {
  return path.posix.basename(value.replace(/\\/g, '/'))
}

export function flattenedVendorSkillTarget(outputName: string): string {
  return path.posix.join('vendor', 'skills', flattenedSkillName(outputName))
}

/**
 * 递归收集真实 skill 根目录；包含 SKILL.md 的目录即为叶子 skill，内部子目录不再继续展开。
 */
export function discoverSkillDirectories(rootDir: string, options: DiscoverSkillOptions = {}): string[] {
  const skillDirs: string[] = []
  const followSymlinks = options.followSymlinks ?? true

  function visit(currentDir: string) {
    if (existsSync(path.join(currentDir, SKILL_FILE_NAME))) {
      skillDirs.push(currentDir)
      return
    }

    const entries = readdirSync(currentDir, { withFileTypes: true })
      .sort((left, right) => left.name.localeCompare(right.name))

    for (const entry of entries) {
      const childDir = path.join(currentDir, entry.name)
      if (isTraversableDirectory(entry, childDir, followSymlinks)) {
        visit(childDir)
      }
    }
  }

  visit(rootDir)
  return skillDirs.sort((left, right) => left.localeCompare(right))
}

export function collectFlattenedSkillSources(sourceDir: string): FlattenedSkillSource[] {
  const discoveredSources = discoverSkillDirectories(sourceDir)
  const sources = discoveredSources.length > 0
    ? discoveredSources
    : readdirSync(sourceDir)
        .filter(name => name !== '.gitignore')
        .sort((left, right) => left.localeCompare(right))
        .map(name => path.join(sourceDir, name))

  const seenNames = new Map<string, string>()
  return sources.map((source) => {
    const name = flattenedSkillName(path.basename(source))
    const nameKey = name.toLowerCase()
    const previousSource = seenNames.get(nameKey)
    if (previousSource && path.resolve(previousSource) !== path.resolve(source)) {
      throw new Error(`Flattened skill name collision "${name}": ${previousSource} conflicts with ${source}`)
    }

    seenNames.set(nameKey, source)
    return { name, source }
  })
}

/** Compare link text, without following user aliases into a managed source. */
function projectionPath(value: string): string {
  const resolved = path.resolve(value)
  // macOS puts system aliases above ordinary home and temporary directories.
  if (process.platform === 'darwin')
    return resolved.replace(/^\/(var|tmp)(?=\/|$)/u, '/private/$1')
  return process.platform === 'win32' ? path.toNamespacedPath(resolved).toLowerCase() : resolved
}

export function projectionDirectoryConflict(directory: string): string | undefined {
  const absolute = projectionPath(directory)
  let current = path.parse(absolute).root
  for (const segment of absolute.slice(current.length).split(path.sep)) {
    current = path.join(current, segment)
    const stats = lstatSync(current, { throwIfNoEntry: false })
    if (!stats)
      break
    if (!stats.isDirectory())
      return current
  }
}

export function assertProjectionDirectory(directory: string): void {
  const conflict = projectionDirectoryConflict(directory)
  if (conflict)
    throw new Error(`Projection path conflict (symlink or non-directory), preserved: ${conflict}`)
}

export function makeProjectionDirectory(directory: string, rollback?: ProjectionRollback) {
  directory = path.resolve(directory)
  assertProjectionDirectory(directory)
  const created = mkdirSync(directory, { recursive: true })
  if (created) {
    rollback?.push(() => {
      assertProjectionDirectory(directory)
      for (let current = directory; current === created || current.startsWith(`${created}${path.sep}`); current = path.dirname(current)) {
        if (!existsSync(current) || readdirSync(current).length)
          break
        rmdirSync(current)
      }
    })
  }
}

function directSource(link: string): string | undefined {
  if (!lstatSync(link, { throwIfNoEntry: false })?.isSymbolicLink())
    return
  const destination = readlinkSync(link)
  // path.resolve would erase "alias/.." even when alias is a symlink into another tree.
  const parts = destination.split(path.sep).filter(part => part && part !== '.')
  const lastParent = parts.lastIndexOf('..')
  if (lastParent > 0 && parts.slice(0, lastParent).some(part => part !== '..'))
    return
  return projectionPath(path.resolve(path.dirname(link), destination))
}

export function linksDirectlyTo(link: string, source: string): boolean {
  return directSource(link) === projectionPath(source)
}

/** Also recognize the installer's older nested sources, without following aliases under the root. */
export function linksToSkillSource(link: string, roots: string[]): boolean {
  const source = directSource(link)
  if (!source || path.basename(source) !== path.basename(projectionPath(link)))
    return false
  return roots.some((root) => {
    const base = projectionPath(root)
    const relative = path.relative(base, source)
    if (!relative || relative === '..' || path.isAbsolute(relative) || relative.startsWith(`..${path.sep}`)
      || projectionDirectoryConflict(path.dirname(source))) {
      return false
    }
    // The flat destination is reserved by the installer, even for its stale links.
    if (path.dirname(source) === base)
      return true
    // Nested sources are legacy skill roots only. Never take ownership of a
    // resource (even a sample SKILL.md) inside another skill, or an unknown link.
    if (!lstatSync(source, { throwIfNoEntry: false })?.isDirectory()
      || !lstatSync(path.join(source, SKILL_FILE_NAME), { throwIfNoEntry: false })?.isFile()) {
      return false
    }
    for (let parent = path.dirname(source); parent !== base; parent = path.dirname(parent)) {
      if (lstatSync(path.join(parent, SKILL_FILE_NAME), { throwIfNoEntry: false }))
        return false
    }
    return true
  })
}

/** Only the same-name hops written by the installer establish ownership. */
export function managedSkillLink(
  link: string,
  vendorRoot: string,
  sharedRoot?: string,
  retired?: ReadonlySet<string>,
): boolean {
  const name = path.basename(link)
  if (linksToSkillSource(link, [vendorRoot]))
    return true
  if (!sharedRoot)
    return false
  const sharedSkill = path.join(sharedRoot, name)
  return linksDirectlyTo(link, sharedSkill)
    && !projectionDirectoryConflict(sharedRoot)
    && (linksToSkillSource(sharedSkill, [vendorRoot])
      || (retired?.has(name) === true && !lstatSync(sharedSkill, { throwIfNoEntry: false })))
}
