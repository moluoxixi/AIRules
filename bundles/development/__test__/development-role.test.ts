import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it } from 'vitest'
import { parseDocument } from 'yaml'
import { installProjectFixture } from '../../../scripts/lib/__test__/fixtures/project.js'
import { roleOverlayOrder } from '../../../scripts/lib/roles.js'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'

const roleRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const repoRoot = path.resolve(roleRoot, '..', '..')
const manifestPath = path.join(roleRoot, 'role.yaml')
const temporaryRoots: string[] = []

afterEach(() => {
  for (const root of temporaryRoots.splice(0))
    fs.rmSync(root, { recursive: true, force: true })
})

describe('independent development bundle', () => {
  it('declares shared skills and MCP directly, without loading a peer bundle', async () => {
    const manifest = await loadVendorManifest(manifestPath)
    const contract = parseDocument(fs.readFileSync(manifestPath, 'utf8')).toJS({ maxAliasCount: 0 })
    expect(contract.provides.capabilities).toEqual(['common', 'coding', 'productivity', 'frontend'])
    await expect(roleOverlayOrder(repoRoot, 'development')).resolves.toEqual(['development'])
    expect(Object.keys(manifest.vendors).sort()).toEqual(['anthropic-skills', 'development-role', 'hindsight-memory', 'mattpocock'])
    expect(manifest.packages).toEqual([])
    expect(manifest.vendors['development-role']?.setup).toBeUndefined()
  })

  it('stages shared development assets without the optional engineering workflow', async () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-development-'))
    temporaryRoots.push(root)
    const homeDir = path.join(root, 'home')
    const repository = path.join(homeDir, 'vendor', 'repos', 'development-role')
    fs.mkdirSync(path.join(repository, 'bundles'), { recursive: true })
    fs.cpSync(roleRoot, path.join(repository, 'bundles', 'development'), { recursive: true })
    for (const capability of ['common', 'coding', 'frontend']) {
      const checkoutRoot = path.join(repository, 'capabilities', capability)
      fs.mkdirSync(path.dirname(checkoutRoot), { recursive: true })
      fs.cpSync(path.join(repoRoot, 'capabilities', capability), checkoutRoot, { recursive: true })
    }
    for (const [vendor, source] of [
      ['hindsight-memory', 'skills/hindsight-docs'],
      ['mattpocock', 'skills/engineering/tdd'],
      ['mattpocock', 'skills/productivity/grilling'],
      ['mattpocock', 'skills/productivity/handoff'],
      ['anthropic-skills', 'skills/frontend-design'],
    ]) {
      const skillRoot = path.join(homeDir, 'vendor', 'repos', vendor, source)
      fs.mkdirSync(skillRoot, { recursive: true })
      fs.writeFileSync(path.join(skillRoot, 'SKILL.md'), `---\nname: ${path.basename(source)}\ndescription: fixture\n---\n`)
    }

    const inventory = await installProjectFixture(homeDir, 'development')

    expect(inventory.skills).toEqual([
      'create-skill',
      'frontend-design',
      'grilling',
      'handoff',
      'hindsight-docs',
      'hindsight-memory',
      'spec-organization',
    ])
    expect(fs.existsSync(path.join(inventory.project, '.airules/development.json'))).toBe(true)
    expect(Object.keys(inventory.servers ?? {}).sort()).toEqual([
      'codegraph',
      'context7',
      'hindsight',
      'playwright',
      'sequential-thinking',
    ])
  })
})
