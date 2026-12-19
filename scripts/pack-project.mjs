// Maintainer only. A source checkout supplies the role and shared inputs.
// External sources are fetched into a disposable, revision-checked workspace.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { isPathInside } from './lib/canonical-path.ts'
import { copyProjectInput as copyInput, copyProjectPackages, isExcludedProjectInput, projectHost, projectSources, projectTargets } from './lib/project-hosts.ts'
import { projectServers } from './lib/project-mcp.ts'
import { checkedScript, runtimeBytes } from './lib/project-scripts.ts'
import { requireRoleName } from './lib/role-assets.ts'
import { readRoleContract } from './lib/role-contract.ts'
import { assertProjectionDirectory } from './lib/skill-projection.ts'
import { buildStagingPlan } from './lib/vendor-staging.ts'
import { ensureVendorRepo, verifyVendorRepoRevision } from './lib/vendor-sync.ts'
import { loadVendorManifest } from './lib/vendors.ts'
import { bundleDigest, inputPath, isMainModule } from './project-installer.mjs'

const repo = fileURLToPath(new URL('../', import.meta.url))

function localInputs(root, target, role, vendor, contract) {
  const base = `bundles/${role}`
  const paths = new Set([`${base}/role.yaml`])
  for (const key of ['skills', 'commands', 'mcp']) {
    const relative = `${base}/${contract.assets?.[key] ?? key}`
    if (fs.lstatSync(path.join(root, relative), { throwIfNoEntry: false }))
      paths.add(relative)
  }
  for (const link of vendor.links) {
    if (link.kind !== 'role-assets-dir')
      paths.add(link.source)
  }
  for (const relative of paths) {
    if ((!relative.startsWith('capabilities/') && !relative.startsWith(`${base}/`))
      || /[\\:]/u.test(relative) || relative.split('/').some(part => !part || part === '.' || part === '..' || isExcludedProjectInput(part))) {
      throw new Error(`Invalid local project input: ${relative}`)
    }
    const destination = path.join(target, relative)
    if (!fs.existsSync(destination))
      copyInput(path.join(root, relative), destination)
  }
}

function roleAgentFile(source, name) {
  for (const relative of [`agents/${name}.toml`, `software-engineering/core/agents/${name}.toml`]) {
    const file = path.join(source, relative)
    if (fs.lstatSync(file, { throwIfNoEntry: false })?.isFile())
      return file
  }
  throw new Error(`Missing project role: ${name}`)
}

function copySupplementalSource(dir, source) {
  for (const name of ['software-engineering', 'skills', 'commands', 'scripts']) {
    const input = path.join(source, name)
    if (fs.lstatSync(input, { throwIfNoEntry: false })?.isDirectory())
      copyInput(input, path.join(dir, name))
  }
  const installer = path.join(source, 'install.mjs')
  if (fs.lstatSync(installer, { throwIfNoEntry: false })?.isFile())
    copyInput(installer, path.join(dir, 'install.mjs'))
}

