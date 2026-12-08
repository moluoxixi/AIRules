import type { VendorProjection, VendorRepo } from '../types/manifest.js'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { stringify } from 'yaml'
import { composeCapabilityDefinitions, loadCapabilityDefinition } from '../capabilities.js'
import { discoverCommandSources, readCommandSource } from '../command-source.js'
import { rebuildVendorSkillLinks } from '../install.js'
import { rebuildVendorAssets } from '../vendor-staging.js'
import { loadVendorManifest } from '../vendors.js'

const roots: string[] = []

afterEach(() => {
  vi.restoreAllMocks()
  for (const root of roots.splice(0))
    fs.rmSync(root, { recursive: true, force: true })
})

function fixture() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-command-staging-'))
  roots.push(root)
  const homeDir = path.join(root, 'home')
  return { root, homeDir, checkout: path.join(homeDir, 'vendor', 'repos', 'remote') }
}

function writeFile(file: string, contents: string): string {
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, contents)
  return file
}

function vendor(projections: VendorProjection[]): VendorRepo {
  return { name: 'remote', source: 'https://example.test/commands.git', projections }
}

function writeManifest(root: string, name: string, projections: VendorProjection[]): string {
  return writeFile(path.join(root, `${name}.mjs`), `export const vendors = ${JSON.stringify([vendor(projections)])}\n`)
}

function writeRole(checkout: string, role: string, assets?: Record<string, string>, parents: string[] = []): string {
  const roleRoot = path.join(checkout, 'roles', role)
  writeFile(path.join(roleRoot, 'role.yaml'), stringify({
    schema_version: 2,
    role_id: role,
    provides: { capabilities: [] },
    extends_roles: parents,
    installation: assets === undefined ? {} : { assets },
  }))
  return roleRoot
}

