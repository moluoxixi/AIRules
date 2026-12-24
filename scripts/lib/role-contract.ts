import type { RequiredProjectScript } from './types/manifest.js'
import type { RoleContractData } from './types/roles.js'
import fs from 'node:fs'
import { parseDocument, visit } from 'yaml'
import { requireRoleName } from './role-assets.js'

const installationFields = ['hosts', 'project', 'packages', 'assets', 'distribution', 'entrypoints', 'role_vendor', 'role_vendor_position']
const metadataFields = ['schema_version', 'role_id', 'role_version', 'status', 'canonical_root', 'description', 'extends_roles', 'provides', 'installation']

function requireRecord(value: unknown, location: string): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value))
    throw new TypeError(`${location} must be an object`)
  return value as Record<string, unknown>
}

function requireFields(record: Record<string, unknown>, allowed: string[], location: string): void {
  for (const field of Object.keys(record)) {
    if (!allowed.includes(field))
      throw new Error(`${location} has unsupported field "${field}"`)
  }
}

export function requireRoleInheritance(value: unknown, location: string, schemaVersion: number = 1): string[] {
  if (!Array.isArray(value) || !value.every(role => typeof role === 'string'))
    throw new TypeError(`${location} must be a string array`)
  if (schemaVersion < 2 && value.length > 1)
    throw new Error(`${location} supports at most one parent role (single inheritance); use schema_version: 2 for multiple parents`)
  const seen = new Set<string>()
  for (const role of value) {
    requireRoleName(role)
    const key = role.toLowerCase()
    if (seen.has(key))
      throw new Error(`${location} declares duplicate parent role "${role}"`)
    seen.add(key)
  }
  return [...value]
}

export function requiredSkillFiles(contract: RoleContractData): Record<string, string[]> | undefined {
  const distribution = contract.distribution
  if (!distribution || typeof distribution !== 'object' || !('required_skill_files' in distribution))
    return undefined
  const location = `${contract.path} installation.distribution.required_skill_files`
  const declared = requireRecord(distribution.required_skill_files, location)
  const validPath = (file: unknown): file is string => typeof file === 'string' && !file.includes('\0')
    && !/[\\:]/u.test(file) && file.split('/').every(part => part && part !== '.' && part !== '..')
  return Object.fromEntries(Object.entries(declared).map(([skill, files]) => {
    if (!validPath(skill) || skill.includes('/') || !Array.isArray(files) || !files.length || !files.every(validPath))
      throw new TypeError(`${location} must map skill names to non-empty lists of relative file paths`)
    return [skill, files]
  }))
}

/** Only the selected bootstrap manifest may opt a host into a projected Python entry point. */
export function optionalSetupScripts(contract: RoleContractData, files?: Record<string, string[]>): Record<string, string> | undefined {
  const distribution = contract.distribution
  if (!distribution || typeof distribution !== 'object' || !('optional_setup' in distribution))
    return undefined
  const location = `${contract.path} installation.distribution.optional_setup`
  const scripts = requireRecord(distribution.optional_setup, location)
  return Object.fromEntries(Object.entries(scripts).map(([host, script]) => {
    const [skill, ...parts] = typeof script === 'string' ? script.split('/') : []
    const listed = files?.[skill]
    if (!Array.isArray(contract.hosts) || !contract.hosts.includes(host)
      || typeof script !== 'string' || !script.endsWith('.py')
      || !Array.isArray(listed) || !listed.includes(parts.join('/'))) {
      throw new TypeError(`${location} must map selected hosts to Python scripts in required_skill_files`)
    }
    return [host, script]
  }))
}

function readRequiredScripts(value: unknown, location: string): RequiredProjectScript[] {
  if (!Array.isArray(value) || !value.length)
    throw new TypeError(`${location} must be a non-empty list`)
  const seen = new Set<string>()
  return value.map((item, index) => {
    const key = `${location}[${index}]`
    const script = requireRecord(item, key)
    requireFields(script, ['path', 'sha256', 'retain'], key)
    const { path, sha256, retain } = script
    if (typeof path !== 'string' || !/^scripts\/[a-z][a-z0-9_-]*\.(?:mjs|py)$/u.test(path)
      || path === 'scripts/airules.mjs' || seen.has(path) || (retain !== undefined && typeof retain !== 'boolean')
      || typeof sha256 !== 'string' || !/^[a-f0-9]{64}$/u.test(sha256)) {
      throw new Error(`Invalid required script at ${key}`)
    }
    seen.add(path)
    return { path, sha256, ...(retain ? { retain } : {}) }
  })
}

