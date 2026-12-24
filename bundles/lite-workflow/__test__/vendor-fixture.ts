import type { VendorManifest } from '../../../scripts/lib/types/manifest.js'
import { mkdirSync, writeFileSync } from 'node:fs'
import { cp } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect } from 'vitest'
import { stringify } from 'yaml'
import { stageCommonFixture } from '../../../scripts/lib/__test__/fixtures/project.js'

const repo = fileURLToPath(new URL('../../../', import.meta.url))
export const external = {
  'mattpocock': {
    'skills/engineering': ['tdd', 'codebase-design'],
  },
  'cursor-plugins': { 'pstack/skills': ['reframe', 'sharpen'] },
}

export async function stageShared(home: string, manifest: VendorManifest) {
  stageCommonFixture(home, manifest)
  const checkout = path.join(home, manifest.vendors['requirement-flow-role'].cloneDir)
  for (const directory of ['capabilities/workflow-tools/skills', 'capabilities/agent-orchestration/skills'])
    await cp(path.join(repo, directory), path.join(checkout, directory), { recursive: true })
  for (const [id, groups] of Object.entries(external)) {
    const vendor = manifest.vendors[id]
    expect(vendor.revision).toMatch(/^[a-f0-9]{40}$/u)
    for (const [source, names] of Object.entries(groups)) {
      for (const name of [...names, 'unselected']) {
        const root = path.join(home, vendor.cloneDir, source, name)
        const manual = id === 'cursor-plugins'
        mkdirSync(manual ? root : path.join(root, 'agents'), { recursive: true })
        const header = { name, description: `Test ${name}`, ...(manual ? { 'disable-model-invocation': true } : {}) }
        writeFileSync(path.join(root, 'SKILL.md'), `---\n${stringify(header)}---\n`)
        if (!manual)
          writeFileSync(path.join(root, 'agents', 'openai.yaml'), 'interface: {}\n')
        const files = name === 'tdd' ? ['tests.md', 'mocking.md'] : name === 'codebase-design' ? ['DEEPENING.md', 'DESIGN-IT-TWICE.md'] : []
        for (const file of files)
          writeFileSync(path.join(root, file), file)
      }
    }
  }
}
