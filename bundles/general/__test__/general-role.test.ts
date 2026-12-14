import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it } from 'vitest'
import { installProjectFixture } from '../../../scripts/lib/__test__/fixtures/project.js'
import { HOST_IDS } from '../../../scripts/lib/hosts.js'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'

const roleRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const repoRoot = path.resolve(roleRoot, '..', '..')
const manifestPath = path.join(roleRoot, 'role.yaml')
const temporaryRoots: string[] = []

afterEach(() => {
  for (const root of temporaryRoots.splice(0))
    fs.rmSync(root, { recursive: true, force: true })
})

describe('general role', () => {
  it('distributes only shared skills and the memory MCP, including visualization assets', async () => {
    const loaded = await loadVendorManifest(manifestPath)
    expect(loaded.hosts).toEqual(HOST_IDS)
    expect(loaded.packages).toEqual([])
    expect(Object.keys(loaded.vendors)).toEqual(['general-role', 'hindsight-memory'])
    expect(Object.values(loaded.vendors).every(vendor => vendor.setup === undefined)).toBe(true)
    expect(loaded.vendors.mattpocock).toBeUndefined()

    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-general-'))
    temporaryRoots.push(root)
    const homeDir = path.join(root, 'home')
    const repository = path.join(homeDir, 'vendor', 'repos', 'general-role')
    fs.mkdirSync(path.join(repository, 'bundles'), { recursive: true })
    fs.cpSync(roleRoot, path.join(repository, 'bundles', 'general'), { recursive: true })
    fs.mkdirSync(path.join(repository, 'capabilities'), { recursive: true })
    fs.cpSync(path.join(repoRoot, 'capabilities', 'common'), path.join(repository, 'capabilities', 'common'), { recursive: true })
    for (const [vendor, source] of [
      ['hindsight-memory', 'skills/hindsight-docs'],
      ['mattpocock', 'skills/productivity/grilling'],
      ['mattpocock', 'skills/productivity/unselected'],
    ]) {
      const skillRoot = path.join(homeDir, 'vendor', 'repos', vendor, source)
      fs.mkdirSync(skillRoot, { recursive: true })
      fs.writeFileSync(path.join(skillRoot, 'SKILL.md'), `---\nname: ${path.basename(source)}\ndescription: fixture\n---\n`)
    }

    const inventory = await installProjectFixture(homeDir, 'general')

    expect(inventory.skills).toEqual(['create-skill', 'hindsight-docs', 'hindsight-memory', 'spec-organization'])
    expect(fs.existsSync(path.join(inventory.project, '.airules/general.json'))).toBe(true)
    const memoryRoot = path.join(inventory.project, '.agents/skills', 'hindsight-memory')
    for (const asset of ['assets/compose.yaml', 'assets/hindsight.env.example', 'references/visualization.md']) {
      expect(fs.readFileSync(path.join(memoryRoot, asset))).toEqual(
        fs.readFileSync(path.join(repoRoot, 'capabilities', 'common', 'skills', 'hindsight-memory', asset)),
      )
    }
    expect(inventory.servers).toEqual({
      hindsight: { type: 'http', url: 'http://localhost:8888/mcp/' },
    })

    const codex = fs.readFileSync(path.join(inventory.project, '.codex', 'config.toml'), 'utf8')
    expect(codex).toContain('[mcp_servers.hindsight]')
    expect(codex).toContain('url = "http://localhost:8888/mcp/"')
    expect(codex.match(/\[mcp_servers\./gu)).toHaveLength(1)
  })
})
