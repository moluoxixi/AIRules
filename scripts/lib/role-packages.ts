import fs from 'node:fs'
import path from 'node:path'
import { BUNDLE_SOURCE_DIRECTORIES, selectBundleLayout } from './bundle-layout.js'
import { isPathInside } from './canonical-path.js'
import { requireRoleName } from './role-assets.js'
import { resolveRoleManifestPath } from './roles.js'
import { loadVendorManifest } from './vendors.js'

const semverPattern = /^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/u

interface PackageJson {
  dependencies?: Record<string, string>
  name?: string
  optionalDependencies?: Record<string, string>
  peerDependencies?: Record<string, string>
  private?: boolean
  publishConfig?: {
    access?: string
  }
  scripts?: Record<string, string>
  version?: string
}

export interface ResolvedRolePackage {
  directory: string
  name: string
  packageJson: PackageJson
  relativePath: string
  version: string
}

export interface RolePackageWorkspace {
  packages: ResolvedRolePackage[]
  role: string
  roleRoot: string
  version: string
}

export function npmDistTag(version: string): string {
  if (!semverPattern.test(version))
    throw new Error(`Invalid package semver: ${version}`)
  const prerelease = version.split('-', 2)[1]?.split('.', 1)[0]
  return prerelease && /[A-Za-z]/u.test(prerelease)
    ? prerelease.toLowerCase()
    : prerelease
      ? 'next'
      : 'latest'
}

function comparePrerelease(left: string | undefined, right: string | undefined): number {
  if (left === right)
    return 0
  if (left === undefined)
    return 1
  if (right === undefined)
    return -1
  const leftParts = left.split('.')
  const rightParts = right.split('.')
  for (let index = 0; index < Math.max(leftParts.length, rightParts.length); index += 1) {
    const leftPart = leftParts[index]
    const rightPart = rightParts[index]
    if (leftPart === rightPart)
      continue
    if (leftPart === undefined)
      return -1
    if (rightPart === undefined)
      return 1
    const leftNumeric = /^\d+$/u.test(leftPart)
    const rightNumeric = /^\d+$/u.test(rightPart)
    if (leftNumeric && rightNumeric)
      return Number(leftPart) - Number(rightPart)
    if (leftNumeric !== rightNumeric)
      return leftNumeric ? -1 : 1
    return leftPart.localeCompare(rightPart)
  }
  return 0
}

export function compareSemver(left: string, right: string): number {
  if (!semverPattern.test(left) || !semverPattern.test(right))
    throw new Error(`Cannot compare invalid semver values: ${left}, ${right}`)
  const [leftCore, leftPrerelease] = left.split('+', 1)[0].split('-', 2)
  const [rightCore, rightPrerelease] = right.split('+', 1)[0].split('-', 2)
  const leftNumbers = leftCore.split('.').map(Number)
  const rightNumbers = rightCore.split('.').map(Number)
  for (let index = 0; index < 3; index += 1) {
    if (leftNumbers[index] !== rightNumbers[index])
      return leftNumbers[index] - rightNumbers[index]
  }
  return comparePrerelease(leftPrerelease, rightPrerelease)
}

export function nextPatchVersion(version: string): string {
  if (!semverPattern.test(version))
    throw new Error(`Cannot increment invalid semver: ${version}`)
  const [major, minor, patch] = version.split(/[+-]/u, 1)[0].split('.').map(Number)
  return `${major}.${minor}.${patch + 1}`
}