describe('command sources', () => {
  it('keeps command directories out of the legacy skills-only linker', async () => {
    const { root, homeDir, checkout } = fixture()
    writeFile(path.join(checkout, 'commands', 'learn.md'), 'Save the lesson.\n')
    writeFile(path.join(checkout, 'skills', 'review', 'SKILL.md'), 'Review code.\n')
    const manifestPath = writeManifest(root, 'legacy-linker', [
      { kind: 'commands', sourceDir: 'commands' },
      { kind: 'namespace', sourceDir: 'skills', output: 'shared' },
    ])
    const plan = await rebuildVendorSkillLinks({ homeDir, manifestPath })
    expect(plan.map(entry => entry.kind)).toEqual(['namespace-dir'])
    expect(fs.readdirSync(path.join(homeDir, 'vendor', 'skills')).sort()).toEqual(['.gitignore', 'review'])
    expect(fs.readFileSync(path.join(checkout, 'commands', 'learn.md'), 'utf8')).toBe('Save the lesson.\n')
  })

  it('discovers leaf commands and packages while ignoring supporting material', () => {
    const { root } = fixture()
    const commandsRoot = path.join(root, 'commands')
    const plain = writeFile(path.join(commandsRoot, 'group', 'review.md'), '# Review\n')
    const packaged = writeFile(path.join(commandsRoot, 'release', 'COMMAND.md'), '---\nname: release\n---\nRelease $ARGUMENTS.\n')
    for (const ignored of ['README.md', 'README.zh-CN.md', '.hidden.md', '.cache/hidden.md', 'docs/guide.md', 'scripts/helper.md', 'references/guide.md', 'notes.txt', 'SKILL.md'])
      writeFile(path.join(commandsRoot, ignored), 'Supporting material\n')
    writeFile(path.join(commandsRoot, 'release', 'references', 'details.md'), '# Reference\n')
    writeFile(path.join(commandsRoot, 'release', 'scripts', 'run.sh'), 'exit 0\n')

    expect(discoverCommandSources(commandsRoot)).toEqual([
      { name: 'release', source: path.dirname(packaged), entryFile: packaged },
      { name: 'review', source: plain, entryFile: plain },
    ])
    expect(discoverCommandSources(path.join(root, 'missing'))).toEqual([])
  })

  it('allows a command package whose name matches a supporting directory name', () => {
    const { root } = fixture()
    writeFile(path.join(root, 'commands', 'scripts', 'COMMAND.md'), '# Run scripts\n')
    expect(discoverCommandSources(path.join(root, 'commands')).map(command => command.name)).toEqual(['scripts'])
  })

  it('allows absent descriptions and preserves command body line endings', () => {
    const { root } = fixture()
    const plain = writeFile(path.join(root, 'plain.md'), '# Plain\r\n$ARGUMENTS\r\n')
    const declared = writeFile(path.join(root, 'declared.md'), '---\r\nname: declared\r\nargument-hint: "<file>"\r\n---\r\n# Body\r\n$ARGUMENTS\r\n')
    const empty = writeFile(path.join(root, 'empty.md'), '---\ndescription: ""\n---\nBody\n')
    const blank = writeFile(path.join(root, 'blank.md'), '---\ndescription:\n---\nBody\n')
    expect(readCommandSource(plain)).toEqual({ metadata: {}, body: '# Plain\r\n$ARGUMENTS\r\n' })
    expect(readCommandSource(declared)).toEqual({ metadata: { 'name': 'declared', 'argument-hint': '<file>' }, body: '# Body\r\n$ARGUMENTS\r\n' })
    expect(readCommandSource(empty)).toEqual({ metadata: { description: '' }, body: 'Body\n' })
    expect(readCommandSource(blank)).toEqual({ metadata: { description: null }, body: 'Body\n' })
  })

  it.each([
    ['---\nname: demo\nname: demo\n---\nBody', /unique|duplicate/iu],
    ['---\nname: &name demo\ncopy: *name\n---\nBody', /aliases/u],
    ['---\nname: [\n---\nBody', /invalid YAML/u],
    ['---\n- demo\n---\nBody', /mapping/u],
    ['---\nname: demo\nBody', /unterminated/u],
    ['---\nname: different\n---\nBody', /name must equal its path name "demo"/u],
    ['---\ndescription: 42\n---\nBody', /description must be a string/u],
    ['---\ndescription: []\n---\nBody', /description must be a string/u],
  ])('rejects ambiguous or malformed frontmatter: %s', (contents, error) => {
    const { root } = fixture()
    expect(() => readCommandSource(writeFile(path.join(root, 'demo.md'), contents))).toThrow(error)
  })

  it.each(['nested/review.md', 'review/COMMAND.md'])('rejects flattened case-insensitive command collisions with %s', (second) => {
    const { root } = fixture()
    writeFile(path.join(root, 'commands', 'Review.md'), '# One\n')
    writeFile(path.join(root, 'commands', second), '# Two\n')
    expect(() => discoverCommandSources(path.join(root, 'commands'))).toThrow(/command name collision/iu)
  })

  it.each(['Review', 'two_words', 'two--words', 'two words', 'a'.repeat(65)])('rejects a command name that cannot become a skill without renaming: %s', (name) => {
    const { root } = fixture()
    writeFile(path.join(root, 'commands', `${name}.md`), '# Command\n')
    expect(() => discoverCommandSources(path.join(root, 'commands'))).toThrow(/1-64 lowercase letters or digits separated by single hyphens/u)
  })

  it.each(['SKILL.md', 'skill.md'])('reserves package %s for the generated fallback skill entry', (reserved) => {
    const { root } = fixture()
    writeFile(path.join(root, 'commands', 'review', 'COMMAND.md'), '# Command\n')
    writeFile(path.join(root, 'commands', 'review', reserved), '# Conflicting entry\n')
    expect(() => discoverCommandSources(path.join(root, 'commands'))).toThrow(/reserved SKILL\.md entry/u)
  })

  it('rejects command symlinks outside their declared directory', () => {
    const { root } = fixture()
    const outside = writeFile(path.join(root, 'outside.md'), '# Outside\n')
    fs.mkdirSync(path.join(root, 'commands'))
    fs.symlinkSync(outside, path.join(root, 'commands', 'escape.md'))
    expect(() => discoverCommandSources(path.join(root, 'commands'))).toThrow(/outside its directory/u)
  })
})

