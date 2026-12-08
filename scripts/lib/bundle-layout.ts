import fs from 'node:fs'
import path from 'node:path'

/** Source layouts only. Installed caches intentionally keep their existing roles/ path. */
export const BUNDLE_SOURCE_DIRECTORIES = ['bundles', 'roles'] as const
export type BundleLayout = typeof BUNDLE_SOURCE_DIRECTORIES[number]

/** A present new layout owns the name, including malformed entries; never hide it with an old copy. */
export function selectBundleLayout(repoRoot: string, role: string): BundleLayout {
  for (const directory of BUNDLE_SOURCE_DIRECTORIES) {
    if ([path.join(repoRoot, directory, role), path.join(repoRoot, 'dist', directory, role)]
      .some(candidate => fs.lstatSync(candidate, { throwIfNoEntry: false }) !== undefined)) {
      return directory
    }
  }
  return 'bundles'
}

export function bundleRootFromManifestPath(manifestPath: string): string {
  const resolved = path.resolve(manifestPath)
  return path.basename(resolved).toLowerCase() === 'role.yaml'
    ? path.dirname(resolved)
    : path.dirname(path.dirname(resolved))
}

export function isBundleSourceDirectory(value: string): value is BundleLayout {
  return (BUNDLE_SOURCE_DIRECTORIES as readonly string[]).includes(value)
}
