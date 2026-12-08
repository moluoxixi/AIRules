import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { stringify } from 'yaml'
import { BUNDLE_SOURCE_DIRECTORIES } from '../bundle-layout.js'
import { projectHostById, readInstalledMcpServers, syncFirstPartySkillsToVendor } from '../install.js'
import { requireRolePaths, resolveRoleInheritance, resolveRoleManifestPath } from '../roles.js'
import { rebuildVendorAssets } from '../vendor-staging.js'
import { loadVendorManifest } from '../vendors.js'
import { verifyHost, verifyInstalledRole } from '../verify.js'

const temporaryRoots: string[] = []

afterEach(() => {
  for (const root of temporaryRoots.splice(0))
    fs.rmSync(root, { recursive: true, force: true })
})

function fixture() {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'airules-bundle-layout-')))
  temporaryRoots.push(root)
  return { root, home: path.join(root, 'home'), user: path.join(root, 'user') }
}

function write(filename: string, contents: string): string {
  fs.mkdirSync(path.dirname(filename), { recursive: true })
  fs.writeFileSync(filename, contents, 'utf8')
  return filename
}

function declaration(root: string, layout: string, name: string, options: { parents?: string[], canonicalRoot?: string, sourceLayout?: string } = {}): string {
  return write(path.join(root, layout, name, 'role.yaml'), stringify({
    schema_version: 2,
    role_id: name,
    canonical_root: options.canonicalRoot ?? `${layout}/${name}`,
    extends_roles: options.parents ?? [],
    provides: { capabilities: [] },
    installation: {
      hosts: ['claude', 'codex'],
      role_vendor: {
        name: 'example',
        source: 'https://example.test/bundles.git',
        revision: 'a'.repeat(40),
        projections: [{ kind: 'role-assets', source_dir: `${options.sourceLayout ?? layout}/${name}` }],
      },
    },
  }))
}

describe('bundle source layout compatibility', () => {
  it.each(BUNDLE_SOURCE_DIRECTORIES)('loads a YAML-only %s bundle and preserves its pinned vendor path', async (layout) => {
    const { root } = fixture()
    const manifest = declaration(root, layout, 'example')
    expect(requireRolePaths(root, 'example')).toMatchObject({
      roleRoot: path.dirname(manifest),
      roleManifest: manifest,
    })
    expect(resolveRoleManifestPath(root, 'example')).toBe(manifest)
    expect(resolveRoleManifestPath(root, 'example', { preferDist: true })).toBe(manifest)
    expect((await loadVendorManifest(manifest)).vendors.example).toMatchObject({
      revision: 'a'.repeat(40),
      links: [{ kind: 'role-assets-dir', source: `${layout}/example`, target: 'vendor' }],
    })
  })

  it('prefers the new source even when a valid legacy source has the same name', async () => {
    const { root } = fixture()
    declaration(root, 'roles', 'example')
    const preferred = declaration(root, 'bundles', 'example')
    expect(requireRolePaths(root, 'example').roleManifest).toBe(preferred)
    expect((await resolveRoleInheritance(root, 'example')).map(entry => entry.manifestPath)).toEqual([preferred])
  })

  it('does not fall back to a legacy source when the new directory has no declaration', () => {
    const { root } = fixture()
    declaration(root, 'roles', 'example')
    fs.mkdirSync(path.join(root, 'bundles', 'example'), { recursive: true })
    expect(() => requireRolePaths(root, 'example')).toThrow(/bundles\/example\/role.yaml/u)
    expect(() => resolveRoleManifestPath(root, 'example', { preferDist: true })).toThrow(/bundles\/example\/role.yaml/u)
  })

  it('does not hide malformed new YAML behind a valid legacy declaration', async () => {
    const { root } = fixture()
    declaration(root, 'roles', 'example')
    write(path.join(root, 'bundles', 'example', 'role.yaml'), 'schema_version: [\n')
    await expect(resolveRoleInheritance(root, 'example')).rejects.toThrow(/invalid/u)
  })

  it('resolves a new child with a legacy parent without inheriting private parent skills', async () => {
    const { root, home } = fixture()
    declaration(root, 'roles', 'base')
    const child = declaration(root, 'bundles', 'child', { parents: ['base'] })
    write(path.join(root, 'roles', 'base', 'skills', 'private-parent', 'SKILL.md'), '# Parent\n')
    write(path.join(path.dirname(child), 'skills', 'child-skill', 'SKILL.md'), '# Child\n')
    expect((await resolveRoleInheritance(root, 'child')).map(entry => entry.role)).toEqual(['base', 'child'])
    await syncFirstPartySkillsToVendor(root, home, 'child')
    expect(fs.readdirSync(path.join(home, 'vendor', 'skills'))).toEqual(['child-skill'])
    expect(fs.realpathSync(path.join(home, 'vendor', 'skills', 'child-skill')))
      .toBe(path.join(root, 'bundles', 'child', 'skills', 'child-skill'))
  })

  it.each(BUNDLE_SOURCE_DIRECTORIES)('resolves source and compiled legacy manifests inside %s', (layout) => {
    const { root } = fixture()
    const source = write(path.join(root, layout, 'example', 'constants', 'skills.ts'), 'export const vendors = []\n')
    const compiled = write(path.join(root, 'dist', layout, 'example', 'constants', 'skills.js'), 'export const vendors = []\n')
    expect(resolveRoleManifestPath(root, 'example')).toBe(source)
    expect(resolveRoleManifestPath(root, 'example', { preferDist: true })).toBe(compiled)
  })

  it.each(BUNDLE_SOURCE_DIRECTORIES)('loads a compiled %s manifest using its packaged YAML contract', async (layout) => {
    const { root } = fixture()
    declaration(root, layout, 'example')
    const compiled = write(path.join(root, 'dist', layout, 'example', 'constants', 'skills.js'), 'throw new Error("The YAML contract should be authoritative")\n')
    const loaded = await loadVendorManifest(compiled)
    expect(loaded.vendors.example?.links[0]?.source).toBe(`${layout}/example`)
    expect(loaded.hosts).toEqual(['claude', 'codex'])
  })

  it.each(BUNDLE_SOURCE_DIRECTORIES)('rejects canonical roots that contradict the selected %s layout', async (layout) => {
    const { root } = fixture()
    const other = layout === 'bundles' ? 'roles' : 'bundles'
    declaration(root, layout, 'example', { canonicalRoot: `${other}/example` })
    await expect(resolveRoleInheritance(root, 'example')).rejects.toThrow(`canonical_root must equal ${layout}/example`)
  })

  it('rejects an escaping new source link instead of selecting a legacy copy', () => {
    const { root } = fixture()
    declaration(root, 'roles', 'example')
    const external = path.join(root, 'outside')
    write(path.join(external, 'role.yaml'), 'role_id: example\n')
    fs.mkdirSync(path.join(root, 'bundles'))
    fs.symlinkSync(external, path.join(root, 'bundles', 'example'), process.platform === 'win32' ? 'junction' : 'dir')
    expect(() => requireRolePaths(root, 'example')).toThrow(/outside/u)
  })
})

