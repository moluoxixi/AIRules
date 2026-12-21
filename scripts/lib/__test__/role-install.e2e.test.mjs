import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, it, vi } from 'vitest'
import { roleInstallScenarios, runRoleInstallScenario } from './fixtures/role-install.mjs'

const packageRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..')
const builtCli = path.join(packageRoot, 'dist', 'scripts', 'cli.js')

for (const [name, scenario] of roleInstallScenarios) {
  it.skipIf(!fs.existsSync(builtCli))(name, async () => {
    await runRoleInstallScenario(packageRoot, scenario)
  }, 90_000)
}

it('leaves no fixture roots or inherited host settings after setup fails', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-setup-failure-'))
  const before = { ...process.env }
  const directory = vi.spyOn(os, 'tmpdir').mockReturnValue(root)
  try {
    await expect(runRoleInstallScenario(path.join(root, 'missing'), () => {})).rejects.toMatchObject({ code: 'ENOENT' })
    expect({ ...process.env }).toEqual(before)
    expect(fs.readdirSync(root)).toEqual([])
  }
  finally {
    directory.mockRestore()
    fs.rmSync(root, { recursive: true, force: true })
  }
})
