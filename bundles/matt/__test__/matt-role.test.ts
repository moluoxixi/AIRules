import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it } from 'vitest'
import { parseDocument } from 'yaml'
import { installProjectFixture } from '../../../scripts/lib/__test__/fixtures/project.js'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'

const roleRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const manifestPath = path.join(roleRoot, 'role.yaml')
const temporaryRoots: string[] = []
const mattSkillsSource = 'https://github.com/mattpocock/skills.git'
const mattSkillsRevision = '8b78b531ab965735c5dc74f6f7a219e1e37326df'
const fixtureSkills = [
  'ask-matt',
  'code-review',
  'codebase-design',
  'diagnosing-bugs',
  'domain-modeling',
  'grill-with-docs',
  'implement',
  'improve-codebase-architecture',
  'prototype',
  'research',
  'resolving-merge-conflicts',
  'setup-matt-pocock-skills',
  'tdd',
  'to-spec',
  'to-tickets',
  'triage',
  'wayfinder',
  'wizard',
]

afterEach(() => {
  for (const root of temporaryRoots.splice(0)) {
    fs.rmSync(root, { force: true, recursive: true })
  }
})

describe('matt role', () => {
  it('projects only the eighteen pinned engineering skills alongside Common', async () => {
    const roleContract = parseDocument(fs.readFileSync(manifestPath, 'utf8')).toJS({ maxAliasCount: 0 }) as Record<string, unknown>
    const installation = roleContract.installation as Record<string, unknown>
    expect(roleContract.extends_roles).toEqual([])
    expect(roleContract.provides).toEqual({ capabilities: ['engineering'] })
    expect(installation.hosts).toBe('all')
    expect(installation.role_vendor).toEqual({
      name: 'matt-role',
      source: 'https://github.com/moluoxixi/AIRules.git',
      projections: [
        {
          kind: 'role-assets',
          source_dir: 'bundles/matt',
        },
      ],
    })

    const loaded = await loadVendorManifest(manifestPath)
    // role.yaml 声明 role_vendor_position: after，能力供应商必须排在角色供应商之前。
    expect(Object.keys(loaded.vendors)).toEqual(['mattpocock', 'matt-role'])
    expect(loaded.vendors.mattpocock).toMatchObject({
      repo: mattSkillsSource,
      revision: mattSkillsRevision,
    })
    expect(loaded.vendors.mattpocock.links.map(link => link.source)).toEqual(fixtureSkills.map(name => `skills/engineering/${name}`))
    expect(loaded.shareable).toEqual(['codebase-design', 'tdd'])
    expect(loaded.common!.hindsight.vendors.mattpocock.revision).toBe(mattSkillsRevision)
    expect(loaded.common!['basic-memory'].vendors['hindsight-memory']).toBeUndefined()
    expect(loaded.vendors['matt-role'].links).toEqual([
      { kind: 'role-assets-dir', source: 'bundles/matt', target: 'vendor' },
    ])
  })

  it('ships a canonical remote role contract', () => {
    expect(fs.readdirSync(roleRoot).sort()).toEqual(['README.md', '__test__', 'mcp', 'role.yaml', 'skills'])
    expect(JSON.parse(fs.readFileSync(path.join(roleRoot, 'mcp', 'mcp.json'), 'utf8'))).toEqual({ mcpServers: {} })

    const document = parseDocument(fs.readFileSync(path.join(roleRoot, 'role.yaml'), 'utf8'), {
      merge: false,
      prettyErrors: true,
      strict: true,
      uniqueKeys: true,
    })
    expect(document.errors).toEqual([])
    expect(document.toJS({ maxAliasCount: 0 })).toEqual({
      schema_version: 2,
      role_id: 'matt',
      role_version: '0.2.0',
      status: 'experimental',
      canonical_root: 'bundles/matt',
      description: 'Development role using Matt Pocock\'s skills and shared coding and frontend tools.',
      extends_roles: [],
      provides: {
        capabilities: ['engineering'],
      },
      installation: {
        project: { common: '^1.0.0', agents: [], commands: [] },
        assets: {
          skills: 'skills',
        },
        role_vendor_position: 'after',
        hosts: 'all',
        role_vendor: {
          name: 'matt-role',
          source: 'https://github.com/moluoxixi/AIRules.git',
          projections: [
            {
              kind: 'role-assets',
              source_dir: 'bundles/matt',
            },
          ],
        },
        distribution: {
          bootstrap_manifest: 'role.yaml',
          required_skill_files: Object.fromEntries(fixtureSkills.map(name => [name, ['SKILL.md']])),
          full_role_path_required: true,
          npm_embedded_source: false,
        },
      },
    })
  })

  it('stages the remote skills and canonical role path together', async () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-matt-role-'))
    temporaryRoots.push(root)
    const homeDir = path.join(root, 'home')
    const mattRepository = path.join(homeDir, 'vendor', 'repos', 'mattpocock')
    const roleRepository = path.join(homeDir, 'vendor', 'repos', 'matt-role', 'bundles', 'matt')

    for (const name of [...fixtureSkills, 'not-declared']) {
      const skillRoot = path.join(mattRepository, 'skills', 'engineering', name)
      fs.mkdirSync(skillRoot, { recursive: true })
      fs.writeFileSync(path.join(skillRoot, 'SKILL.md'), `---\nname: ${name}\n---\n`)
    }
    fs.mkdirSync(path.dirname(roleRepository), { recursive: true })
    fs.cpSync(roleRoot, roleRepository, { recursive: true })
    const inventory = await installProjectFixture(homeDir, 'matt')
    expect(inventory.skills).toEqual([...fixtureSkills, ...inventory.common].sort())
    expect(inventory.skills).toHaveLength(29)
    const rootDir = path.join(inventory.project, '.airules')
    const layer = JSON.parse(fs.readFileSync(path.join(rootDir, 'bundles/matt/manifest.json'), 'utf8'))
    expect(Object.keys(layer.skills).sort()).toEqual([...fixtureSkills].sort())
    expect(layer.skills.tdd.path).toBe('.airules/shared/skills/tdd')
    for (const name of fixtureSkills)
      expect(fs.statSync(path.join(inventory.project, '.agents/skills', name, 'SKILL.md')).isFile()).toBe(true)
    expect(fs.existsSync(path.join(rootDir, 'matt.json'))).toBe(true)
    expect(Object.keys(inventory.servers ?? {}).sort()).toEqual(['codegraph', 'context-mode', 'context7', 'hindsight'])
  })
})

it('documents the matt workflow and its project boundaries', () => {
  const guide = fs.readFileSync(path.join(roleRoot, '../../README.md'), 'utf8')
  expect(guide).toContain('无需运行 `init-project`')
  expect(guide).toContain('`matt` 没有项目级 agent scheduler')
  expect(guide).toContain('Ego Browser')
  const english = fs.readFileSync(path.join(roleRoot, '../../README-en.md'), 'utf8')
  expect(english).toContain('`matt` has no project agent scheduler')
})