function readProject(value: unknown, version: unknown, location: string) {
  const project = requireRecord(value, location)
  requireFields(project, ['agents', 'read_only_agents', 'commands', 'required_scripts', 'orchestration', 'common'], location)
  const common = project.common
  if (common !== undefined && (typeof common !== 'string' || !/^[~^]?\d+\.\d+\.\d+$/u.test(common)))
    throw new Error(`${location}.common must declare an exact, caret or tilde Common version`)
  if (typeof version !== 'string' || !version.trim())
    throw new Error(`${location} requires a role_version`)
  function names(key: string, section = project) {
    const list = section[key]
    if (!Array.isArray(list) || new Set(list).size !== list.length)
      throw new Error(`${location}.${key} must be a list of unique names`)
    return list.map(requireRoleName)
  }
  const requiredScripts = project.required_scripts === undefined
    ? undefined
    : readRequiredScripts(project.required_scripts, `${location}.required_scripts`)
  const agents = names('agents')
  const readOnlyAgents = project.read_only_agents === undefined ? undefined : names('read_only_agents')
  if (readOnlyAgents?.some(name => !agents.includes(name)))
    throw new Error(`${location}.read_only_agents must reference declared agents`)
  const base = {
    version,
    ...(common ? { common } : {}),
    agents,
    commands: names('commands'),
    ...(readOnlyAgents ? { readOnlyAgents } : {}),
    ...(requiredScripts ? { requiredScripts } : {}),
  }
  if (project.orchestration === undefined)
    return base
  const config = requireRecord(project.orchestration, `${location}.orchestration`)
  requireFields(config, ['field', 'skills', 'external'], `${location}.orchestration`)
  const field = config.field
  const skills = names('skills', config)
  const external = names('external', config)
  if (typeof field !== 'string' || !/^x-[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/u.test(field)
    || !base.agents.length || !requiredScripts?.some(script => script.retain) || external.some(name => skills.includes(name))) {
    throw new Error(`Invalid ${location}.orchestration`)
  }
  return { ...base, orchestration: { field, skills, external } }
}

export function readRoleContract(contractPath: string): RoleContractData {
  const location = `Role contract "${contractPath}"`
  const document = parseDocument(fs.readFileSync(contractPath, 'utf8'), {
    merge: false,
    prettyErrors: true,
    strict: true,
    uniqueKeys: true,
  })
  if (document.errors.length > 0)
    throw new Error(`${location} is invalid: ${document.errors.map(error => error.message).join('; ')}`)
  visit(document, {
    Alias() {
      throw new Error(`${location} must not use YAML aliases`)
    },
  })
  const record = requireRecord(document.toJS({ maxAliasCount: 0 }), `${location} YAML mapping`)
  const schemaVersion = record.schema_version === undefined ? 1 : record.schema_version
  if (schemaVersion !== 1 && schemaVersion !== 2)
    throw new Error(`${location} schema_version must be 1 or 2`)

  let provides = record
  let installation = record
  if (schemaVersion === 2) {
    requireFields(record, metadataFields, location)
    requireRoleName(record.role_id)
    provides = requireRecord(record.provides, `${location} provides`)
    requireFields(provides, ['capabilities'], `${location} provides`)
    installation = requireRecord(record.installation === undefined ? {} : record.installation, `${location} installation`)
    requireFields(installation, installationFields, `${location} installation`)
    if (!Array.isArray(provides.capabilities))
      throw new TypeError(`${location} provides.capabilities must be a list`)
    if (installation.assets !== undefined) {
      const assets = requireRecord(installation.assets, `${location} installation.assets`)
      for (const [name, root] of Object.entries(assets)) {
        if (typeof root !== 'string' || root.length === 0)
          throw new TypeError(`${location} installation.assets.${name} must be a non-empty relative path`)
        if (/^(?:[\\/]|[A-Za-z]:)/u.test(root) || root.replaceAll('\\', '/').split('/').includes('..'))
          throw new Error(`${location} installation.assets.${name} must stay inside the role`)
      }
    }
  }
  else if (record.provides !== undefined || record.installation !== undefined) {
    throw new Error(`${location} provides/installation require schema_version: 2`)
  }
  const roleVendorPosition = schemaVersion === 2 ? installation.role_vendor_position : installation.role_vendor_position ?? installation.roleVendorPosition
  if (roleVendorPosition !== undefined && roleVendorPosition !== 'before' && roleVendorPosition !== 'after')
    throw new Error(`${location} field "role_vendor_position" must be "before" or "after"`)

  return {
    path: contractPath,
    schemaVersion,
    roleId: record.role_id,
    canonicalRoot: record.canonical_root,
    capabilities: provides.capabilities,
    extendsRoles: requireRoleInheritance(schemaVersion === 2
      ? record.extends_roles === undefined ? [] : record.extends_roles
      : record.extends_roles ?? record.extendsRoles ?? [], `${location} field "extends_roles"`, schemaVersion),
    hosts: installation.hosts,
    ...(schemaVersion === 2 && installation.project !== undefined
      ? { project: readProject(installation.project, record.role_version, `${location} installation.project`) }
      : {}),
    packages: installation.packages,
    assets: installation.assets,
    distribution: installation.distribution,
    entrypoints: installation.entrypoints,
    roleVendor: installation.role_vendor ?? installation.roleVendor,
    roleVendorPosition,
  }
}