function writeBundle(dir, role, manifest, plan, revisions, source) {
  const { assets } = projectSources(plan, manifest)
  for (const host of manifest.hosts)
    projectTargets(projectHost(host), assets)
  const scope = { resources: assets.resources, servers: Object.keys(projectServers(plan)).sort() }
  const roleDir = path.join(dir, 'role')
  copyInput(path.join(plan.roleSource, 'role.yaml'), path.join(roleDir, 'role.yaml'))
  if (plan.roleMcpPath)
    copyInput(plan.roleMcpPath, path.join(roleDir, 'mcp.json'))
  for (const name of assets.agents) {
    const agent = roleAgentFile(source, name)
    copyInput(agent, path.join(roleDir, 'agents', `${name}.toml`))
  }
  for (const script of manifest.project.requiredScripts ?? []) {
    if (!script.path.endsWith('.mjs'))
      throw new Error(`Standalone installation requires Node scripts: ${script.path}`)
    const bytes = checkedScript(source, script.path, script.sha256)
    fs.mkdirSync(path.join(roleDir, 'scripts'), { recursive: true })
    fs.writeFileSync(path.join(roleDir, script.path), bytes)
  }
  const config = manifest.project.orchestration
  for (const name of config?.external ?? []) {
    const file = `authoring/external/${name}/${config.field.slice(2)}.yaml`
    copyInput(path.join(source, file), path.join(roleDir, file))
  }
  copyProjectPackages(source, path.join(roleDir, 'packages'), manifest)
  copySupplementalSource(dir, source)
  for (const file of ['hosts/hosts.yaml', 'hosts/project.json'])
    copyInput(path.join(repo, file), path.join(dir, file))
  fs.writeFileSync(path.join(dir, 'airules.mjs'), runtimeBytes())
  fs.copyFileSync(new URL('./project-installer.mjs', import.meta.url), path.join(dir, 'airules-install.mjs'))

  // Freeze the exact discovered names even for roles without required_skill_files.
  // No checkout paths, mutable caches or remote resolution instructions travel.
  const { project, hosts, packages, version } = manifest
  const requiredSkillFiles = manifest.requiredSkillFiles ?? Object.fromEntries(assets.skills.map(name => [name, ['SKILL.md']]))
  const data = {
    format: 1,
    role,
    revisions,
    manifest: { version, project, hosts, packages, requiredSkillFiles, scope, vendors: {} },
    roleVendorId: plan.roleVendorId,
    roleMcp: Boolean(plan.roleMcpPath),
    assets: plan.assets.map(({ source, target, ...asset }) => {
      const portable = target.split(path.sep).join('/')
      copyInput(source, inputPath(dir, portable))
      return { ...asset, target: portable }
    }),
  }
  fs.writeFileSync(path.join(dir, 'bundle.json'), `${JSON.stringify(data, null, 2)}\n`)
  fs.writeFileSync(path.join(dir, 'SHA256'), bundleDigest(dir))
}

export async function packProject(root, role, output, mirrors) {
  requireRoleName(role)
  const target = path.join(output, role)
  assertProjectionDirectory(output)
  if (isPathInside(root, output) && !isPathInside(path.join(root, 'artifacts/dist'), output))
    throw new Error('Use artifacts/dist or a directory outside the source tree')
  if (fs.lstatSync(target, { throwIfNoEntry: false }))
    throw new Error(`Choose a fresh output directory. Existing distribution preserved: ${target}`)
  const source = path.join(root, 'bundles', role)
  assertProjectionDirectory(source)
  const file = path.join(source, 'role.yaml')
  if (!fs.lstatSync(file).isFile())
    throw new Error(`Invalid role manifest: ${file}`)
  const contract = readRoleContract(file)
  const manifest = await loadVendorManifest(file)
  if (!manifest.project || contract.roleId !== role || role === 'skills')
    throw new Error(`Invalid project distribution: ${role}`)
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-pack-'))
  try {
    const revisions = {}
    for (const [id, vendor] of Object.entries(manifest.vendors)) {
      if (vendor.links.some(link => link.kind === 'role-assets-dir')) {
        localInputs(root, path.join(scratch, vendor.cloneDir), role, vendor, contract)
        continue
      }
      if (!vendor.revision)
        throw new Error(`Project distribution requires a pinned revision: ${id}`)
      const selected = mirrors ? { ...vendor, repo: path.resolve(mirrors, id) } : vendor
      ensureVendorRepo(scratch, selected)
      verifyVendorRepoRevision(scratch, selected)
      revisions[id] = vendor.revision
    }
    const plan = buildStagingPlan(manifest, scratch, role)
    fs.mkdirSync(output, { recursive: true })
    const dir = fs.mkdtempSync(path.join(output, '.packing-'))
    try {
      writeBundle(dir, role, manifest, plan, revisions, source)
      fs.renameSync(dir, target)
      return target
    }
    finally {
      fs.rmSync(dir, { recursive: true, force: true })
    }
  }
  finally {
    fs.rmSync(scratch, { recursive: true, force: true })
  }
}

async function main() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: { 'out-dir': { type: 'string' }, 'mirrors': { type: 'string' } },
  })
  const output = path.resolve(values['out-dir'] ?? path.join(repo, 'artifacts/dist'))
  const roles = positionals.length
    ? positionals
    : fs.readdirSync(path.join(repo, 'bundles'))
        .filter(role => fs.existsSync(path.join(repo, 'bundles', role, 'role.yaml')))
  for (const role of roles)
    console.log(await packProject(repo, role, output, values.mirrors))
}

if (isMainModule(import.meta.url)) {
  main().catch((error) => {
    console.error(error.message)
    process.exitCode = 1
  })
}
