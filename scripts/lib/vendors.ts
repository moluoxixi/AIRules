import type { CapabilityName } from './types/capabilities.js'
import type {
  CommonSource,
  Memory,
  RolePackageConfig,
  SetupCommand,
  SkillDef,
  Vendor,
  VendorLink,
  VendorManifest,
  VendorProjection,
  VendorRepo,
} from './types/manifest.js'
import type { RoleContractData } from './types/roles.js'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL, URL } from 'node:url'
import { parse } from 'yaml'
import { isBundleSourceDirectory } from './bundle-layout.js'
import { CAPABILITY_NAMES, capabilityRegistry, composeCapabilities, resolveCapabilityRoot } from './capabilities.js'
import { HOST_IDS } from './hosts.js'
import { setupIdentity } from './mcp-catalog.js'
import { requireRoleName } from './role-assets.js'
import { optionalSetupScripts, readRoleContract, requiredSkillFiles } from './role-contract.js'
import { requireRoleInheritance, resolveRoleInheritance } from './roles.js'
import { flattenedSkillName, flattenedVendorSkillTarget } from './skill-projection.js'

const vendorNamePattern = /^[A-Za-z0-9][\w-]*$/u
const npmPackageNamePattern = /^(?:@[a-z0-9][a-z0-9._-]*\/)?[a-z0-9][a-z0-9._-]*$/u
const npmInstallVersionPattern = /^(?:(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?|[a-z][a-z0-9._-]*)$/u
const gitCommitPattern = /^[a-f0-9]{40}$/u
const remoteGitProtocols = new Set(['https:', 'http:', 'ssh:', 'git:', 'git+ssh:'])
const scpStyleRemotePattern = /^[^@\s/:]+@[^@\s/:]+:\S+$/u

export type {
  RolePackageConfig,
  RolePackageInstall,
  SetupCommand,
  SkillConfig,
  SkillDef,
  Vendor,
  VendorLink,
  VendorManifest,
  VendorNode,
  VendorProjection,
  VendorRepo,
  VendorsConfig,
} from './types/manifest.js'

export function normalizePath(value: string): string {
  return value.replace(/\\/g, '/')
}

export function rolePackageSetupCommands(packages: RolePackageConfig[] = []): SetupCommand[] {
  return packages.flatMap((rolePackage) => {
    if (!rolePackage.install)
      return []
    const version = rolePackage.install.version ?? 'latest'
    return [{
      command: 'npm',
      args: ['install', '--global', `${rolePackage.name}@${version}`],
    }]
  })
}

/**
 * 判断是否为有效的 VendorRepo 定义
 */
function isVendorEntry(value: any): boolean {
  return Boolean(
    value
    && typeof value === 'object'
    && typeof value.name === 'string'
    && typeof value.source === 'string',
  )
}

function requireVendorName(value: string): string {
  if (!vendorNamePattern.test(value) || ['__proto__', 'constructor', 'prototype'].includes(value)) {
    throw new Error(`Invalid vendor name "${value}": expected a safe single-path identifier`)
  }
  return value
}

function requireRemoteGitSource(value: string, vendorName: string): string {
  if (scpStyleRemotePattern.test(value)) {
    return value
  }

  try {
    const sourceUrl = new URL(value)
    const authority = value.match(/^[A-Za-z][A-Za-z0-9+.-]*:\/\/([^/?#]*)/u)?.[1]
    if (remoteGitProtocols.has(sourceUrl.protocol) && authority && sourceUrl.hostname) {
      return value
    }
  }
  catch {
    // Fall through to the manifest boundary error below.
  }

  throw new Error(`Vendor "${vendorName}" source must be a remote Git URL: ${value}`)
}

function requireGitRevision(value: unknown, vendorName: string): string | undefined {
  if (value === undefined) {
    return undefined
  }
  if (typeof value !== 'string' || !gitCommitPattern.test(value)) {
    throw new Error(`Vendor "${vendorName}" revision must be a lowercase 40-character Git commit SHA`)
  }
  return value
}

/**
 * 构造 vendor 侧技能目标路径。
 * 源配置允许多级分类或嵌套源路径，但 vendor/skills 始终以叶子 skill 名称展平。
 * @param outputName 最终的技能目录名
 */
function buildTargetPath(outputName: string): string {
  return flattenedVendorSkillTarget(outputName)
}

/**
 * 构建 skills projection 中单个 skill 的链接计划
 * @param sourceBaseDir 仓库内技能基准目录
 * @param skillDef 字符串简写或带输出名/setup 的 skill 配置
 */
function buildSkillLink(sourceBaseDir: string, skillDef: any): VendorLink {
  if (typeof skillDef === 'string') {
    return {
      kind: 'skill',
      source: path.posix.join(sourceBaseDir, skillDef),
      target: buildTargetPath(skillDef),
    }
  }

  const sourceName = skillDef.name as string
  const outputName = (skillDef.output ?? flattenedSkillName(sourceName)) as string
  return {
    kind: 'skill',
    source: path.posix.join(sourceBaseDir, sourceName),
    target: buildTargetPath(outputName),
    setup: skillDef.setup,
  }
}

/**
 * 构建单个供应商实体的链接计划
 * @param entry 供应商定义实体
 */
function buildLinksForEntry(entry: any): VendorLink[] {
  if (Object.hasOwn(entry, 'sourceMode')) {
    throw new Error(`供应商 "${entry.name}" 禁止声明 sourceMode；所有资产必须来自 Git remote checkout`)
  }

  if (entry.sourceDir || entry.sourceBaseDir || entry.skills) {
    throw new Error(`供应商 "${entry.name}" 必须使用 projections 配置`)
  }

  if (!Array.isArray(entry.projections)) {
    throw new TypeError(`供应商 "${entry.name}" 必须使用 projections 配置`)
  }

  if (entry.projections.length === 0 && (!entry.setup || entry.setup.length === 0)) {
    throw new Error(`供应商 "${entry.name}" 至少需要 projections 或 setup`)
  }

  return entry.projections.flatMap((projection: any) => {
    if (projection.kind === 'namespace') {
      return [{
        kind: 'namespace-dir',
        source: projection.sourceDir,
        target: buildTargetPath(projection.output),
        setup: projection.setup,
      }]
    }

    if (projection.kind === 'skills') {
      return projection.skills.map((skillDef: any) =>
        buildSkillLink(projection.sourceBaseDir, skillDef),
      )
    }

    if (projection.kind === 'commands') {
      return [{
        kind: 'commands-dir',
        source: projection.sourceDir,
        target: 'vendor/commands',
      }]
    }

    if (projection.kind === 'role-assets') {
      return [{
        kind: 'role-assets-dir',
        source: projection.sourceDir,
        target: 'vendor',
      }]
    }

    if (projection.kind === 'mcp') {
      return [{
        kind: 'mcp-file',
        source: projection.sourceFile,
        target: path.posix.join('vendor', projection.output),
      }]
    }

    throw new Error(`供应商 "${entry.name}" 存在未知 projection 类型: ${projection.kind}`)
  })
}

/**
 * 合并供应商定义到全局清单
 */
function mergeVendor(vendors: Record<string, Vendor>, vendorName: string, entry: any) {
  if (entry.local === true) {
    throw new Error('暂不支持本地供应商实体 (Local vendor entries)')
  }

  const safeVendorName = requireVendorName(vendorName)
  const remoteSource = requireRemoteGitSource(entry.source, safeVendorName)
  const revision = requireGitRevision(entry.revision, safeVendorName)
  const cloneDir = path.posix.join('vendor', 'repos', safeVendorName)
  const links = buildLinksForEntry(entry)
  const caseAlias = Object.keys(vendors).find(name => name.toLowerCase() === safeVendorName.toLowerCase() && name !== safeVendorName)
  if (caseAlias)
    throw new Error(`Vendor names differ only by case: ${caseAlias}, ${safeVendorName}`)

  if (!vendors[safeVendorName]) {
    vendors[safeVendorName] = {
      repo: remoteSource,
      revision,
      cloneDir,
      setup: entry.setup,
      links,
    }
    return
  }

  const existing = vendors[safeVendorName]
  if (
    existing.repo !== remoteSource
    || existing.revision !== revision
    || existing.cloneDir !== cloneDir
    || setupIdentity(existing.setup) !== setupIdentity(entry.setup)
  ) {
    throw new Error(`供应商 "${safeVendorName}" 在不同模块中的定义不一致`)
  }

  for (const link of links) {
    if (!existing.links.some(previous => previous.kind === link.kind && previous.source === link.source
      && previous.target === link.target && setupIdentity(previous.setup) === setupIdentity(link.setup))) {
      existing.links.push(link)
    }
  }
}

/**
 * 递归遍历供应商定义树，支持混合数组和对象结构
 * @param node 当前处理的节点 (VendorRepo | Record | Array)
 * @param namespaceParts 当前递归深度对应的分类路径
 * @param vendors 全局积累的供应商对象映射
 */
export function walkVendorTree(node: any, namespaceParts: string[], vendors: Record<string, Vendor>) {
  if (!node)
    return

  if (Array.isArray(node)) {
    for (const entry of node) {
      if (isVendorEntry(entry)) {
        mergeVendor(vendors, entry.name, entry)
      }
      else if (entry && typeof entry === 'object') {
        // 如果数组元素是普通对象，则视为分类节点（例如 { "frontend": [...] }）
        for (const [key, value] of Object.entries(entry)) {
          walkVendorTree(value, [...namespaceParts, key], vendors)
        }
      }
      else {
        throw new Error(`在分类 "${namespaceParts.join('/') || '根目录'}" 下发现无效的供应商节点定义`)
      }
    }
  }
  else if (typeof node === 'object') {
    // 处理直接传入的对象结构（用于递归或旧版兼容）
    for (const [key, value] of Object.entries(node)) {
      walkVendorTree(value, [...namespaceParts, key], vendors)
    }
  }
}

export function commonSources(): Record<Memory, CommonSource> {
  const root = resolveCapabilityRoot()
  function read(name: string) {
    return parse(fs.readFileSync(path.join(root, '../common', `${name}.yaml`), 'utf8'), { maxAliasCount: 0 })
  }
  const { version, source } = read('manifest')
  const { tools } = read('tools')
  const { base, testing } = read('skills')
  const development = read('development')
  const memory = read('memory')
  if (memory.default !== 'hindsight' || !/^\d+\.\d+\.\d+$/u.test(version) || !Array.isArray(tools))
    throw new Error('Invalid Common manifest')
  function select(service: Memory): CommonSource {
    const groups = { base, testing, development: development.skills, memory: memory.services[service] }
    const selected = [...tools, service]
    const capabilities = ['common', ...development.capabilities, ...selected]
    const vendors: Record<string, Vendor> = {}
    walkVendorTree(composeCapabilities(capabilities, {
      roleVendor: { name: 'airules-common', source, projections: [] },
    }), [], vendors)
    const revisions = Object.fromEntries(Object.entries(vendors).map(([id, vendor]) => {
      if (id !== 'airules-common' && !vendor.revision)
        throw new Error(`Common requires a pinned revision: ${id}`)
      return [id, vendor.revision ?? version]
    }))
    const definitions = Object.fromEntries(selected.map((id) => {
      const file = path.join(root, id, 'capability.yaml')
      const { tool } = parse(fs.readFileSync(file, 'utf8'), { maxAliasCount: 0 })
      if (!tool?.source || !tool.version || !(tool.command || tool.url))
        throw new Error(`Missing Common tool declaration: ${id}`)
      return [id, tool]
    }))
    return { spec: { version, memory: service, groups, tools: definitions, revisions }, vendors }
  }
  return { 'hindsight': select('hindsight'), 'basic-memory': select('basic-memory') }
}

export async function loadVendorManifest(manifestPath: string): Promise<VendorManifest> {
  const resolvedManifestPath = path.resolve(manifestPath)
  const roleContract = tryLoadRoleContract(manifestPath)
  const isRoleYaml = path.basename(resolvedManifestPath).toLowerCase() === 'role.yaml'
  const isV2 = roleContract?.schemaVersion === 2
  const module = isRoleYaml || isV2 ? {} : await import(pathToFileURL(resolvedManifestPath).href)
  if (!roleContract)
    requireRoleInheritance(module.extendsRoles ?? module.default?.extendsRoles ?? [], `Vendor manifest "${manifestPath}" field "extends_roles"`)
  const capabilityContract = roleContract ? await requireRoleCapabilityContract(roleContract) : undefined
  const roleVendor = isV2 ? roleContract.roleVendor : roleContract?.roleVendor ?? module.roleVendor ?? module.default?.roleVendor
  if (roleContract?.schemaVersion === 2 && capabilityContract!.capabilities.length > 0 && roleVendor === undefined)
    throw new Error(`Role contract "${manifestPath}" installation.role_vendor is required to install provided capabilities`)
  const vendorTree = roleVendor === undefined
    ? (isRoleYaml || isV2 ? {} : module.vendors ?? module.default?.vendors ?? module.default)
    : await composeRoleVendorTree(manifestPath, roleVendor, roleContract, capabilityContract)
  if (!vendorTree || typeof vendorTree !== 'object')
    throw new Error(`Vendor manifest "${manifestPath}" must export a "vendors" object or a "roleVendor" definition`)
  const vendors: Record<string, Vendor> = {}
  walkVendorTree(vendorTree, [], vendors)
  const hosts = normalizeRoleHosts(isV2 ? roleContract.hosts : roleContract?.hosts ?? module.hosts ?? module.default?.hosts, manifestPath)
  const packages = normalizeRolePackages(isV2 ? roleContract.packages : roleContract?.packages ?? module.packages ?? module.default?.packages, manifestPath)
  const files = roleContract && requiredSkillFiles(roleContract)
  const optionalSetup = roleContract && optionalSetupScripts(roleContract, files)
  const project = roleContract?.project
  const common = project?.common ? commonSources() : undefined
  const extras = (roleContract?.distribution as { optional_skills?: unknown } | undefined)?.optional_skills
  if (common && extras !== undefined && (!Array.isArray(extras) || !extras.length || new Set(extras).size !== extras.length))
    throw new Error('Invalid optional_skills')
  const optionalSkills = common && Array.isArray(extras) ? extras.map(requireRoleName) : undefined
  const shareable = CAPABILITY_NAMES.filter(name => name.includes('/')
    && capabilityContract?.capabilities.some(id => name === id || name.startsWith(`${id}/`)))
    .map(name => name.split('/')[1])
    .sort()
  if (project?.orchestration) {
    const { skills, external } = project.orchestration
    const shared = common?.hindsight.spec.groups.development ?? []
    if (!files || skills.some(name => !Object.hasOwn(files, name))
      || external.some(name => !Object.hasOwn(files, name) && !shared.includes(name))) {
      throw new Error('Project orchestration must reference skills declared in required_skill_files')
    }
  }
  if (project && (!hosts?.length || packages.some(item => item.install) || optionalSetup
    || project.commands.some(name => files && Object.hasOwn(files, name))
    || Object.values(vendors).some(vendor => vendor.setup?.length || vendor.links.some(link => link.setup?.length)))) {
    throw new Error('Invalid project installation: check hosts, conflicting commands, global package or setup actions')
  }
  return {
    ...(project ? { project } : {}),
    ...(common ? { common, shareable, optionalSkills } : {}),
    ...(hosts === undefined ? {} : { hosts }),
    ...(files === undefined ? {} : { requiredSkillFiles: files }),
    ...(optionalSetup === undefined ? {} : { optionalSetup }),
    packages,
    version: 1,
    vendors,
    ...(capabilityContract === undefined
      ? {}
      : {
          origins: capabilityVendorOrigins(vendors, capabilityContract.origins, roleVendor, path.basename(path.dirname(roleContract!.path))),
        }),
  }
}

function capabilityVendorOrigins(vendors: Record<string, Vendor>, capabilities: Record<string, string>, roleVendor: unknown, role: string): NonNullable<VendorManifest['origins']> {
  const origins: NonNullable<VendorManifest['origins']> = {}
  const roleName = isVendorEntry(roleVendor) ? (roleVendor as VendorRepo).name : undefined
  for (const [name, vendor] of Object.entries(vendors)) {
    const links = vendor.links.map(() => [] as string[])
    for (const [capability, origin] of Object.entries(capabilities)) {
      const definition = capabilityRegistry[capability]!
      const projections = [
        ...(name === roleName ? definition.roleProjections ?? [] : []),
        ...(definition.vendors?.filter(candidate => candidate.name === name).flatMap(candidate => candidate.projections) ?? []),
      ]
      for (const projection of projections) {
        for (const candidate of buildLinksForEntry({ name, projections: [projection] })) {
          vendor.links.forEach((link, index) => {
            if (link.kind === candidate.kind && link.source === candidate.source && link.target === candidate.target)
              links[index]!.push(origin)
          })
        }
      }
    }
    const fallback = `${role} [installation]`
    origins[name] = {
      vendor: [...new Set(links.flat().length === 0 ? [fallback] : links.flat())],
      links: links.map(values => values.length === 0 ? [fallback] : [...new Set(values)]),
    }
  }
  return origins
}

/**
 * 定位清单对应的 role.yaml 角色契约。
 * 源码与 checkout 布局下契约位于清单的角色根目录；
 * dist/bundles 或兼容 dist/roles 布局回查同布局的包根 role.yaml。
 */
function resolveRoleContractPath(manifestPath: string): string {
  const resolvedManifest = path.resolve(manifestPath)
  if (path.basename(resolvedManifest).toLowerCase() === 'role.yaml' && fs.existsSync(resolvedManifest)) {
    return resolvedManifest
  }
  const roleRoot = path.dirname(path.dirname(resolvedManifest))
  const sourceContract = path.join(roleRoot, 'role.yaml')
  if (fs.existsSync(sourceContract))
    return sourceContract

  const rolesDir = path.dirname(roleRoot)
  const distRoot = path.dirname(rolesDir)
  if (isBundleSourceDirectory(path.basename(rolesDir)) && path.basename(distRoot) === 'dist') {
    const packagedContract = path.join(path.dirname(distRoot), path.basename(rolesDir), path.basename(roleRoot), 'role.yaml')
    if (fs.existsSync(packagedContract))
      return packagedContract
  }
  throw new Error(`Vendor manifest "${manifestPath}" exports "roleVendor" but its role.yaml contract is missing: ${sourceContract}`)
}

function tryLoadRoleContract(manifestPath: string): RoleContractData | undefined {
  const resolvedManifest = path.resolve(manifestPath)
  let contractPath: string | undefined
  if (path.basename(resolvedManifest).toLowerCase() === 'role.yaml') {
    contractPath = resolvedManifest
  }
  else {
    const roleRoot = path.dirname(path.dirname(resolvedManifest))
    const sourceContract = path.join(roleRoot, 'role.yaml')
    if (fs.existsSync(sourceContract)) {
      contractPath = sourceContract
    }
    else {
      const rolesDir = path.dirname(roleRoot)
      const distRoot = path.dirname(rolesDir)
      if (isBundleSourceDirectory(path.basename(rolesDir)) && path.basename(distRoot) === 'dist') {
        const packagedContract = path.join(path.dirname(distRoot), path.basename(rolesDir), path.basename(roleRoot), 'role.yaml')
        if (fs.existsSync(packagedContract))
          contractPath = packagedContract
      }
    }
  }
  if (contractPath === undefined || !fs.existsSync(contractPath))
    return undefined

  return readRoleContract(contractPath)
}

async function requireRoleCapabilityContract(contract: RoleContractData): Promise<{
  capabilities: CapabilityName[]
  origins: Record<string, string>
}> {
  const roleRoot = path.dirname(contract.path)
  const repoRoot = path.resolve(roleRoot, '..', '..')
  const role = path.basename(roleRoot)
  const lineage = await resolveRoleInheritance(repoRoot, role)
  const capabilities: CapabilityName[] = []
  const origins: Record<string, string> = {}
  for (const entry of lineage) {
    const declared = entry.contract?.capabilities ?? []
    const location = `Role contract "${entry.manifestPath}" (${entry.inheritancePath.join(' → ')})`
    if (!Array.isArray(declared))
      throw new TypeError(`${location} must declare "capabilities" as a list`)
    const localSeen = new Set<string>()
    for (const capability of declared) {
      if (typeof capability !== 'string' || !(CAPABILITY_NAMES as readonly string[]).includes(capability))
        throw new Error(`${location} references unknown capability "${String(capability)}"`)
      if (localSeen.has(capability))
        throw new Error(`${location} declares duplicate capability "${capability}"`)
      localSeen.add(capability)
      if (!Object.hasOwn(origins, capability)) {
        capabilities.push(capability)
        origins[capability] = `${entry.inheritancePath.join(' → ')} [${capability}]`
      }
    }
  }
  return { capabilities, origins }
}

function manifestRecord(value: unknown, location: string): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value))
    throw new TypeError(`${location} must be an object`)
  return value as Record<string, unknown>
}

function manifestString(value: unknown, location: string): string {
  if (typeof value !== 'string' || value.length === 0)
    throw new TypeError(`${location} must be a non-empty string`)
  return value
}

function manifestOptionalString(value: unknown, location: string): string | undefined {
  return value === undefined ? undefined : manifestString(value, location)
}

function manifestField(record: Record<string, unknown>, snake: string, camel: string): unknown {
  return record[snake] ?? record[camel]
}

function normalizeSetupCommands(value: unknown, location: string): SetupCommand[] | undefined {
  if (value === undefined)
    return undefined
  if (!Array.isArray(value))
    throw new TypeError(`${location} must be an array`)

  return value.map((entry, index) => {
    const commandLocation = `${location}[${index}]`
    const record = manifestRecord(entry, commandLocation)
    const command = manifestString(record.command, `${commandLocation}.command`)
    const args = record.args
    if (args !== undefined && (!Array.isArray(args) || args.some(argument => typeof argument !== 'string'))) {
      throw new TypeError(`${commandLocation}.args must be an array of strings`)
    }
    const windowsCommandShim = manifestField(record, 'windows_command_shim', 'windowsCommandShim')
    const skipIfCommandAvailable = manifestField(record, 'skip_if_command_available', 'skipIfCommandAvailable')
    if (windowsCommandShim !== undefined && typeof windowsCommandShim !== 'boolean')
      throw new TypeError(`${commandLocation}.windows_command_shim must be boolean`)
    if (skipIfCommandAvailable !== undefined && typeof skipIfCommandAvailable !== 'string')
      throw new TypeError(`${commandLocation}.skip_if_command_available must be a string`)
    return {
      command,
      ...(args === undefined ? {} : { args: args as string[] }),
      ...(windowsCommandShim === undefined ? {} : { windowsCommandShim }),
      ...(skipIfCommandAvailable === undefined ? {} : { skipIfCommandAvailable }),
    }
  })
}

function normalizeSkillDefinition(value: unknown, location: string): SkillDef {
  if (typeof value === 'string')
    return value
  const record = manifestRecord(value, location)
  const name = manifestString(record.name, `${location}.name`)
  const output = manifestOptionalString(record.output, `${location}.output`)
  const setup = normalizeSetupCommands(record.setup, `${location}.setup`)
  return {
    name,
    ...(output === undefined ? {} : { output }),
    ...(setup === undefined ? {} : { setup }),
  }
}

function normalizeProjectionDefinitions(value: unknown, location: string): VendorProjection[] {
  if (!Array.isArray(value))
    throw new TypeError(`${location} must be an array`)
  return value.map((entry, index) => {
    const projectionLocation = `${location}[${index}]`
    const record = manifestRecord(entry, projectionLocation)
    const kind = manifestString(record.kind, `${projectionLocation}.kind`)
    if (kind === 'namespace') {
      return {
        kind,
        sourceDir: manifestString(manifestField(record, 'source_dir', 'sourceDir'), `${projectionLocation}.source_dir`),
        output: manifestString(record.output, `${projectionLocation}.output`),
        ...(normalizeSetupCommands(record.setup, `${projectionLocation}.setup`) === undefined
          ? {}
          : { setup: normalizeSetupCommands(record.setup, `${projectionLocation}.setup`) }),
      }
    }
    if (kind === 'skills') {
      const skills = record.skills
      if (!Array.isArray(skills))
        throw new TypeError(`${projectionLocation}.skills must be an array`)
      return {
        kind,
        sourceBaseDir: manifestString(manifestField(record, 'source_base_dir', 'sourceBaseDir'), `${projectionLocation}.source_base_dir`),
        skills: skills.map((skill, skillIndex) => normalizeSkillDefinition(skill, `${projectionLocation}.skills[${skillIndex}]`)),
      }
    }
    if (kind === 'role-assets' || kind === 'commands') {
      return {
        kind,
        sourceDir: manifestString(manifestField(record, 'source_dir', 'sourceDir'), `${projectionLocation}.source_dir`),
      }
    }
    if (kind === 'mcp') {
      return {
        kind,
        sourceFile: manifestString(manifestField(record, 'source_file', 'sourceFile'), `${projectionLocation}.source_file`),
        output: manifestString(record.output, `${projectionLocation}.output`),
      }
    }
    throw new Error(`${projectionLocation} has unknown kind "${kind}"`)
  })
}

function normalizeVendorDefinition(value: unknown, manifestPath: string): VendorRepo {
  const location = `Vendor manifest "${manifestPath}" roleVendor`
  const record = manifestRecord(value, location)
  const name = manifestString(record.name, `${location}.name`)
  const source = manifestString(record.source, `${location}.source`)
  const revision = manifestOptionalString(record.revision, `${location}.revision`)
  const setup = normalizeSetupCommands(record.setup, `${location}.setup`)
  const projections = normalizeProjectionDefinitions(record.projections, `${location}.projections`)
  if (projections.length === 0 && (!setup || setup.length === 0))
    throw new Error(`${location} must declare projections or setup`)
  return {
    name,
    source,
    ...(revision === undefined ? {} : { revision }),
    ...(setup === undefined ? {} : { setup }),
    projections,
  }
}

/**
 * 依据 role.yaml 声明的 capabilities，把清单导出的 roleVendor 组合成完整 vendors 列表。
 */
async function composeRoleVendorTree(
  manifestPath: string,
  roleVendor: unknown,
  roleContract?: RoleContractData,
  capabilityContract?: Awaited<ReturnType<typeof requireRoleCapabilityContract>>,
): Promise<VendorRepo[]> {
  if (!isVendorEntry(roleVendor))
    throw new Error(`Vendor manifest "${manifestPath}" export "roleVendor" must be a vendor definition with name and source`)
  const declaration = roleContract ?? tryLoadRoleContract(manifestPath)
  if (!declaration)
    throw new Error(`Vendor manifest "${manifestPath}" exports "roleVendor" but its role.yaml contract is missing: ${resolveRoleContractPath(manifestPath)}`)
  const contract = capabilityContract ?? await requireRoleCapabilityContract(declaration)
  if (contract.capabilities.length === 0 && declaration.schemaVersion === 1)
    throw new Error(`Role contract "${declaration.path}" must declare a non-empty "capabilities" list, directly or through inheritance`)
  return composeCapabilities(contract.capabilities, {
    roleVendor: normalizeVendorDefinition(roleVendor, manifestPath),
    roleVendorPosition: declaration.roleVendorPosition,
    capabilityOrigins: contract.origins,
    roleOrigin: `${path.basename(path.dirname(declaration.path))} [installation]`,
  })
}

function normalizeRolePackages(value: unknown, manifestPath: string): RolePackageConfig[] {
  if (value === undefined)
    return []
  if (!Array.isArray(value))
    throw new TypeError(`Vendor manifest "${manifestPath}" export "packages" must be an array`)

  const packageNames = new Set<string>()
  const packagePaths = new Set<string>()
  return value.map((entry, index) => {
    const location = `Vendor manifest "${manifestPath}" package at index ${index}`
    if (!entry || typeof entry !== 'object' || Array.isArray(entry))
      throw new TypeError(`${location} must be an object`)

    const candidate = entry as Record<string, unknown>
    if (typeof candidate.name !== 'string' || !npmPackageNamePattern.test(candidate.name))
      throw new Error(`${location} has invalid npm package name "${String(candidate.name)}"`)
    if (packageNames.has(candidate.name))
      throw new Error(`Vendor manifest "${manifestPath}" contains duplicate package "${candidate.name}"`)
    packageNames.add(candidate.name)

    if (typeof candidate.path !== 'string' || candidate.path.length === 0)
      throw new Error(`${location} must declare a non-empty relative path`)
    const packagePath = normalizePath(candidate.path)
    const pathParts = packagePath.split('/')
    if (
      path.posix.isAbsolute(packagePath)
      || path.win32.isAbsolute(packagePath)
      || pathParts.some(part => part === '' || part === '.' || part === '..')
    ) {
      throw new Error(`${location} path must stay inside the role directory: ${candidate.path}`)
    }
    if (packagePaths.has(packagePath))
      throw new Error(`Vendor manifest "${manifestPath}" contains duplicate package path "${packagePath}"`)
    packagePaths.add(packagePath)

    if (candidate.install === undefined)
      return { name: candidate.name, path: packagePath }
    if (!candidate.install || typeof candidate.install !== 'object' || Array.isArray(candidate.install))
      throw new TypeError(`${location} install must be an object`)
    const install = candidate.install as Record<string, unknown>
    if (install.kind !== 'npm-global')
      throw new Error(`${location} install.kind must be "npm-global"`)
    if (install.version !== undefined && (typeof install.version !== 'string' || !npmInstallVersionPattern.test(install.version)))
      throw new Error(`${location} install.version must be an exact semver or safe npm dist-tag`)

    return {
      name: candidate.name,
      path: packagePath,
      install: {
        kind: 'npm-global',
        ...(install.version === undefined ? {} : { version: install.version as string }),
      },
    }
  })
}

function normalizeRoleHosts(value: unknown, manifestPath: string): string[] | undefined {
  if (value === undefined)
    return undefined
  if (value === 'all')
    return [...HOST_IDS]
  if (!Array.isArray(value) || !value.every(host => typeof host === 'string'))
    throw new TypeError(`Vendor manifest "${manifestPath}" export "hosts" must be "all" or a string array`)
  const unique = new Set(value)
  if (unique.size !== value.length)
    throw new Error(`Vendor manifest "${manifestPath}" export "hosts" must not contain duplicates`)
  const unknown = value.find(host => !HOST_IDS.includes(host))
  if (unknown)
    throw new Error(`Vendor manifest "${manifestPath}" references unknown host "${unknown}"`)
  return [...value]
}

export function getRepoRoot(fromFileUrl: string): string {
  return path.resolve(fileURLToPath(new URL('../..', fromFileUrl)))
}

export function resolveHomePath(homeDir: string, relativePath: string): string {
  // Preserve caller-provided absolute path style so tests and generated plans stay OS-neutral.
  const pathApi = path.win32.isAbsolute(homeDir)
    ? path.win32
    : path.posix.isAbsolute(homeDir)
      ? path.posix
      : path

  return normalizePath(pathApi.resolve(homeDir, relativePath))
}
