import type { CommonRecord, PreparedCommon } from './project-common.js'
import type { ProjectAssets, ProjectManifest, projectSources } from './project-hosts.js'
import type { VendorStagingPlan } from './types/vendor-staging.js'
import fs from 'node:fs'
import path from 'node:path'
import { commonSkillPath, validateCommon } from './project-common.js'
import { copyProjectInput } from './project-hosts.js'
import { requireRoleName } from './role-assets.js'

export function layerPath(role: string) {
  return role === 'common' ? '.airules/common' : `.airules/bundles/${requireRoleName(role)}`
}

function sharedPath(name: string) {
  return `.airules/shared/skills/${requireRoleName(name)}`
}

export function layerEntries(role: string, assets: ProjectAssets) {
  if (!assets.layer)
    return []
  return [layerPath(role), ...(assets.sharedSkills ?? []).map(sharedPath)]
}

function write(file: string, data: unknown) {
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, `${JSON.stringify(data, null, 2)}\n`, { flag: 'wx' })
}

// Keep a host-neutral copy. The two native projections can carry different
// invocation policies and must never share writable files with each other.
export function stageLayer(next: string, role: string, manifest: ProjectManifest, plan: VendorStagingPlan, sources: ReturnType<typeof projectSources>) {
  const { assets, roleSource, skills, commands } = sources
  if (!assets.layer)
    return
  const dir = path.join(next, layerPath(role))
  const common = manifest.commonLayer
  const origins: Record<string, unknown> = {}
  for (const { name, source } of skills) {
    const shared = assets.sharedSkills?.includes(name)
    const target = shared ? sharedPath(name) : `${layerPath(role)}/${common ? commonSkillPath(common, name) : `skills/${name}`}`
    copyProjectInput(source, path.join(next, target))
    const asset = plan.assets.find(a => a.kind === 'skill' && path.basename(a.target) === name)!
    const revision = plan.revisions?.[asset.vendorId] ?? manifest.project.version
    origins[name] = { vendor: asset.vendorId, revision, path: target }
  }
  if (common) {
    validateCommon(common, assets.skills)
    for (const [name, tool] of Object.entries(common.tools)) {
      const location = name === common.memory ? 'memory' : 'tools'
      write(path.join(dir, location, requireRoleName(name), 'manifest.json'), { ...tool, check: common.checks[name] })
    }
    write(path.join(dir, 'manifest.json'), common)
    return
  }
  for (const name of assets.agents)
    copyProjectInput(path.join(roleSource, 'agents', `${name}.toml`), path.join(dir, 'agents', `${name}.toml`))
  for (const command of commands) {
    const file = command.source === command.entryFile ? `${command.name}.md` : command.name
    copyProjectInput(command.source, path.join(dir, 'commands', file))
  }
  for (const script of manifest.project.requiredScripts ?? [])
    copyProjectInput(path.join(roleSource, script.path), path.join(dir, script.path))
  write(path.join(dir, 'manifest.json'), {
    role,
    version: manifest.project.version,
    common: assets.layer,
    skills: origins,
    agents: assets.agents,
    commands: assets.commands,
  })
}

export function installedCommonPlan(root: string, spec: CommonRecord): PreparedCommon {
  const assets = Object.values(spec.groups).flat().map(name => ({
    kind: 'skill' as const,
    target: `skills/${name}`,
    source: path.join(root, layerPath('common'), commonSkillPath(spec, name)),
    setup: [],
    vendorId: 'airules-common',
    origin: 'common',
  }))
  return { spec, assets }
}
