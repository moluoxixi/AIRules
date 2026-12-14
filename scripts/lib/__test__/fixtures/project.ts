import fs from 'node:fs'
import path from 'node:path'
import { expect, vi } from 'vitest'
import { runProject } from '../../project-install.js'
import * as vendorSync from '../../vendor-sync.js'
import { loadVendorManifest } from '../../vendors.js'

// "homeDir" holds only fixture snapshots of the upstream repositories.
export async function installProjectFixture(homeDir: string, role: string, roleOnly = false) {
  const manifest = await loadVendorManifest(path.resolve('bundles', role, 'role.yaml'))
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
    return { project, skills, servers }
  }
  finally {
    fetch.mockRestore()
  }
}