describe('command manifests and staging', () => {
  it('loads both role YAML and legacy command directory projections', async () => {
    const { root } = fixture()
    const manifestPath = writeFile(path.join(root, 'roles', 'demo', 'role.yaml'), stringify({
      schema_version: 2,
      role_id: 'demo',
      provides: { capabilities: [] },
      installation: { role_vendor: { ...vendor([]), projections: [{ kind: 'commands', source_dir: 'shared/commands' }] } },
    }))
    const legacyPath = writeManifest(root, 'legacy', [{ kind: 'commands', sourceDir: 'shared/commands' }])
    for (const declaration of [manifestPath, legacyPath]) {
      const manifest = await loadVendorManifest(declaration)
      expect(manifest.vendors.remote?.links).toEqual([{ kind: 'commands-dir', source: 'shared/commands', target: 'vendor/commands' }])
    }
  })

  it('resolves local capability command sources and merges independent directory projections', () => {
    const readFileSync = fs.readFileSync.bind(fs)
    vi.spyOn(fs, 'readFileSync').mockImplementation((file, options) => {
      if (String(file).replaceAll('\\', '/').endsWith('/capabilities/common/capability.yaml')) {
        return stringify({
          schema_version: 1,
          capability_id: 'common',
          role_projections: [{ kind: 'commands', source_dir: 'commands' }],
          vendors: [{ ...vendor([]), projections: [{ kind: 'commands', source_dir: 'remote/commands' }] }],
        })
      }
      return readFileSync(file, options)
    })
    const definition = loadCapabilityDefinition('common')
    expect(definition.roleProjections).toEqual([{ kind: 'commands', sourceDir: 'capabilities/common/commands' }])
    expect(definition.vendors?.[0]?.projections).toEqual([{ kind: 'commands', sourceDir: 'remote/commands' }])
    const roleVendor = vendor([{ kind: 'commands', sourceDir: 'capabilities/common/commands' }])
    const before = JSON.stringify(roleVendor)
    const merged = composeCapabilityDefinitions([
      { name: 'one', definition: { roleProjections: [{ kind: 'commands', sourceDir: 'capabilities/common/commands' }] } },
      { name: 'two', definition: { roleProjections: [{ kind: 'commands', sourceDir: 'capabilities/two/commands' }] } },
    ], { roleVendor })
    expect(merged[0]?.projections).toEqual([
      { kind: 'commands', sourceDir: 'capabilities/common/commands' },
      { kind: 'commands', sourceDir: 'capabilities/two/commands' },
    ])
    expect(JSON.stringify(roleVendor)).toBe(before)
  })

  it.each([undefined, 'native/prompts'])('stages commands from the selected role root %s without generating shared skills', async (commandRoot) => {
    const { root, homeDir, checkout } = fixture()
    const roleRoot = writeRole(checkout, 'demo', commandRoot === undefined ? undefined : { commands: commandRoot }, ['parent'])
    const sourceRoot = path.join(roleRoot, commandRoot ?? 'commands')
    const plain = writeFile(path.join(sourceRoot, 'review.md'), '# Review $ARGUMENTS\n')
    const packaged = writeFile(path.join(sourceRoot, 'release', 'COMMAND.md'), '---\nname: release\n---\n# Release\n')
    const reference = writeFile(path.join(sourceRoot, 'release', 'references', 'guide.md'), '# Private reference\n')
    writeFile(path.join(writeRole(checkout, 'parent'), 'commands', 'parent-only.md'), '# Parent\n')
    const manifestPath = writeManifest(root, 'role', [{ kind: 'role-assets', sourceDir: 'roles/demo' }])

    const inventory = await rebuildVendorAssets({ homeDir, role: 'demo', manifestPath })
    expect(inventory.commands).toEqual(['release', 'review'])
    expect(inventory.skills).toEqual([])
    for (const [source, relative] of [[plain, 'review.md'], [packaged, 'release/COMMAND.md'], [reference, 'release/references/guide.md']])
      expect(fs.readFileSync(path.join(homeDir, 'vendor', 'commands', relative!))).toEqual(fs.readFileSync(source!))
    expect(fs.existsSync(path.join(homeDir, 'vendor', 'skills'))).toBe(false)
    expect(fs.existsSync(path.join(homeDir, 'vendor', 'commands', 'parent-only.md'))).toBe(false)
  })

  it('rejects a missing explicitly declared commands directory before setup', async () => {
    const { root, homeDir, checkout } = fixture()
    writeRole(checkout, 'demo', { commands: 'missing/commands' })
    const manifestPath = writeManifest(root, 'role', [{ kind: 'role-assets', sourceDir: 'roles/demo' }])
    const beforeCommit = vi.fn()
    await expect(rebuildVendorAssets({ homeDir, role: 'demo', manifestPath, beforeCommit })).rejects.toThrow(/missing its declared commands directory/u)
    expect(beforeCommit).not.toHaveBeenCalled()
  })

  it.each(['command', 'skill'] as const)('rejects role/shared command collisions with a shared %s before changing installed content', async (kind) => {
    const { root, homeDir, checkout } = fixture()
    const roleRoot = writeRole(checkout, 'demo')
    writeFile(path.join(roleRoot, 'commands', 'review.md'), '# Role\n')
    const sharedProjection: VendorProjection = kind === 'command'
      ? { kind: 'commands', sourceDir: 'shared/commands' }
      : { kind: 'skills', sourceBaseDir: 'shared/skills', skills: ['review'] }
    writeFile(path.join(checkout, 'shared', kind === 'command' ? 'commands/review/COMMAND.md' : 'skills/review/SKILL.md'), '# Shared\n')
    const installed = writeFile(path.join(homeDir, 'vendor', 'commands', 'existing.md'), '# Installed\n')
    const manifestPath = writeManifest(root, 'conflict', [sharedProjection, { kind: 'role-assets', sourceDir: 'roles/demo' }])
    const beforeCommit = vi.fn()

    await expect(rebuildVendorAssets({ homeDir, role: 'demo', manifestPath, beforeCommit })).rejects.toThrow(/Role\/shared managed target conflict/u)
    expect(beforeCommit).not.toHaveBeenCalled()
    expect(fs.readFileSync(installed, 'utf8')).toBe('# Installed\n')
  })

  it('keeps shared commands and removes commands from the previous role when switching', async () => {
    const { root, homeDir, checkout } = fixture()
    writeFile(path.join(checkout, 'shared', 'commands', 'shared.md'), '# Shared\n')
    for (const role of ['alpha', 'beta']) {
      const roleRoot = writeRole(checkout, role)
      writeFile(path.join(roleRoot, 'commands', `${role}.md`), `# ${role}\n`)
      const manifestPath = writeManifest(root, role, [
        { kind: 'commands', sourceDir: 'shared/commands' },
        { kind: 'role-assets', sourceDir: `roles/${role}` },
      ])
      const inventory = await rebuildVendorAssets({ homeDir, role, manifestPath })
      expect(inventory.commands).toEqual([role, 'shared'])
    }
    expect(fs.readdirSync(path.join(homeDir, 'vendor', 'commands')).sort()).toEqual(['beta.md', 'shared.md'])
    const emptyManifest = writeFile(path.join(root, 'empty.mjs'), 'export const vendors = []\n')
    expect((await rebuildVendorAssets({ homeDir, role: 'beta', manifestPath: emptyManifest })).commands).toEqual([])
    expect(fs.existsSync(path.join(homeDir, 'vendor', 'commands'))).toBe(false)
  })

  it('restores commands and skills when the commands commit fails after skills were installed', async () => {
    const { root, homeDir, checkout } = fixture()
    const oldCommand = writeFile(path.join(homeDir, 'vendor', 'commands', 'old.md'), '# Old command\n')
    const oldSkill = writeFile(path.join(homeDir, 'vendor', 'skills', 'old', 'SKILL.md'), '# Old skill\n')
    writeFile(path.join(checkout, 'commands', 'new-command.md'), '# New command\n')
    writeFile(path.join(checkout, 'skills', 'new-skill', 'SKILL.md'), '# New skill\n')
    const manifestPath = writeManifest(root, 'rollback', [
      { kind: 'commands', sourceDir: 'commands' },
      { kind: 'skills', sourceBaseDir: 'skills', skills: ['new-skill'] },
    ])
    const renameSync = fs.renameSync.bind(fs)
    vi.spyOn(fs, 'renameSync').mockImplementation((source, destination) => {
      if (String(source).includes(`${path.sep}.airules-vendor-next-`) && String(source).endsWith(path.join('vendor', 'commands')))
        throw new Error('simulated commands commit failure')
      renameSync(source, destination)
    })

    await expect(rebuildVendorAssets({ homeDir, role: 'demo', manifestPath })).rejects.toThrow(/previous managed assets restored/u)
    expect(fs.readFileSync(oldCommand, 'utf8')).toBe('# Old command\n')
    expect(fs.readFileSync(oldSkill, 'utf8')).toBe('# Old skill\n')
    expect(fs.existsSync(path.join(homeDir, 'vendor', 'commands', 'new-command.md'))).toBe(false)
    expect(fs.existsSync(path.join(homeDir, 'vendor', 'skills', 'new-skill'))).toBe(false)
  })
})
