import type { VendorManifest } from '../../types/manifest.js'
import fs from 'node:fs'
import path from 'node:path'
import { expect, vi } from 'vitest'
import { runProject } from '../../project-install.js'
import * as vendorSync from '../../vendor-sync.js'
import { loadVendorManifest } from '../../vendors.js'

export function stageCommonFixture(homeDir: string, manifest: VendorManifest) {
  for (const [id, vendor] of Object.values(manifest.common!).flatMap(source => Object.entries(source.vendors))) {
    if (id === 'airules-common')
      fs.cpSync(path.resolve('common'), path.join(homeDir, vendor.cloneDir, 'common'), { recursive: true })
    for (const link of vendor.links) {
      const target = path.join(homeDir, vendor.cloneDir, link.source)
      if (id === 'airules-common') {
        fs.cpSync(path.resolve(link.source), target, { recursive: true })
        continue
      }
      const name = path.basename(link.source)
      fs.mkdirSync(path.join(target, 'agents'), { recursive: true })
      fs.writeFileSync(path.join(target, 'SKILL.md'), `---\nname: ${name}\ndescription: Test ${name}\n---\n`)
      fs.writeFileSync(path.join(target, 'agents/openai.yaml'), 'interface: {}\n')
    }
  }
}

// "homeDir" holds only fixture snapshots of the upstream repositories.
export async function installProjectFixture(homeDir: string, role: string, roleOnly = false) {
  const manifest = await loadVendorManifest(path.resolve('bundles', role, 'role.yaml'))
  stageCommonFixture(homeDir, manifest)
  const root = path.dirname(homeDir)
  const project = path.join(root, 'project')
  const userHome = path.join(root, 'user')
  const paths = { userHome, moluoHome: path.join(userHome, '.airules'), role }
  const [key, vendor] = Object.entries(manifest.vendors).find(([, item]) => item.links.some(l => l.kind === 'role-assets-dir'))!
  if (roleOnly) {
    manifest.vendors = { [key]: { ...vendor, links: vendor.links.filter(l => l.kind === 'role-assets-dir') } }
  }
  fs.mkdirSync(project, { recursive: true })
  fs.mkdirSync(userHome, { recursive: true })
  const fetch = vi.spyOn(vendorSync, 'ensureVendorRepo').mockImplementation((scratch, repo) => {
    const clone = path.join(scratch, repo.cloneDir)
    fs.cpSync(path.join(homeDir, repo.cloneDir), clone, { recursive: true })
    return clone
  })
  try {
    const hosts = ['codex', 'claude']
    runProject('install', manifest, paths, hosts, project)
    runProject('verify', manifest, paths, hosts, project)
    expect(fs.readdirSync(userHome)).toEqual([])
    const skills = fs.readdirSync(path.join(project, '.agents/skills')).sort()
    expect(fs.readdirSync(path.join(project, '.claude/skills')).sort()).toEqual(skills)
    const config = path.join(project, '.mcp.json')
    const servers = fs.existsSync(config) ? JSON.parse(fs.readFileSync(config, 'utf8')).mcpServers : {}
    const common = Object.values(manifest.common!.hindsight.spec.groups).flat()
    expect(skills).toEqual(expect.arrayContaining(common))
    return { project, skills, servers, common }
  }
  finally {
    fetch.mockRestore()
  }
}