function readPackageJson(packageJsonPath: string): PackageJson {
  let parsed: unknown
  try {
    parsed = JSON.parse(fs.readFileSync(packageJsonPath, 'utf8'))
  }
  catch (error) {
    throw new Error(`Cannot read role package manifest ${packageJsonPath}: ${String(error)}`)
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
    throw new TypeError(`Role package manifest must contain a JSON object: ${packageJsonPath}`)
  return parsed as PackageJson
}

function validatePublicationOrder(packages: ResolvedRolePackage[]): void {
  const order = new Map(packages.map((rolePackage, index) => [rolePackage.name, index]))
  for (const [index, rolePackage] of packages.entries()) {
    const dependencies = {
      ...rolePackage.packageJson.peerDependencies,
      ...rolePackage.packageJson.optionalDependencies,
      ...rolePackage.packageJson.dependencies,
    }
    for (const dependencyName of Object.keys(dependencies)) {
      const dependencyIndex = order.get(dependencyName)
      if (dependencyIndex !== undefined && dependencyIndex >= index) {
        throw new Error(
          `Role package publication order is invalid: ${dependencyName} must appear before ${rolePackage.name}`,
        )
      }
    }
  }
}

export async function loadRolePackageWorkspace(repoRoot: string, roleValue: unknown): Promise<RolePackageWorkspace> {
  const role = requireRoleName(roleValue)
  const manifestPath = resolveRoleManifestPath(repoRoot, role)
  const roleRoot = roleRootFromManifestPath(manifestPath)
  const rolePath = path.relative(fs.realpathSync(path.resolve(repoRoot)), roleRoot).split(path.sep).join('/')
  const manifest = await loadVendorManifest(manifestPath)
  if (!manifest.packages || manifest.packages.length === 0)
    throw new Error(`AIRules role "${role}" does not declare publishable packages`)

  const packages = manifest.packages.map((config): ResolvedRolePackage => {
    const requestedDirectory = path.resolve(roleRoot, config.path)
    if (!fs.existsSync(requestedDirectory))
      throw new Error(`Role package directory does not exist: ${rolePath}/${config.path}`)
    const directory = fs.realpathSync(requestedDirectory)
    if (!isPathInside(roleRoot, directory))
      throw new Error(`Role package directory escapes ${rolePath}: ${config.path}`)
    const packageJsonPath = path.join(directory, 'package.json')
    if (!fs.existsSync(packageJsonPath) || !fs.statSync(packageJsonPath).isFile())
      throw new Error(`Role package is missing package.json: ${rolePath}/${config.path}`)

    const packageJson = readPackageJson(packageJsonPath)
    if (packageJson.name !== config.name) {
      throw new Error(
        `Role package name mismatch at ${rolePath}/${config.path}: configured ${config.name}, found ${String(packageJson.name)}`,
      )
    }
    if (typeof packageJson.version !== 'string' || !semverPattern.test(packageJson.version))
      throw new Error(`Role package ${config.name} must declare a valid semver version`)
    if (packageJson.private === true)
      throw new Error(`Role package ${config.name} is private and cannot be published`)
    if (packageJson.publishConfig?.access !== 'public')
      throw new Error(`Role package ${config.name} must set publishConfig.access to "public"`)

    return {
      directory,
      name: config.name,
      packageJson,
      relativePath: config.path,
      version: packageJson.version,
    }
  })

  const versions = new Set(packages.map(rolePackage => rolePackage.version))
  if (versions.size !== 1)
    throw new Error(`Role package versions must match: ${packages.map(item => `${item.name}@${item.version}`).join(', ')}`)
  validatePublicationOrder(packages)

  return {
    packages,
    role,
    roleRoot,
    version: packages[0].version,
  }
}

export async function discoverRolePackageWorkspaces(repoRoot: string): Promise<RolePackageWorkspace[]> {
  const root = fs.realpathSync(path.resolve(repoRoot))
  const roleNames = new Set<string>()
  for (const directory of BUNDLE_SOURCE_DIRECTORIES) {
    const sourceRoot = path.join(root, directory)
    if (!fs.existsSync(sourceRoot))
      continue
    for (const entry of fs.readdirSync(sourceRoot, { withFileTypes: true })) {
      if (entry.isDirectory())
        roleNames.add(entry.name)
    }
  }

  const workspaces: RolePackageWorkspace[] = []
  for (const roleName of [...roleNames].sort()) {
    const roleRoot = path.join(root, selectBundleLayout(root, roleName), roleName)
    const hasManifest = [
      path.join(roleRoot, 'role.yaml'),
      path.join(roleRoot, 'constants', 'skills.ts'),
      path.join(roleRoot, 'constants', 'skills.js'),
    ].some(candidate => fs.existsSync(candidate))
    if (!hasManifest)
      continue
    const manifestPath = resolveRoleManifestPath(root, roleName)
    const manifest = await loadVendorManifest(manifestPath)
    if ((manifest.packages?.length ?? 0) > 0)
      workspaces.push(await loadRolePackageWorkspace(repoRoot, roleName))
  }

  const packageOwners = new Map<string, string>()
  for (const workspace of workspaces) {
    for (const rolePackage of workspace.packages) {
      const owner = packageOwners.get(rolePackage.name)
      if (owner) {
        throw new Error(
          `Role package name "${rolePackage.name}" is declared by both "${owner}" and "${workspace.role}"`,
        )
      }
      packageOwners.set(rolePackage.name, workspace.role)
    }
  }
  return workspaces
}

export function affectedRolePackageWorkspaces(
  workspaces: RolePackageWorkspace[],
  changedPaths: string[],
): RolePackageWorkspace[] {
  const normalizedPaths = changedPaths.map(filePath => filePath.replaceAll('\\', '/').replace(/^\.\//u, ''))
  return workspaces.filter((workspace) => {
    const rolePrefixes = BUNDLE_SOURCE_DIRECTORIES.map(directory => `${directory}/${workspace.role}/`)
    const exactPaths = new Set(rolePrefixes.flatMap(rolePrefix => [
      `${rolePrefix}role.yaml`,
      `${rolePrefix}constants/skills.js`,
      `${rolePrefix}constants/skills.ts`,
      `${rolePrefix}package.json`,
      `${rolePrefix}pnpm-lock.yaml`,
      `${rolePrefix}pnpm-workspace.yaml`,
    ]))
    const packagePrefixes = rolePrefixes.flatMap(rolePrefix => workspace.packages.map(
      rolePackage => `${rolePrefix}${rolePackage.relativePath.replaceAll('\\', '/').replace(/\/$/u, '')}/`,
    ))
    return normalizedPaths.some(filePath => exactPaths.has(filePath)
      || packagePrefixes.some(prefix => filePath.startsWith(prefix)))
  })
}

function roleRootFromManifestPath(manifestPath: string): string {
  const resolved = path.resolve(manifestPath)
  return fs.realpathSync(
    path.basename(resolved).toLowerCase() === 'role.yaml'
      ? path.dirname(resolved)
      : path.dirname(path.dirname(resolved)),
  )
}

export function nextWorkspacePatchVersion(
  workspace: RolePackageWorkspace,
  npmViewVersion: (specifier: string) => string | undefined,
): string {
  const latestVersions = workspace.packages
    .map(rolePackage => npmViewVersion(`${rolePackage.name}@latest`))
    .filter((version): version is string => version !== undefined)
  const baseline = latestVersions.reduce<string | undefined>(
    (highest, version) => highest === undefined || compareSemver(highest, version) < 0 ? version : highest,
    undefined,
  )
  let candidate = baseline === undefined ? workspace.version : nextPatchVersion(baseline)
  while (workspace.packages.some(rolePackage => npmViewVersion(`${rolePackage.name}@${candidate}`) !== undefined))
    candidate = nextPatchVersion(candidate)
  return candidate
}

export function writeWorkspaceVersion(workspace: RolePackageWorkspace, version: string): void {
  if (!semverPattern.test(version) || version.includes('-') || version.includes('+'))
    throw new Error(`Role package release version must be stable semver: ${version}`)
  for (const rolePackage of workspace.packages) {
    const packageJsonPath = path.join(rolePackage.directory, 'package.json')
    const packageJson = readPackageJson(packageJsonPath)
    packageJson.version = version
    fs.writeFileSync(packageJsonPath, `${JSON.stringify(packageJson, null, 2)}\n`)
  }
}
