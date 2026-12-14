import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it } from 'vitest'
import { installProjectFixture } from '../../../scripts/lib/__test__/fixtures/project.js'

const roleRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const skillRoot = path.join(roleRoot, 'skills', 'init-project')
const temporaryRoots: string[] = []

afterEach(() => {
  for (const root of temporaryRoots.splice(0))
    fs.rmSync(root, { recursive: true, force: true })
})

function temporaryDirectory(prefix: string): string {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), prefix))
  temporaryRoots.push(root)
  return root
}

function walkFiles(root: string): string[] {
  const files: string[] = []
  function visit(current: string): void {
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      const target = path.join(current, entry.name)
      if (entry.isDirectory())
        visit(target)
      else if (entry.isFile())
        files.push(path.relative(root, target).split(path.sep).join('/'))
    }
  }
  visit(root)
  return files.sort()
}

describe('init-project skill', () => {
  it.each(['bundle-source', 'project-cache'])('resolves the role CLI from %s without a global installation', (layout) => {
    const root = temporaryDirectory('airules-cli-layout-')
    const source = layout === 'bundle-source'
      ? path.join(root, 'bundles', 'moluoxixi', 'skills', 'init-project')
      : path.join(root, 'project', '.agents', 'skills', 'init-project')
    const packageRoot = layout === 'bundle-source'
      ? path.join(root, 'bundles', 'moluoxixi')
      : path.join(root, 'project', '.airules/moluoxixi/runtime')
    const cli = path.join(packageRoot, 'packages', 'cli', 'dist', 'cli', 'index.js')
    const project = path.join(root, 'project')
    fs.mkdirSync(path.dirname(source), { recursive: true })
    fs.cpSync(skillRoot, source, { recursive: true })
    fs.copyFileSync(path.resolve('hosts/project.json'), path.join(source, 'scripts/airules-hosts.json'))
    fs.mkdirSync(path.dirname(cli), { recursive: true })
    fs.writeFileSync(cli, 'process.stdout.write("local-cli-resolved\\n"); process.exit(23)\n')
    fs.mkdirSync(project, { recursive: true })
    if (layout === 'bundle-source') {
      fs.writeFileSync(path.join(packageRoot, 'role.yaml'), 'test')
    }
    else {
      const files = { '.airules/moluoxixi.packages/cli/package.json': 'demo' }
      const hash = createHash('sha256').update(JSON.stringify(Object.entries(files))).digest('hex')
      fs.writeFileSync(path.join(project, '.airules/moluoxixi.json'), JSON.stringify({ files }))
      fs.renameSync(path.join(packageRoot, 'packages'), path.join(packageRoot, hash))
    }

    const result = spawnSync(process.execPath, [
      path.join(source, 'scripts', 'run-role-cli.mjs'),
      '--project',
      project,
      '--platform',
      'codex',
    ], {
      encoding: 'utf8',
      env: { ...process.env, MOLUOXIXI_ROLE_CLI: '' },
    })
    expect(result.status, result.stderr).toBe(23)
    expect(result.stdout).toBe('local-cli-resolved\n')
    expect(result.stderr).toBe('')
    expect(fs.existsSync(path.join(project, '.moluoxixi'))).toBe(false)
  })

  it('ships the role-owned extension and its Chinese initialization manual', () => {
    expect(walkFiles(skillRoot)).toEqual([
      'SKILL.md',
      'agents/openai.yaml',
      'assets/project-extension/AGENTS.md',
      'assets/project-extension/bootstrap-prd.md',
      'assets/project-extension/knowledge/gitignore.txt',
      'assets/project-extension/knowledge/index.md',
      'assets/project-extension/knowledge/relations.json',
      'assets/project-extension/runtime/common/knowledge.py',
      'assets/project-extension/runtime/knowledge-hook.py',
      'assets/project-extension/runtime/knowledge.py',
      'assets/project-extension/skill/SKILL.md',
      'assets/project-extension/skill/references/organization.md',
      'references/asset-layout.md',
      'references/platforms.md',
      'scripts/core/extension-transaction.mjs',
      'scripts/install-extension.mjs',
      'scripts/localize-bootstrap.mjs',
      'scripts/run-role-cli.mjs',
    ])
    const skillSource = fs.readFileSync(path.join(skillRoot, 'SKILL.md'), 'utf8')
    const skillBody = skillSource.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/u, '')
    expect(skillBody).toContain('# 初始化 Moluoxixi 项目')
    expect(skillBody).toContain('scripts/run-role-cli.mjs')
    expect(skillBody).toContain('.moluoxixi/knowledge/index.md')
    expect(skillBody).toContain('.moluoxixi/airules-init-manifest.json')
    expect(skillBody).toContain('moluoxixi-spec-bootstrap')
    expect(skillBody).toContain('archive --no-commit 00-bootstrap-guidelines')
    expect(skillBody).toContain('失败时报告错误并停止')
    expect(skillBody).not.toMatch(/npx|npm install --global/iu)
  })

  it('stages the self-contained extension beside the untouched package workspace', async () => {
    const root = temporaryDirectory('airules-package-staging-')
    const homeDir = path.join(root, 'home')
    const repository = path.join(homeDir, 'vendor', 'repos', 'moluoxixi')
    fs.mkdirSync(path.join(repository, 'bundles'), { recursive: true })
    fs.cpSync(roleRoot, path.join(repository, 'bundles', 'moluoxixi'), {
      recursive: true,
      filter: source => !['.sync', 'node_modules', 'dist'].includes(path.basename(source)),
    })
    const inventory = await installProjectFixture(homeDir, 'moluoxixi', true)
    const stagedSkill = path.join(inventory.project, '.agents/skills', 'init-project')
    const installedRole = path.join(inventory.project, '.airules')

    expect(inventory.skills).toEqual(['init-project'])
    expect(walkFiles(stagedSkill)).toEqual([...walkFiles(skillRoot), 'scripts/airules-hosts.json'].sort())
    expect(fs.existsSync(path.join(stagedSkill, 'scripts', 'install-extension.mjs'))).toBe(true)
    expect(fs.existsSync(path.join(stagedSkill, 'scripts', 'localize-bootstrap.mjs'))).toBe(true)
    expect(fs.existsSync(path.join(stagedSkill, 'assets', 'project-extension', 'skill', 'SKILL.md'))).toBe(true)
    expect(fs.existsSync(path.join(installedRole, 'moluoxixi.packages', 'core', 'package.json'))).toBe(true)
    expect(fs.existsSync(path.join(installedRole, 'moluoxixi.packages', 'cli', 'bin', 'moluoxixi.js'))).toBe(true)
    expect(fs.existsSync(path.join(installedRole, 'moluoxixi.packages', 'cli', 'src', 'templates'))).toBe(true)
    expect(fs.existsSync(path.join(installedRole, '.sync'))).toBe(false)
  }, 120_000)
})