describe('bundle source staging and stable installed cache', () => {
  it.each(BUNDLE_SOURCE_DIRECTORIES)('installs %s assets with commands and MCP into the existing cache layout', async (layout) => {
    const { root, home, user } = fixture()
    const manifestPath = declaration(root, layout, 'example')
    const checkout = path.join(home, 'vendor', 'repos', 'example')
    const source = path.dirname(declaration(checkout, layout, 'example'))
    write(path.join(source, 'skills', 'normal-skill', 'SKILL.md'), '---\nname: normal-skill\ndescription: Normal\n---\nNormal skill.\n')
    write(path.join(source, 'commands', 'manual.md'), 'Run only when requested.\n')
    write(path.join(source, 'mcp', 'mcp.json'), '{"mcpServers":{"example":{"command":"example-mcp"}}}\n')
    for (const host of ['.claude', '.codex'])
      fs.mkdirSync(path.join(user, host), { recursive: true })
    const inventory = await rebuildVendorAssets({ homeDir: home, role: 'example', manifestPath })
    expect(inventory.roleRoot).toBe(path.join(home, 'roles', 'example'))
    expect(inventory.commands).toEqual(['manual'])
    expect(fs.existsSync(path.join(home, 'bundles'))).toBe(false)
    expect(readInstalledMcpServers(home, 'example')).toEqual({ example: { command: 'example-mcp' } })
    for (const host of ['claude', 'codex']) {
      expect(projectHostById(host, user, home, 'example')).toEqual({ success: true })
      expect(await verifyHost(host, home, user, 'example')).toBe(true)
    }
    expect(fs.existsSync(path.join(user, '.claude', 'commands', 'manual.md'))).toBe(true)
    expect(fs.readFileSync(path.join(user, '.codex', 'skills', 'manual', 'agents', 'openai.yaml'), 'utf8'))
      .toContain('allow_implicit_invocation: false')
    expect(fs.existsSync(path.join(user, '.agents', 'skills', 'manual'))).toBe(false)
    const manifest = await loadVendorManifest(manifestPath)
    expect(() => verifyInstalledRole(manifest, home, user, 'example')).not.toThrow()
  })

  it('does not remap an explicitly pinned legacy source to a different new source', async () => {
    const { root, home } = fixture()
    const manifestPath = declaration(root, 'bundles', 'example', { sourceLayout: 'roles' })
    declaration(path.join(home, 'vendor', 'repos', 'example'), 'bundles', 'example')
    await expect(rebuildVendorAssets({ homeDir: home, role: 'example', manifestPath }))
      .rejects
      .toThrow(/missing configured source: roles\/example/u)
    expect(fs.existsSync(path.join(home, 'roles', 'example'))).toBe(false)
  })

  it('rejects a remote contract with the other layout before replacing the installed cache', async () => {
    const { root, home } = fixture()
    const manifestPath = declaration(root, 'bundles', 'example')
    declaration(path.join(home, 'vendor', 'repos', 'example'), 'bundles', 'example', { canonicalRoot: 'roles/example' })
    const prior = write(path.join(home, 'roles', 'example', 'prior.txt'), 'Keep installed version.\n')
    await expect(rebuildVendorAssets({ homeDir: home, role: 'example', manifestPath }))
      .rejects
      .toThrow(/canonical_root must equal bundles\/example/u)
    expect(fs.readFileSync(prior, 'utf8')).toBe('Keep installed version.\n')
  })
})
