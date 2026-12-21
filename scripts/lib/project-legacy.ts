import type { ProjectAssets, ProjectManifest } from './project-hosts.js'
import { projectHost, projectTargets } from './project-hosts.js'

interface LegacyReceipt {
  assets: ProjectAssets
  configs: object
  created: string[]
  files: Record<string, string>
  hosts: string[]
  version: string
}

// Early standalone installations duplicated host paths as short aliases,
// and sometimes shipped both a manual command and a skill with the same
// name. Reconstruct only the declared host targets. Never open an alias.
export function normalizeStandalone(state: LegacyReceipt, manifest?: ProjectManifest) {
  const { skills, agents, commands, localSkills } = state.assets
  const legacy = manifest?.scope?.legacyStandalone
  function same(a: string[], b: string[]) {
    return Array.isArray(a) && a.length === b.length && b.every(name => a.includes(name))
  }
  const optional = manifest?.scope?.optionalSkills ?? []
  if (!Array.isArray(skills) || !Array.isArray(commands) || !Array.isArray(agents)
    || !Array.isArray(localSkills) || localSkills.length || Object.keys(state.configs).length || state.created.length
    || Object.keys(state.assets).some(key => !['skills', 'agents', 'commands', 'localSkills'].includes(key))
    || (manifest && (!legacy || state.version !== legacy.version
      || (!same(skills, legacy.skills) && !same(skills, [...legacy.skills, ...optional]))
      || !same(agents, manifest.project.agents) || !same(commands, manifest.project.commands)))) {
    throw new Error('Unexpected legacy standalone receipt. Restore the corresponding distribution.')
  }
  const duplicate = skills.filter(name => commands.includes(name))
  const extra: string[] = []
  const real: Record<string, string> = {}
  const aliases: Record<string, string> = {}
  for (const [key, digest] of Object.entries(state.files)) {
    if (!key.startsWith('.'))
      continue
    real[key] = digest
    if (key.startsWith('.agents/') || key.startsWith('.claude/'))
      aliases[key.slice('.agents/'.length)] = digest
  }
  if (!Object.keys(aliases).length || Object.keys(state.files).length !== Object.keys(real).length + Object.keys(aliases).length
    || Object.entries(aliases).some(([key, value]) => state.files[key] !== value)) {
    throw new Error('Legacy standalone path aliases do not match the recorded files')
  }
  for (const id of state.hosts) {
    const host = projectHost(id)
    if (host.command.format !== 'skill')
      extra.push(...projectTargets(host, { skills: duplicate, commands: [], agents: [], resources: [] }))
  }
  state.files = real
  state.assets = { skills: skills.filter(name => !commands.includes(name)), agents, commands, resources: [] }
  return extra
}
