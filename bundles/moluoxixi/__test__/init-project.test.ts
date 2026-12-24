import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it } from 'vitest'
import { installProjectFixture } from '../../../scripts/lib/__test__/fixtures/project.js'
import { getAllMigrations } from '../packages/cli/src/migrations/index.js'
import { computeHash, initializeHashes, loadHashes, saveHashes, verifiedTemplateCopy } from '../packages/cli/src/utils/template-hash.js'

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

describe('platform reference migration', () => {
  it.each(['owned', 'edited', 'unowned'])('keeps references usable across repeated initialization (%s)', (scenario) => {
    const root = temporaryDirectory('airules-platform-references-')
    fs.mkdirSync(path.join(root, '.moluoxixi'))
    const template = fs.readFileSync(path.join(roleRoot, 'packages/cli/src/templates/common/bundled-skills/moluoxixi-meta/references/platform-files/agent-files.md'), 'utf8')
    const docs = ['SKILL.md', 'references/local-architecture/multi-agent-channel.md']
    const oldLink = 'platform-files/agents.md'
    const newLink = 'platform-files/agent-files.md'
    const original = `[Platform](${oldLink})\n`
    for (const host of ['.agents', '.claude']) {
      const prefix = `${host}/skills/moluoxixi-meta/`
      const oldFile = `${prefix}references/${oldLink}`
      const target = `${prefix}references/${newLink}`
      const write = (file: string, content: string) => {
        fs.mkdirSync(path.dirname(path.join(root, file)), { recursive: true })
        fs.writeFileSync(path.join(root, file), content)
      }
      write(oldFile, template)
      write(target, template)
      const previous: Record<string, string> = { [oldFile]: computeHash(template) }
      for (const [index, doc] of docs.entries()) {
        write(prefix + doc, original + (index && scenario === 'edited' ? 'Notes\n' : ''))
        if (!index || scenario !== 'unowned')
          previous[prefix + doc] = computeHash(original)
      }
      saveHashes(root, previous)
      for (const trackedPaths of [new Set([target]), new Set<string>()]) {
        initializeHashes(root, { trackedPaths })
        expect(fs.existsSync(path.join(root, oldFile))).toBe(scenario !== 'owned')
        expect(loadHashes(root)[target]).toBe(computeHash(template))
        for (const [index, doc] of docs.entries()) {
          const expected = scenario === 'owned' ? original.replace(oldLink, newLink) : original
          expect(fs.readFileSync(path.join(root, prefix + doc), 'utf8')).toBe(expected + (index && scenario === 'edited' ? 'Notes\n' : ''))
        }
      }
    }
  })

  it.each(['original', 'edited', 'unowned', 'new-edited', 'missing'])('checks both copies and ownership on reinit (%s)', (scenario) => {
    const root = temporaryDirectory('airules-meta-migration-')
    const template = fs.readFileSync(path.join(roleRoot, 'packages/cli/src/templates/common/bundled-skills/moluoxixi-meta/references/platform-files/agent-files.md'), 'utf8')
    const hash = computeHash(template)
    const original = scenario === 'edited' ? 'user notes' : template.replace(/\r?\n/g, '\r\n')
    const replacement = scenario === 'new-edited' ? 'edited copy' : template
    const items = getAllMigrations().filter(item => item.type === 'safe-file-delete' && item.from.endsWith('/platform-files/agents.md'))
    expect(items.map(item => item.from.split('/')[0]).sort()).toEqual(['.agents', '.claude'])
    fs.mkdirSync(path.join(root, '.moluoxixi'))
    const owned: Record<string, string> = {}
    const trackedPaths = new Set<string>()
    for (const item of items) {
      const oldFile = path.join(root, item.from)
      expect(item.to).toBe(item.from.replace(/agents\.md$/, 'agent-files.md'))
      fs.mkdirSync(path.dirname(oldFile), { recursive: true })
      fs.writeFileSync(oldFile, original)
      if (scenario !== 'unowned')
        owned[item.from] = hash
      if (scenario !== 'missing') {
        fs.writeFileSync(path.join(root, item.to!), replacement)
        if (scenario !== 'new-edited')
          trackedPaths.add(item.to!)
      }
      expect(verifiedTemplateCopy(root, item, owned)).toBe(scenario === 'original')
    }
    saveHashes(root, owned)
    initializeHashes(root, { trackedPaths })
    for (const item of items) {
      const oldFile = path.join(root, item.from)
      const newFile = path.join(root, item.to!)
      if (scenario === 'original') {
        expect(fs.existsSync(oldFile)).toBe(false)
        expect(loadHashes(root)[item.to!]).toBe(hash)
      }
      else {
        expect(fs.readFileSync(oldFile, 'utf8')).toBe(original)
      }
      if (scenario !== 'missing')
        expect(fs.readFileSync(newFile, 'utf8')).toBe(replacement)
      else
        expect(fs.existsSync(newFile)).toBe(false)
    }
  })
})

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
      'assets/project-extension/AGENTS.md.tmpl',
      'assets/project-extension/bootstrap-prd.md',
      'assets/project-extension/knowledge/gitignore.txt',
      'assets/project-extension/knowledge/index.md',
      'assets/project-extension/knowledge/relations.json',
      'assets/project-extension/runtime/common/knowledge.py',
      'assets/project-extension/runtime/knowledge-hook.py',
      'assets/project-extension/runtime/knowledge.py',
      'assets/project-extension/skill/SKILL.md.tmpl',
      'assets/project-extension/skill/references/organization.md',
      'references/asset-layout.md',
      'references/platforms.md',
      'scripts/core/extension-backups.mjs',
      'scripts/core/extension-transaction.mjs',
      'scripts/core/hook-settings.mjs',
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

    expect(inventory.skills).toEqual(['init-project', ...inventory.common].sort())
    expect(walkFiles(stagedSkill)).toEqual([...walkFiles(skillRoot), 'scripts/airules-hosts.json'].sort())
    expect(fs.existsSync(path.join(stagedSkill, 'scripts', 'install-extension.mjs'))).toBe(true)
    expect(fs.existsSync(path.join(stagedSkill, 'scripts', 'localize-bootstrap.mjs'))).toBe(true)
    expect(fs.existsSync(path.join(stagedSkill, 'assets', 'project-extension', 'skill', 'SKILL.md.tmpl'))).toBe(true)
    expect(fs.existsSync(path.join(installedRole, 'moluoxixi.packages', 'core', 'package.json'))).toBe(true)
    expect(fs.existsSync(path.join(installedRole, 'moluoxixi.packages', 'cli', 'bin', 'moluoxixi.js'))).toBe(true)
    expect(fs.existsSync(path.join(installedRole, 'moluoxixi.packages', 'cli', 'src', 'templates'))).toBe(true)
    expect(fs.existsSync(path.join(installedRole, '.sync'))).toBe(false)
  }, 120_000)
})
