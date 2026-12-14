import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { expect, it } from 'vitest'
import { installProjectFixture } from '../../../scripts/lib/__test__/fixtures/project.js'
import { resolveRoleInheritance } from '../../../scripts/lib/roles.js'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'

it('discovers a standalone role without unrelated core dependencies', async () => {
  const roles = await resolveRoleInheritance(process.cwd(), 'memory-superpowers')
  expect(roles.map(role => role.role)).toEqual(['memory-superpowers'])
  const manifest = await loadVendorManifest(roles[0].manifestPath)
  expect(manifest.hosts).toEqual(['claude', 'codex'])
  expect(Object.keys(manifest.vendors)).toHaveLength(1)
})

it('distributes the requirements reviewer and its dependencies to all supported hosts', async () => {
  const sandbox = mkdtempSync(path.join(os.tmpdir(), 'airules-review-projection-'))
  try {
    const homeDir = path.join(sandbox, 'distribution')
    const role = 'memory-superpowers'
    const manifestPath = path.resolve('bundles', role, 'role.yaml')
    const manifest = await loadVendorManifest(manifestPath)
    const vendor = manifest.vendors['memory-superpowers-role']
    // Exercise staging/projection using current files; no Git fixture commits.
    const source = path.join(homeDir, vendor.cloneDir, 'bundles', role)
    mkdirSync(path.dirname(source), { recursive: true })
    cpSync(path.dirname(manifestPath), source, { recursive: true })
    const { project } = await installProjectFixture(homeDir, role)
    await installProjectFixture(homeDir, role)
    const reviewer = path.join(project, '.agents/skills/review-requirements')
    for (const file of ['SKILL.md', 'scripts/bmad.py', 'references/review-rubric.md', 'agents/openai.yaml'])
      expect(existsSync(path.join(reviewer, file))).toBe(true)
    expect(readFileSync(path.join(reviewer, 'scripts/bmad.py'), 'utf8')).toBe(
      readFileSync(path.resolve('bundles', role, 'skills/review-requirements/scripts/bmad.py'), 'utf8'),
    )
  }
  finally {
    rmSync(sandbox, { recursive: true, force: true })
  }
})
