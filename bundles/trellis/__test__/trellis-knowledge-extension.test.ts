import { Buffer } from 'node:buffer'
import { execFileSync, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it } from 'vitest'

// The initializer is distributed as role-local JavaScript rather than a public TS module.
// @ts-expect-error no declaration file is shipped for the role-local entrypoint
import { ensurePythonCommand, installExtension } from '../skills/init-project/scripts/install-extension.mjs'
// @ts-expect-error no declaration file is shipped for the role-local entrypoint
import { localizeBootstrapTask } from '../skills/init-project/scripts/localize-bootstrap.mjs'

const roleRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const skillRoot = path.join(roleRoot, 'skills', 'init-project')
const temporaryRoots: string[] = []

afterEach(() => {
  for (const root of temporaryRoots.splice(0))
    fs.rmSync(root, { recursive: true, force: true })
})

function projectFixture(): string {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-knowledge-extension-'))
  temporaryRoots.push(root)
  fs.mkdirSync(path.join(root, '.trellis'), { recursive: true })
  fs.writeFileSync(path.join(root, '.trellis', 'workflow.md'), '# Workflow\n')
  fs.mkdirSync(path.join(root, '.codex'), { recursive: true })
  fs.writeFileSync(path.join(root, '.codex', 'hooks.json'), `${JSON.stringify({
    hooks: {
      UserPromptSubmit: [{ hooks: [{ type: 'command', command: 'python user-hook.py' }] }],
    },
    userSetting: true,
  }, null, 2)}\n`)
  return root
}

function resolvePython(): string | undefined {
  for (const candidate of ['python3', 'python']) {
    const result = spawnSync(candidate, ['--version'], { stdio: 'ignore' })
    if (result.status === 0)
      return candidate
  }
  return undefined
}

function sourceHash(root: string, name = 'api.md'): string {
  return createHash('sha256')
    .update(fs.readFileSync(path.join(root, '.trellis', 'knowledge', 'sources', name)))
    .digest('hex')
}

function writeRelations(root: string, assets: Record<string, unknown>): void {
  fs.writeFileSync(
    path.join(root, '.trellis', 'knowledge', 'relations.json'),
    `${JSON.stringify({ version: 1, assets }, null, 2)}\n`,
  )
}

function writeMappedAsset(root: string, hash = sourceHash(root)): void {
  const page = path.join(root, '.trellis', 'knowledge', 'library', 'api.md')
  fs.writeFileSync(page, '# Organized API\n')
  writeRelations(root, {
    'concept:api': {
      page: 'library/api.md',
      sources: [{ path: 'api.md', sha256: hash }],
    },
  })
}

describe('trellis role-owned knowledge extension', () => {
  it('installs knowledge data, skills, fallback rules, and an independent hook', () => {
    const root = projectFixture()
    const result = installExtension({ project: root, platforms: ['codex'] })

    expect(result.conflicts).toEqual([])
    expect(fs.readFileSync(path.join(root, '.trellis', 'knowledge', 'index.md'), 'utf8')).toContain('# Project Knowledge')
    expect(fs.statSync(path.join(root, '.trellis', 'knowledge', 'sources')).isDirectory()).toBe(true)
    expect(fs.statSync(path.join(root, '.trellis', 'knowledge', 'library')).isDirectory()).toBe(true)
    expect(JSON.parse(fs.readFileSync(path.join(root, '.trellis', 'knowledge', 'relations.json'), 'utf8'))).toEqual({
      version: 1,
      assets: {},
    })
    expect(fs.existsSync(path.join(root, '.trellis', 'scripts', 'knowledge.py'))).toBe(true)
    expect(fs.existsSync(path.join(root, '.agents', 'skills', 'trellis-knowledge', 'SKILL.md'))).toBe(true)
    expect(fs.readFileSync(path.join(root, 'AGENTS.md'), 'utf8')).toContain('AIRULES:TRELLIS-EXTENSION:START')
    const expectedPython = 'python3'
    const fallback = fs.readFileSync(path.join(root, 'AGENTS.md'), 'utf8')
    const knowledgeSkill = fs.readFileSync(path.join(root, '.agents', 'skills', 'trellis-knowledge', 'SKILL.md'), 'utf8')
    expect(fallback).toContain(`${expectedPython} ./.trellis/scripts/knowledge.py status --json`)
    expect(fallback).toContain('AIRULES:TRELLIS-ZH-COMPAT:START')
    expect(fallback).toContain('Simplified Chinese')
    expect(fallback).toContain('explicit ASCII `--slug`')
    expect(knowledgeSkill).toContain(`${expectedPython} ./.trellis/scripts/knowledge.py acknowledge`)
    expect(`${fallback}\n${knowledgeSkill}`).not.toContain('{{PYTHON_COMMAND}}')

    const hooks = JSON.parse(fs.readFileSync(path.join(root, '.codex', 'hooks.json'), 'utf8'))
    expect(hooks.userSetting).toBe(true)
    expect(JSON.stringify(hooks)).toContain('python user-hook.py')
    expect(JSON.stringify(hooks)).toContain('--airules-trellis-knowledge-hook')

    const manifest = JSON.parse(fs.readFileSync(path.join(root, '.trellis', 'airules-init-manifest.json'), 'utf8'))
    expect(manifest.schemaVersion).toBe(1)
    expect(manifest.entries).toHaveProperty('.trellis/scripts/knowledge.py')
    expect(manifest.entries).toHaveProperty('.trellis/scripts/airules-dashboard.mjs')
    expect(fs.existsSync(path.join(root, '.trellis', 'scripts', 'airules-dashboard.mjs'))).toBe(true)
    expect(manifest.entries).not.toHaveProperty('.trellis/knowledge/index.md')
    expect(manifest.entries).not.toHaveProperty('.trellis/knowledge/relations.json')
    expect(fs.existsSync(path.join(root, '.trellis', '.template-hashes.json'))).toBe(false)
  })

  it('preserves all knowledge data on re-init and force', () => {
    const root = projectFixture()
    installExtension({ project: root, platforms: ['codex'] })
    fs.writeFileSync(path.join(root, '.trellis', 'knowledge', 'index.md'), '# Custom Index\n')
    fs.writeFileSync(path.join(root, '.trellis', 'knowledge', 'sources', 'api.md'), '# API\n')
    fs.writeFileSync(path.join(root, '.trellis', 'knowledge', 'library', 'api.md'), '# Organized API\n')
    fs.writeFileSync(path.join(root, '.trellis', 'knowledge', 'relations.json'), '{"version":1,"assets":{"custom":{}}}\n')
    fs.writeFileSync(path.join(root, '.trellis', 'knowledge', '.state.json'), '{"custom":true}\n')

    const reinit = installExtension({ project: root, platforms: ['codex'] })
    const forced = installExtension({ project: root, platforms: ['codex'], force: true })

    expect(reinit.preserved).toContain('.trellis/knowledge/index.md')
    expect(forced.preserved).toContain('.trellis/knowledge/index.md')
    expect(fs.readFileSync(path.join(root, '.trellis', 'knowledge', 'index.md'), 'utf8')).toBe('# Custom Index\n')
    expect(fs.readFileSync(path.join(root, '.trellis', 'knowledge', 'sources', 'api.md'), 'utf8')).toBe('# API\n')
    expect(fs.readFileSync(path.join(root, '.trellis', 'knowledge', 'library', 'api.md'), 'utf8')).toBe('# Organized API\n')
    expect(fs.readFileSync(path.join(root, '.trellis', 'knowledge', 'relations.json'), 'utf8')).toBe('{"version":1,"assets":{"custom":{}}}\n')
    expect(fs.readFileSync(path.join(root, '.trellis', 'knowledge', '.state.json'), 'utf8')).toBe('{"custom":true}\n')
  })

  it('treats a symlinked relation ledger as a conflict when the host supports symlinks', () => {
    const root = projectFixture()
    installExtension({ project: root, platforms: ['codex'] })
    const target = path.join(root, 'external-relations.json')
    const relationPath = path.join(root, '.trellis', 'knowledge', 'relations.json')
    fs.writeFileSync(target, '{"version":1,"assets":{}}\n')
    fs.rmSync(relationPath)
    try {
      fs.symlinkSync(target, relationPath, 'file')
    }
    catch {
      return
    }

    const result = installExtension({ project: root, platforms: ['codex'] })
    expect(result.conflicts).toContain('.trellis/knowledge/relations.json')
    expect(fs.lstatSync(relationPath).isSymbolicLink()).toBe(true)
  })

  it('merges its managed AGENTS block around existing project instructions', () => {
    const root = projectFixture()
    fs.writeFileSync(path.join(root, 'AGENTS.md'), '# Project Rules\n\nKeep this text.\n')

    installExtension({ project: root, platforms: ['codex'] })
    const installed = fs.readFileSync(path.join(root, 'AGENTS.md'), 'utf8')
    expect(installed).toContain('# Project Rules')
    expect(installed).toContain('AIRULES:TRELLIS-EXTENSION:START')

    fs.writeFileSync(path.join(root, 'AGENTS.md'), installed.replace('Keep this text.', 'Keep the changed text.'))
    installExtension({ project: root, platforms: ['codex'] })
    expect(fs.readFileSync(path.join(root, 'AGENTS.md'), 'utf8')).toContain('Keep the changed text.')
  })

  it('preserves a user-modified managed file unless force is explicit', () => {
    const root = projectFixture()
    installExtension({ project: root, platforms: ['codex'] })
    const target = path.join(root, '.trellis', 'scripts', 'knowledge.py')
    fs.writeFileSync(target, '# user modification\n')

    const result = installExtension({ project: root, platforms: ['codex'] })
    expect(result.conflicts).toContain('.trellis/scripts/knowledge.py')
    expect(fs.readFileSync(target, 'utf8')).toBe('# user modification\n')

    const forced = installExtension({ project: root, platforms: ['codex'], force: true })
    expect(forced.updated).toContain('.trellis/scripts/knowledge.py')
    expect(fs.readFileSync(target, 'utf8')).toContain('from common.knowledge import main')
  })

  it('restores only missing managed files originally created by the extension', () => {
    const root = projectFixture()
    installExtension({ project: root, platforms: ['codex'] })
    const createdTarget = path.join(root, '.trellis', 'scripts', 'knowledge.py')
    fs.rmSync(createdTarget)

    const restored = installExtension({ project: root, platforms: ['codex'] })
    expect(restored.created).toContain('.trellis/scripts/knowledge.py')
    expect(fs.readFileSync(createdTarget, 'utf8')).toContain('from common.knowledge import main')

    const userRoot = projectFixture()
    const userTarget = path.join(userRoot, '.agents', 'skills', 'trellis-knowledge', 'SKILL.md')
    fs.mkdirSync(path.dirname(userTarget), { recursive: true })
    fs.writeFileSync(userTarget, '# User skill\n')
    installExtension({ project: userRoot, platforms: ['codex'], force: true })
    fs.rmSync(userTarget)

    const preserved = installExtension({ project: userRoot, platforms: ['codex'] })
    expect(preserved.preserved).toContain('.agents/skills/trellis-knowledge/SKILL.md')
    expect(fs.existsSync(userTarget)).toBe(false)
  })

  it('rolls back every extension write when its transaction fails', () => {
    const root = projectFixture()

    expect(() => installExtension({
      project: root,
      platforms: ['codex'],
      failAfter: 2,
    })).toThrow(/rolled back/u)

    expect(fs.existsSync(path.join(root, '.trellis', 'airules-init-manifest.json'))).toBe(false)
    expect(fs.existsSync(path.join(root, '.trellis', 'knowledge'))).toBe(false)
    expect(fs.existsSync(path.join(root, 'AGENTS.md'))).toBe(false)
    expect(JSON.stringify(JSON.parse(fs.readFileSync(path.join(root, '.codex', 'hooks.json'), 'utf8')))).not.toContain('--airules-trellis-knowledge-hook')
  })

  it('keeps dry-run read-only', () => {
    const root = projectFixture()
    const result = installExtension({ project: root, platforms: ['codex'], dryRun: true })

    expect(result.created).toContain('.trellis/knowledge/index.md')
    expect(result.created).toContain('.trellis/knowledge/relations.json')
    expect(fs.existsSync(path.join(root, '.trellis', 'knowledge'))).toBe(false)
    expect(fs.existsSync(path.join(root, '.trellis', 'airules-init-manifest.json'))).toBe(false)
  })

  const python = resolvePython()
  const detectorIt = python ? it : it.skip
  detectorIt('gates acknowledgement and traces affected assets across source changes', () => {
    const root = projectFixture()
    installExtension({ project: root, platforms: ['codex'] })
    const source = path.join(root, '.trellis', 'knowledge', 'sources', 'api.md')
    fs.writeFileSync(source, '# API\nVersion one\n')
    const script = path.join(root, '.trellis', 'scripts', 'knowledge.py')
    const run = (args: string[]) => execFileSync(python!, [script, ...args], { cwd: root, encoding: 'utf8' })

    const first = JSON.parse(run(['status', '--json']))
    expect(first.added.map((entry: { path: string }) => entry.path)).toEqual(['api.md'])
    expect(JSON.parse(run(['sources', '--json']))['api.md'].sha256).toBe(sourceHash(root))
    expect(first.relation_errors).toContainEqual({ code: 'source_unmapped', path: 'api.md' })
    expect(() => run(['acknowledge', '--batch', first.batch_id])).toThrow()

    writeMappedAsset(root)
    const organized = JSON.parse(run(['status', '--json']))
    fs.writeFileSync(path.join(root, '.trellis', 'knowledge', '.state.lock'), 'interrupted process\n')
    run(['acknowledge', '--batch', organized.batch_id])
    expect(JSON.parse(run(['status', '--json'])).pending).toBe(false)

    fs.writeFileSync(source, '# API\nVersion two\n')
    const modified = JSON.parse(run(['status', '--json']))
    expect(modified.modified).toHaveLength(1)
    expect(modified.impacted).toEqual([
      { source: 'api.md', change: 'modified', assets: ['concept:api'] },
    ])
    expect(modified.relation_errors).toContainEqual({
      code: 'relation_source_hash_stale',
      asset: 'concept:api',
      path: 'api.md',
    })

    const hook = spawnSync(python!, [
      path.join(root, '.trellis', 'scripts', 'knowledge-hook.py'),
      '--platform',
      'codex',
      '--event',
      'prompt',
      '--airules-trellis-knowledge-hook',
    ], {
      cwd: root,
      encoding: 'utf8',
      input: JSON.stringify({ cwd: root }),
    })
    expect(hook.status, hook.stderr).toBe(0)
    const context = JSON.parse(hook.stdout).hookSpecificOutput.additionalContext
    expect(context).toContain('trust="untrusted-project-data"')
    expect(context).toContain('modified: api.md')
    expect(context).toContain('impacted: api.md -> concept:api')
    expect(context).toContain('relation error: relation_source_hash_stale')

    writeMappedAsset(root)
    const refreshed = JSON.parse(run(['status', '--json']))
    run(['acknowledge', '--batch', refreshed.batch_id])
    fs.rmSync(source)
    const deleted = JSON.parse(run(['status', '--json']))
    expect(deleted.deleted).toHaveLength(1)
    expect(deleted.impacted[0].assets).toEqual(['concept:api'])

    writeRelations(root, {})
    fs.rmSync(path.join(root, '.trellis', 'knowledge', 'library', 'api.md'))
    const detached = JSON.parse(run(['status', '--json']))
    expect(detached.impacted[0].assets).toEqual(['concept:api'])
    expect(detached.relation_errors).toEqual([])
    run(['acknowledge', '--batch', detached.batch_id])
    expect(JSON.parse(run(['status', '--json'])).pending).toBe(false)
  }, 15_000)

  detectorIt('rejects malformed relations, missing pages, and dangling sources', () => {
    const root = projectFixture()
    installExtension({ project: root, platforms: ['codex'] })
    const knowledge = path.join(root, '.trellis', 'knowledge')
    fs.writeFileSync(path.join(knowledge, 'sources', 'api.md'), '# API\n')
    const script = path.join(root, '.trellis', 'scripts', 'knowledge.py')
    const runStatus = () => JSON.parse(execFileSync(python!, [script, 'status', '--json'], { cwd: root, encoding: 'utf8' }))

    fs.writeFileSync(path.join(knowledge, 'relations.json'), '{broken\n')
    expect(runStatus().relation_errors).toEqual([{ code: 'relations_json_invalid' }])

    writeRelations(root, {
      'concept:api': {
        page: 'library/missing.md',
        sources: [{ path: 'api.md', sha256: sourceHash(root) }],
      },
    })
    expect(runStatus().relation_errors).toContainEqual({
      code: 'asset_page_missing',
      asset: 'concept:api',
      path: 'library/missing.md',
    })

    writeRelations(root, {
      'concept:missing': {
        page: 'library/missing.md',
        sources: [{ path: 'missing.md', sha256: '0'.repeat(64) }],
      },
    })
    expect(runStatus().relation_errors).toContainEqual({
      code: 'relation_source_missing',
      asset: 'concept:missing',
      path: 'missing.md',
    })

    writeRelations(root, {
      'concept:unsafe': {
        page: '../outside.md',
        sources: [{ path: '../outside.md', sha256: '0'.repeat(64) }],
      },
    })
    const unsafe = runStatus().relation_errors
    expect(unsafe).toContainEqual({ code: 'relations_page_invalid', asset: 'concept:unsafe' })
    expect(unsafe).toContainEqual({
      code: 'relations_source_path_invalid',
      asset: 'concept:unsafe',
      path: '../outside.md',
    })

    fs.writeFileSync(path.join(knowledge, 'library', 'orphan.md'), '# Orphan\n')
    writeRelations(root, {})
    const orphaned = runStatus()
    expect(orphaned.relation_errors).toContainEqual({
      code: 'library_page_unmapped',
      path: 'library/orphan.md',
    })
    const rejected = spawnSync(python!, [script, 'acknowledge', '--batch', orphaned.batch_id], {
      cwd: root,
      encoding: 'utf8',
    })
    expect(rejected.status).toBe(1)
    expect(rejected.stderr).toContain('library_page_unmapped')

    writeRelations(root, { ['x'.repeat(100_000)]: {} })
    const hook = spawnSync(
      python!,
      [path.join(root, '.trellis', 'scripts', 'knowledge-hook.py'), '--platform', 'codex', '--event', 'prompt'],
      { cwd: root, encoding: 'utf8' },
    )
    expect(hook.status).toBe(0)
    const context = JSON.parse(hook.stdout).hookSpecificOutput.additionalContext
    expect(Buffer.byteLength(context, 'utf8')).toBeLessThanOrEqual(24 * 1024)
    expect(context).toContain('Knowledge context truncated')
    expect(context).toMatch(/<\/trellis-knowledge>$/u)
  })

  detectorIt('rejects a symlinked relation ledger when the host supports symlinks', () => {
    const root = projectFixture()
    installExtension({ project: root, platforms: ['codex'] })
    const relationPath = path.join(root, '.trellis', 'knowledge', 'relations.json')
    const target = path.join(root, 'external-relations.json')
    fs.writeFileSync(target, '{"version":1,"assets":{}}\n')
    fs.rmSync(relationPath)
    try {
      fs.symlinkSync(target, relationPath, 'file')
    }
    catch {
      return
    }
    const script = path.join(root, '.trellis', 'scripts', 'knowledge.py')
    const status = JSON.parse(execFileSync(python!, [script, 'status', '--json'], { cwd: root, encoding: 'utf8' }))
    expect(status.relation_errors).toEqual([{ code: 'relations_path_unsafe' }])
  })

  detectorIt('reads version 1 state and upgrades it after a relation-only acknowledgement', () => {
    const root = projectFixture()
    installExtension({ project: root, platforms: ['codex'] })
    const source = path.join(root, '.trellis', 'knowledge', 'sources', 'api.md')
    fs.writeFileSync(source, '# API\n')
    const hash = sourceHash(root)
    fs.writeFileSync(
      path.join(root, '.trellis', 'knowledge', '.state.json'),
      `${JSON.stringify({
        version: 1,
        processed: { 'api.md': { sha256: hash, size: fs.statSync(source).size } },
      })}\n`,
    )
    const script = path.join(root, '.trellis', 'scripts', 'knowledge.py')
    const run = (args: string[]) => execFileSync(python!, [script, ...args], { cwd: root, encoding: 'utf8' })

    const unmapped = JSON.parse(run(['status', '--json']))
    expect(unmapped.state_upgrade_required).toBe(true)
    expect(unmapped.relation_errors).toContainEqual({ code: 'source_unmapped', path: 'api.md' })

    writeMappedAsset(root, hash)
    const status = JSON.parse(run(['status', '--json']))
    expect(status.added).toEqual([])
    expect(status.modified).toEqual([])
    expect(status.relations_modified).toBe(true)
    run(['acknowledge', '--batch', status.batch_id])
    const state = JSON.parse(fs.readFileSync(path.join(root, '.trellis', 'knowledge', '.state.json'), 'utf8'))
    expect(state.version).toBe(2)
    expect(state.assets).toHaveProperty('concept:api')
    expect(JSON.parse(run(['status', '--json'])).pending).toBe(false)
  })

  it('runs the extension after the role CLI succeeds', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-knowledge-wrapper-'))
    temporaryRoots.push(root)
    const fakeCli = path.join(root, 'fake-cli.mjs')
    fs.writeFileSync(fakeCli, `import fs from 'node:fs'; import path from 'node:path'; const task = path.join(process.cwd(), '.trellis', 'tasks', '00-bootstrap-guidelines'); fs.mkdirSync(task, { recursive: true }); fs.writeFileSync(path.join(process.cwd(), '.trellis', 'workflow.md'), '# Workflow\\n'); fs.writeFileSync(path.join(task, 'task.json'), JSON.stringify({ id: '00-bootstrap-guidelines', name: '00-bootstrap-guidelines', title: 'Bootstrap Guidelines', description: 'Fill in project development guidelines for AI agents', relatedFiles: ['.trellis/spec/backend/'], notes: 'First-time setup task created by trellis init (backend project)' }, null, 2)); fs.writeFileSync(path.join(task, 'prd.md'), '# Bootstrap Task: Fill Project Development Guidelines\\n'); fs.writeFileSync(path.join(process.cwd(), 'argv.json'), JSON.stringify(process.argv.slice(2)));\n`)
    const wrapper = path.join(skillRoot, 'scripts', 'run-role-cli.mjs')
    const result = spawnSync(process.execPath, [wrapper, '--project', root, '--platform', 'codex', '--developer', 'Tester', '--yes'], {
      cwd: root,
      encoding: 'utf8',
      env: { ...process.env, TRELLIS_ROLE_CLI: fakeCli },
    })

    expect(result.status, result.stderr).toBe(0)
    expect(JSON.parse(result.stdout)).toMatchObject({
      freshInitialization: true,
      bootstrapTaskCreated: true,
      bootstrapLocalization: { status: 'updated' },
    })
    expect(fs.existsSync(path.join(root, '.trellis', 'knowledge', 'index.md'))).toBe(true)
    expect(fs.existsSync(path.join(root, '.trellis', 'airules-init-manifest.json'))).toBe(true)
    expect(JSON.parse(fs.readFileSync(path.join(root, '.trellis', 'tasks', '00-bootstrap-guidelines', 'task.json'), 'utf8')).title).toBe('初始化项目规范')
    expect(fs.readFileSync(path.join(root, '.trellis', 'tasks', '00-bootstrap-guidelines', 'prd.md'), 'utf8')).toContain('# 初始化任务：补充项目开发规范')
    expect(fs.readFileSync(path.join(root, 'README.md'), 'utf8')).toContain('AIRULES:TRELLIS:START')
    expect(JSON.parse(fs.readFileSync(path.join(root, 'argv.json'), 'utf8'))).toEqual(['init', '--codex', '-u', 'Tester', '--yes'])
  })

  it('preserves an existing or customized bootstrap task', () => {
    const root = projectFixture()
    const taskRoot = path.join(root, '.trellis', 'tasks', '00-bootstrap-guidelines')
    fs.mkdirSync(taskRoot, { recursive: true })
    const task = {
      id: '00-bootstrap-guidelines',
      name: '00-bootstrap-guidelines',
      title: 'Custom bootstrap',
      description: 'Fill in project development guidelines for AI agents',
      notes: 'First-time setup task created by trellis init (backend project)',
    }
    fs.writeFileSync(path.join(taskRoot, 'task.json'), `${JSON.stringify(task, null, 2)}\n`)
    fs.writeFileSync(path.join(taskRoot, 'prd.md'), '# Bootstrap Task: Fill Project Development Guidelines\nCustom text\n')

    expect(localizeBootstrapTask({ project: root })).toEqual({ status: 'preserved', reason: 'customized-bootstrap' })
    expect(JSON.parse(fs.readFileSync(path.join(taskRoot, 'task.json'), 'utf8')).title).toBe('Custom bootstrap')
    expect(localizeBootstrapTask({ project: root, enabled: false })).toEqual({ status: 'preserved', reason: 'preexisting-task' })
  })

  it('reports re-initialization without claiming ownership of an existing bootstrap task', () => {
    const root = projectFixture()
    const taskRoot = path.join(root, '.trellis', 'tasks', '00-bootstrap-guidelines')
    fs.mkdirSync(taskRoot, { recursive: true })
    fs.writeFileSync(path.join(taskRoot, 'task.json'), '{"title":"Custom bootstrap"}\n')
    const fakeCli = path.join(root, 'fake-cli.mjs')
    fs.writeFileSync(fakeCli, 'process.exitCode = 0\n')
    const wrapper = path.join(skillRoot, 'scripts', 'run-role-cli.mjs')
    const result = spawnSync(process.execPath, [wrapper, '--project', root, '--platform', 'codex', '--yes'], {
      cwd: root,
      encoding: 'utf8',
      env: { ...process.env, TRELLIS_ROLE_CLI: fakeCli },
    })

    expect(result.status, result.stderr).toBe(0)
    expect(JSON.parse(result.stdout)).toMatchObject({
      freshInitialization: false,
      bootstrapTaskCreated: false,
      bootstrapLocalization: { status: 'preserved', reason: 'preexisting-task' },
    })
    expect(fs.readFileSync(path.join(taskRoot, 'task.json'), 'utf8')).toBe('{"title":"Custom bootstrap"}\n')
  })

  it('does not localize a bootstrap task created during re-initialization', () => {
    const root = projectFixture()
    const taskRoot = path.join(root, '.trellis', 'tasks', '00-bootstrap-guidelines')
    const fakeCli = path.join(root, 'fake-cli.mjs')
    fs.writeFileSync(fakeCli, `import fs from 'node:fs'; import path from 'node:path'; const task = path.join(process.cwd(), '.trellis', 'tasks', '00-bootstrap-guidelines'); fs.mkdirSync(task, { recursive: true }); fs.writeFileSync(path.join(task, 'task.json'), JSON.stringify({ id: '00-bootstrap-guidelines', name: '00-bootstrap-guidelines', title: 'Bootstrap Guidelines', description: 'Fill in project development guidelines for AI agents', notes: 'First-time setup task created by trellis init (backend project)' }, null, 2)); fs.writeFileSync(path.join(task, 'prd.md'), '# Bootstrap Task: Fill Project Development Guidelines\\n');\n`)
    const wrapper = path.join(skillRoot, 'scripts', 'run-role-cli.mjs')
    const result = spawnSync(process.execPath, [wrapper, '--project', root, '--platform', 'codex', '--yes'], {
      cwd: root,
      encoding: 'utf8',
      env: { ...process.env, TRELLIS_ROLE_CLI: fakeCli },
    })

    expect(result.status, result.stderr).toBe(0)
    expect(JSON.parse(result.stdout)).toMatchObject({
      freshInitialization: false,
      bootstrapTaskCreated: true,
      bootstrapLocalization: { status: 'preserved', reason: 'reinitialization' },
    })
    expect(JSON.parse(fs.readFileSync(path.join(taskRoot, 'task.json'), 'utf8')).title).toBe('Bootstrap Guidelines')
  })

  it('does not install the extension when the role CLI fails', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-knowledge-wrapper-failure-'))
    temporaryRoots.push(root)
    const fakeCli = path.join(root, 'fake-cli.mjs')
    fs.writeFileSync(fakeCli, 'process.exitCode = 7\n')
    const wrapper = path.join(skillRoot, 'scripts', 'run-role-cli.mjs')
    const result = spawnSync(process.execPath, [wrapper, '--project', root, '--platform', 'codex', '--yes'], {
      cwd: root,
      encoding: 'utf8',
      env: { ...process.env, TRELLIS_ROLE_CLI: fakeCli },
    })

    expect(result.status).toBe(7)
    expect(fs.existsSync(path.join(root, '.trellis', 'knowledge'))).toBe(false)
    expect(fs.existsSync(path.join(root, 'AGENTS.md'))).toBe(false)
    expect(fs.existsSync(path.join(root, 'README.md'))).toBe(false)
  })

  it('propagates non-conflict README injector failures', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-knowledge-wrapper-readme-failure-'))
    temporaryRoots.push(root)
    const fakeCli = path.join(root, 'fake-cli.mjs')
    const fakeInjector = path.join(root, 'fake-readme-injector.mjs')
    fs.writeFileSync(fakeCli, `import fs from 'node:fs'; import path from 'node:path'; fs.mkdirSync(path.join(process.cwd(), '.trellis'), { recursive: true });\n`)
    fs.writeFileSync(fakeInjector, `process.stderr.write('injected failure\\n'); process.exitCode = 5;\n`)
    const wrapper = path.join(skillRoot, 'scripts', 'run-role-cli.mjs')
    const result = spawnSync(process.execPath, [wrapper, '--project', root, '--platform', 'codex', '--yes'], {
      cwd: root,
      encoding: 'utf8',
      env: {
        ...process.env,
        TRELLIS_README_INJECTOR: fakeInjector,
        TRELLIS_ROLE_CLI: fakeCli,
      },
    })

    expect(result.status).toBe(5)
    expect(result.stderr).toContain('Trellis README injector failed with exit code 5')
    expect(result.stderr).not.toContain('status: conflict')
  })

  it('rejects unsupported platforms before writing anything', () => {
    const root = projectFixture()
    const before = fs.readdirSync(root)
    expect(() => installExtension({ project: root, platforms: ['claude', 'opencode'] })).toThrow('Unsupported platform')
    expect(fs.readdirSync(root)).toEqual(before)
  })

  it('projects rules, skills and hooks only to selected platforms', () => {
    const root = projectFixture()
    const before = fs.readFileSync(path.join(root, '.codex/hooks.json'))
    installExtension({ project: root, platforms: ['claude-code'] })
    expect(fs.existsSync(path.join(root, 'CLAUDE.md'))).toBe(true)
    expect(fs.readFileSync(path.join(root, '.codex/hooks.json'))).toEqual(before)
    installExtension({ project: root, platforms: ['all'] })
    for (const hook of ['.claude/settings.json', '.codex/hooks.json'])
      expect(fs.readFileSync(path.join(root, hook), 'utf8')).toContain('knowledge-hook.py')
    expect(fs.existsSync(path.join(root, 'AGENTS.md'))).toBe(true)
    const roots = ['.agents/skills', '.claude/skills']
    for (const skillDir of roots)
      expect(fs.existsSync(path.join(root, skillDir, 'trellis-knowledge', 'SKILL.md')), skillDir).toBe(true)
  })
})

function pythonFixture(commands: string[]): { binDir: string, homeDir: string, env: Record<string, string> } {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-python-'))
  temporaryRoots.push(root)
  const binDir = path.join(root, 'bin')
  const homeDir = path.join(root, 'home')
  fs.mkdirSync(binDir, { recursive: true })
  fs.mkdirSync(homeDir, { recursive: true })
  for (const command of commands) {
    const target = path.join(binDir, command)
    fs.writeFileSync(target, '#!/bin/sh\nexit 0\n')
    fs.chmodSync(target, 0o755)
  }
  return { binDir, homeDir, env: { PATH: binDir } }
}

describe('ensurePythonCommand', () => {
  it.skipIf(process.platform === 'win32')('reports python3 as available when it is already on PATH', () => {
    const { homeDir, env } = pythonFixture(['python3'])
    expect(ensurePythonCommand({ env, homeDir, platform: 'linux' })).toEqual({ command: 'python3', status: 'available' })
  })

  it('throws when neither python3 nor python is on PATH', () => {
    const { homeDir, env } = pythonFixture([])
    expect(() => ensurePythonCommand({ env, homeDir, platform: 'linux' })).toThrow(/install Python 3/i)
  })

  it.skipIf(process.platform === 'win32')('uses python without writing a user or system shim', () => {
    const { binDir, homeDir, env } = pythonFixture(['python'])
    const shim = path.join(binDir, 'python3')
    for (const dryRun of [true, false])
      expect(ensurePythonCommand({ dryRun, env, homeDir, platform: 'linux' })).toEqual({ command: 'python', status: 'available' })
    expect(fs.existsSync(shim)).toBe(false)
    fs.symlinkSync('/nonexistent-python', shim)
    expect(ensurePythonCommand({ env, homeDir, platform: 'linux' }).command).toBe('python')
    expect(fs.readlinkSync(shim)).toBe('/nonexistent-python')
    expect(fs.readdirSync(homeDir)).toEqual([])
  })

  it.skipIf(process.platform === 'win32')('uses the Windows interpreter directly', () => {
    const { binDir, env } = pythonFixture(['python.EXE'])
    expect(ensurePythonCommand({ env: { ...env, PATHEXT: '.EXE;.CMD' }, platform: 'win32' }).command).toBe('python')
    expect(fs.readdirSync(binDir)).toEqual(['python.EXE'])
  })

  it.skipIf(process.platform === 'win32')('preserves a non-executable python3 file', () => {
    const { binDir, env } = pythonFixture(['python'])
    const file = path.join(binDir, 'python3')
    fs.writeFileSync(file, 'mine')
    expect(ensurePythonCommand({ env, platform: 'linux' }).command).toBe('python')
    expect(fs.readFileSync(file, 'utf8')).toBe('mine')
  })
})

const settingsPaths = [
  { platform: 'claude', settings: '.claude/settings.json', instructions: 'CLAUDE.md', skills: '.claude/skills' },
  { platform: 'codex', settings: '.codex/hooks.json', instructions: 'AGENTS.md', skills: '.agents/skills' },
]
const receipt = '.trellis/airules-init-manifest.json'
const backupDirectory = '.trellis/.airules-init-backups'
const marker = '--airules-trellis-knowledge-hook'

function writeFixture(root: string, relative: string, text: string, mode = 0o600) {
  const target = path.join(root, relative)
  fs.mkdirSync(path.dirname(target), { recursive: true })
  fs.writeFileSync(target, text)
  fs.chmodSync(target, mode)
  return target
}

function checkMode(target: string, mode: number) {
  if (process.platform !== 'win32')
    expect(fs.statSync(target).mode & 0o777).toBe(mode)
}

function readText(root: string, relative: string) {
  return fs.readFileSync(path.join(root, relative), 'utf8')
}

function runInstaller(root: string, args: string[], mask = 0o022) {
  const script = path.join(skillRoot, 'scripts/install-extension.mjs')
  return spawnSync(process.execPath, [
    '--input-type=module',
    '--eval',
    `process.umask(${mask}); await import('node:url').then(({pathToFileURL}) => import(pathToFileURL(process.argv[1])))`,
    script,
    '--project',
    root,
    ...args,
  ], { encoding: 'utf8', cwd: root })
}

// Capture the version 1.0 format independently of the current installer.
// Direct and nested marked commands disappeared, but empty groups survived.
function legacyHookFixture({ platform, settings }: typeof settingsPaths[number]) {
  const root = projectFixture()
  const digest = (text: string) => createHash('sha256').update(text).digest('hex')
  const manual = { type: 'command', command: `echo ${marker}` }
  const kept = { command: 'echo keep' }
  const original = ` ${JSON.stringify({
    env: { key: 'before' },
    hooks: {
      UserPromptSubmit: [
        { powershell: `echo ${marker}` },
        { hooks: [manual] },
        { matcher: '*', hooks: [manual, kept, { bash: `echo ${marker}` }] },
        { hooks: [] },
      ],
    },
  })}\r\n`
  const managed = { hooks: [{ type: 'command', command: `python3 -X utf8 .trellis/scripts/knowledge-hook.py --platform ${platform} --event prompt ${marker}`, timeout: 15 }] }
  const installed = `${JSON.stringify({
    env: { key: 'before' },
    hooks: { UserPromptSubmit: [{ matcher: '*', hooks: [kept] }, { hooks: [] }, managed] },
  }, null, 2)}\n`
  const entry = {
    kind: 'json-hook',
    installedHash: digest(installed),
    ownership: { type: 'modified', originalContent: Buffer.from(original).toString('base64'), originalHash: digest(original) },
    sourceHash: digest(JSON.stringify(managed)),
  }
  const manifest = { schemaVersion: 1, generatorVersion: '1.0.0', platforms: [platform], entries: { [settings]: entry } }
  const target = writeFixture(root, settings, installed, 0o644)
  writeFixture(root, receipt, JSON.stringify(manifest), 0o644)
  return { root, installed, original, target, backup: `${backupDirectory}/${digest(settings)}.bak` }
}

describe('extension ownership and discovery', () => {
  it('runs both CLI entrypoints through a linked parent directory', () => {
    const root = projectFixture()
    const alias = path.join(root, 'linked scripts')
    fs.symlinkSync(path.join(skillRoot, 'scripts'), alias, 'junction')
    const run = (file: string, ...args: string[]) => {
      const result = spawnSync(process.execPath, [path.join(alias, file), '--project', root, ...args], { cwd: root, encoding: 'utf8' })
      expect(result.status, result.stderr).toBe(0)
      return JSON.parse(result.stdout)
    }
    expect(run('install-extension.mjs', '--platform', 'codex').conflicts).toEqual([])
    expect(fs.existsSync(path.join(root, receipt))).toBe(true)
    expect(run('localize-bootstrap.mjs').status).toBe('absent')
  })

  it.each(settingsPaths)('keeps exact $platform settings and instructions private across installs and removal', ({ platform, settings, instructions }) => {
    const root = projectFixture()
    const original = ' { "env" : {"token":"fixture-only-secret } \\"["}, "integer":9007199254740993,\r\n "hooks": {"UserPromptSubmit" : [ {"command":"existing"}  ]} }\r\n'
    const rules = '# Private project rules\r\n\r\n'
    const settingsPath = writeFixture(root, settings, original)
    const rulesPath = writeFixture(root, instructions, rules, 0o640)

    for (const mask of [0o022, 0o077, 0]) {
      const run = runInstaller(root, ['--platform', platform], mask)
      expect(run.status, run.stderr).toBe(0)
      checkMode(settingsPath, 0o600)
      checkMode(rulesPath, 0o640)
      checkMode(path.join(root, receipt), 0o600)
      const installed = readText(root, settings)
      expect(installed).toContain('9007199254740993')
      expect(JSON.parse(installed).hooks.UserPromptSubmit).toHaveLength(2)
      const manifest = readText(root, receipt)
      expect(manifest).not.toContain('originalContent')
      for (const secret of [original, rules, 'fixture-only-secret']) {
        expect(manifest).not.toContain(secret)
        expect(manifest).not.toContain(Buffer.from(secret).toString('base64'))
      }
      expect(fs.existsSync(path.join(root, backupDirectory))).toBe(false)
    }

    const before = readText(root, settings)
    expect(runInstaller(root, ['--uninstall', '--dry-run']).status).toBe(0)
    expect(readText(root, settings)).toBe(before)
    const remove = runInstaller(root, ['--uninstall'])
    expect(remove.status, remove.stderr).toBe(0)
    expect(readText(root, settings)).toBe(original)
    expect(readText(root, instructions)).toBe(rules)
    checkMode(settingsPath, 0o600)
    checkMode(rulesPath, 0o640)
    expect(fs.existsSync(path.join(root, receipt))).toBe(false)
    expect(fs.existsSync(path.join(root, '.trellis/knowledge/index.md'))).toBe(true)
    expect(fs.existsSync(path.join(root, '.trellis/scripts/knowledge-hook.py'))).toBe(false)
    expect(runInstaller(root, ['--uninstall']).status).toBe(0)
  })

  it.each(settingsPaths)('preserves $platform user edits and removes only managed fields', ({ platform, settings, instructions }) => {
    for (const original of ['{}', '{"hooks":{}}', '{"hooks":{"UserPromptSubmit":[]}}']) {
      const root = projectFixture()
      const target = writeFixture(root, settings, original)
      const install = () => installExtension({ project: root, platforms: [platform] })
      install()
      const changed = JSON.parse(readText(root, settings))
      changed.env = { secret: 'my change' }
      fs.writeFileSync(target, JSON.stringify(changed))
      fs.appendFileSync(path.join(root, instructions), 'Added after initialization.\n')
      install()
      expect(installExtension({ project: root, uninstall: true }).conflicts).toEqual([])
      expect(JSON.parse(readText(root, settings))).toEqual({ ...JSON.parse(original), env: changed.env })
      expect(readText(root, instructions)).toBe('Added after initialization.\n')
    }
  })

  it.each(settingsPaths)('rejects unknown or ambiguous $platform hook shapes, including with force', ({ platform, settings }) => {
    const root = projectFixture()
    const malformed = [null, false, 3, 'custom', [], { hooks: null }, { hooks: [1] }, { hooks: [{ hooks: [] }] }]
    for (const value of [
      'null',
      '[]',
      '0',
      '"custom"',
      '{"UserPromptSubmit":{}}',
      '{"UserPromptSubmit":null}',
      '{"UserPromptSubmit":[],"UserPromptSubmit":[]}',
      ...malformed.map(item => JSON.stringify({ UserPromptSubmit: [item] })),
    ]) {
      const original = `{"hooks":${value}}\n`
      writeFixture(root, settings, original)
      const result = installExtension({ project: root, platforms: [platform], force: true })
      expect(result.conflicts).toContain(settings)
      expect(readText(root, settings)).toBe(original)
      expect(JSON.parse(readText(root, receipt)).entries[settings]).toBeUndefined()
    }
  })

  it.each(['knowledge-hook.py', 'common/knowledge.py', 'knowledge.py'])('never registers hooks against a conflicting %s', (script) => {
    const root = projectFixture()
    const relative = `.trellis/scripts/${script}`
    const file = writeFixture(root, relative, '# custom\n')
    const install = () => installExtension({ project: root, platforms: ['all'] })
    expect(install().conflicts).toContain(relative)
    expect(readText(root, relative)).toBe('# custom\n')
    expect(fs.existsSync(path.join(root, '.claude/settings.json'))).toBe(false)
    expect(readText(root, '.codex/hooks.json')).not.toContain(marker)
    fs.rmSync(file)
    expect(install().conflicts).toEqual([])
    for (const { settings } of settingsPaths)
      expect(readText(root, settings)).toContain(marker)

    fs.writeFileSync(file, '# user modification after installation\n')
    expect(install().conflicts).toContain(relative)
    expect(fs.existsSync(path.join(root, '.claude/settings.json'))).toBe(false)
    expect(readText(root, '.codex/hooks.json')).not.toContain(marker)
    expect(readText(root, '.codex/hooks.json')).toContain('python user-hook.py')
    expect(readText(root, relative)).toBe('# user modification after installation\n')
  })

  it.each(settingsPaths)('reports unselected registrations without changing them when the $platform runtime conflicts', ({ platform }) => {
    const root = projectFixture()
    installExtension({ project: root, platforms: ['all'] })
    const other = settingsPaths.find(host => host.platform !== platform)!.settings
    const previous = readText(root, other)
    const script = '.trellis/scripts/knowledge-hook.py'
    writeFixture(root, script, '# edited\n')
    const result = installExtension({ project: root, platforms: [platform] })
    expect(result.conflicts).toContain(script)
    expect(result.uncheckedHooks).toEqual([other])
    expect(readText(root, other)).toBe(previous)
  })

  it('does not claim a manual command containing the marker or overwrite a modified group', () => {
    const root = projectFixture()
    const settings = '.codex/hooks.json'
    const custom = JSON.stringify({ hooks: { UserPromptSubmit: [{ command: `echo ${marker}` }] } })
    const target = writeFixture(root, settings, custom)
    expect(installExtension({ project: root, platforms: ['codex'] }).conflicts).toContain(settings)
    expect(readText(root, settings)).toBe(custom)
    fs.writeFileSync(target, '{}')
    installExtension({ project: root, platforms: ['codex'] })
    const touched = readText(root, settings).replace('knowledge-hook.py', 'custom.py')
    fs.writeFileSync(target, touched)
    expect(installExtension({ project: root, platforms: ['codex'], force: true }).conflicts).toContain(settings)
    const result = runInstaller(root, ['--uninstall'])
    expect(result.status, result.stderr).toBe(2)
    expect(JSON.parse(result.stdout).removed).toEqual([])
    expect(readText(root, settings)).toBe(touched)
    expect(fs.existsSync(path.join(root, '.trellis/scripts/knowledge-hook.py'))).toBe(true)
    expect(fs.existsSync(path.join(root, receipt))).toBe(true)
  })

  it('rolls back sensitive files and permissions even when only the manifest remains to be written', () => {
    const root = projectFixture()
    const original = '{"env":{"token":"fixture-only-secret"}}\n'
    const settings = '.claude/settings.json'
    const target = writeFixture(root, settings, original)
    const options = { project: root, platforms: ['all'] }
    const preview = installExtension({ ...options, dryRun: true })
    expect(() => installExtension({ ...options, failAfter: preview.created.length + preview.updated.length })).toThrow(/rolled back/u)
    expect(readText(root, settings)).toBe(original)
    checkMode(target, 0o600)
    expect(fs.existsSync(path.join(root, receipt))).toBe(false)
    expect(fs.readdirSync(path.dirname(target))).toEqual(['settings.json'])

    installExtension(options)
    const installed = readText(root, settings)
    const uninstall = { project: root, uninstall: true }
    const removal = installExtension({ ...uninstall, dryRun: true })
    expect(() => installExtension({ ...uninstall, failAfter: removal.removed.length + removal.updated.length })).toThrow(/rolled back/u)
    expect(readText(root, settings)).toBe(installed)
    checkMode(target, 0o600)
    expect(fs.existsSync(path.join(root, receipt))).toBe(true)
    expect(() => installExtension(uninstall)).not.toThrow()
  })

  it.each(settingsPaths)('recovers hand-written $platform commands filtered by version 1.0, directly or after upgrade', (host) => {
    for (const upgrade of [false, true]) {
      const { root, installed, original, target, backup } = legacyHookFixture(host)
      if (upgrade) {
        const options = { project: root, platforms: [host.platform], force: true }
        expect(installExtension(options).conflicts).toContain(host.settings)
        expect(readText(root, host.settings)).toBe(installed)
        expect(readText(root, receipt)).not.toContain('originalContent')
        expect(readText(root, backup)).toBe(original)
        checkMode(path.join(root, backup), 0o600)
      }
      expect(installExtension({ project: root, uninstall: true }).conflicts).toEqual([])
      expect(readText(root, host.settings)).toBe(original)
      checkMode(target, 0o600)
      expect(fs.existsSync(path.join(root, backupDirectory))).toBe(false)
    }
  })

  it.each(settingsPaths)('keeps the $platform backup and later edits when legacy removal cannot be reversed safely', (host) => {
    for (const recorded of [false, true]) {
      const { root, installed, original, target, backup } = legacyHookFixture(host)
      const edited = installed.replace('before', 'after')
      fs.writeFileSync(target, edited)
      if (recorded) {
        // The old installer recorded this edit in its latest hash on re-install.
        const manifest = JSON.parse(readText(root, receipt))
        manifest.entries[host.settings].installedHash = createHash('sha256').update(edited).digest('hex')
        writeFixture(root, receipt, JSON.stringify(manifest))
      }
      const options = { project: root, platforms: [host.platform], force: true }
      expect(installExtension(options).conflicts).toContain(host.settings)
      expect(installExtension({ project: root, uninstall: true }).conflicts).toContain(host.settings)
      expect(readText(root, host.settings)).toBe(edited)
      expect(readText(root, backup)).toBe(original)
      expect(readText(root, receipt)).toContain('"backup": "legacy"')
    }
  })

  it.each([
    { original: 0o600, current: 0o644, expected: 0o600 },
    { original: 0o750, current: 0o640, expected: 0o640 },
    { original: 0o640, current: 0o704, expected: 0o600 },
    { original: undefined, current: 0o755, expected: 0o600 },
  ])('limits restored files and blocks to the original ($original) and current ($current) modes', ({ original, current, expected }) => {
    const root = projectFixture()
    const script = '.trellis/scripts/knowledge-hook.py'
    const block = '<!-- AIRULES:TRELLIS-EXTENSION:START -->\nprivate\n<!-- AIRULES:TRELLIS-EXTENSION:END -->'
    const targets = [writeFixture(root, script, '# user script\n', original), writeFixture(root, 'CLAUDE.md', block, original)]
    const options = { project: root, platforms: ['claude'], force: true }
    expect(installExtension(options).conflicts).toEqual([])
    const manifest = JSON.parse(readText(root, receipt))
    if (original === undefined) {
      for (const key of [script, 'CLAUDE.md'])
        delete manifest.entries[key].ownership.originalMode
      writeFixture(root, receipt, JSON.stringify(manifest))
    }
    fs.appendFileSync(targets[1], '\nAdded after install.\n')
    for (const target of targets)
      fs.chmodSync(target, current)
    expect(installExtension(options).conflicts).toEqual([])
    const uninstall = { project: root, uninstall: true }
    const preview = installExtension({ ...uninstall, dryRun: true })
    const failAfter = preview.removed.length + preview.updated.length + fs.readdirSync(path.join(root, backupDirectory)).length
    expect(() => installExtension({ ...uninstall, failAfter })).toThrow(/rolled back/u)
    for (const target of targets)
      checkMode(target, current)
    expect(installExtension(uninstall).conflicts).toEqual([])
    for (const target of targets)
      checkMode(target, expected)
    expect(readText(root, script)).toBe('# user script\n')
    expect(readText(root, 'CLAUDE.md')).toBe(`${block}\nAdded after install.\n`)
    expect(fs.existsSync(path.join(root, backupDirectory))).toBe(false)
  })

  it('migrates legacy originals for every host and restores forced replacements from restricted backups', () => {
    const root = projectFixture()
    const userFile = '.trellis/scripts/knowledge-hook.py'
    const file = writeFixture(root, userFile, '# user hook\n', 0o700)
    const settings = '.claude/settings.json'
    const original = '{ "env": { "token": "synthetic-secret" } }\r\n'
    writeFixture(root, settings, original)
    installExtension({ project: root, platforms: ['all'], force: true })
    checkMode(file, 0o700)
    const legacy = JSON.parse(readText(root, receipt))
    legacy.generatorVersion = '1.0.0'
    legacy.entries[settings].ownership = {
      type: 'modified',
      originalContent: Buffer.from(original).toString('base64'),
      originalHash: createHash('sha256').update(original).digest('hex'),
    }
    const manifestPath = writeFixture(root, receipt, JSON.stringify(legacy), 0o644)
    expect(installExtension({ project: root, platforms: ['codex'] }).conflicts).toEqual([])
    checkMode(manifestPath, 0o600)
    expect(readText(root, receipt)).not.toContain('originalContent')
    const privateRoot = path.join(root, backupDirectory)
    checkMode(privateRoot, 0o700)
    for (const name of fs.readdirSync(privateRoot))
      checkMode(path.join(privateRoot, name), 0o600)
    expect(readText(root, `${backupDirectory}/.gitignore`)).toBe('*\n')
    expect(installExtension({ project: root, uninstall: true }).conflicts).toEqual([])
    expect(readText(root, userFile)).toBe('# user hook\n')
    checkMode(file, 0o700)
    expect(readText(root, settings)).toBe(original)
    expect(fs.existsSync(privateRoot)).toBe(false)
  })

  it.each([false, true])('checks legacy settings against the actual previous content, including earlier user edits (%s)', (changed) => {
    const root = projectFixture()
    const settings = '.claude/settings.json'
    const original = '{"env":{"value":"before"}}\n'
    const target = writeFixture(root, settings, original)
    const options = { project: root, platforms: ['claude'] }
    installExtension(options)
    const current = JSON.parse(readText(root, settings))
    if (changed)
      current.env.value = 'after'
    const legacy = JSON.parse(readText(root, receipt))
    const legacySettings = `${JSON.stringify(current, null, 2)}\n`
    fs.writeFileSync(target, legacySettings)
    legacy.generatorVersion = '1.0.0'
    const entry = legacy.entries[settings]
    entry.installedHash = createHash('sha256').update(legacySettings).digest('hex')
    entry.ownership = {
      type: 'modified',
      originalContent: Buffer.from(original).toString('base64'),
      originalHash: createHash('sha256').update(original).digest('hex'),
    }
    writeFixture(root, receipt, JSON.stringify(legacy), 0o644)
    expect(installExtension(options).conflicts).toEqual([])
    expect(readText(root, receipt)).not.toContain('originalContent')
    if (!changed)
      expect(fs.existsSync(path.join(root, backupDirectory))).toBe(false)
    expect(installExtension({ project: root, uninstall: true }).conflicts).toEqual([])
    if (changed)
      expect(JSON.parse(readText(root, settings))).toEqual({ env: { value: 'after' } })
    else
      expect(readText(root, settings)).toBe(original)
  })

  it('refuses an unverified backup and rejects a manifest entry outside the managed paths', () => {
    const root = projectFixture()
    const file = '.trellis/scripts/knowledge-hook.py'
    writeFixture(root, file, '# original script\n', 0o700)
    installExtension({ project: root, platforms: ['codex'], force: true })
    const installed = readText(root, file)
    const backup = path.join(root, backupDirectory, `${createHash('sha256').update(file).digest('hex')}.bak`)
    fs.writeFileSync(backup, '# replaced backup\n')
    expect(() => installExtension({ project: root, uninstall: true })).toThrow(/backup/u)
    expect(readText(root, file)).toBe(installed)
    expect(readText(root, '.codex/hooks.json')).toContain(marker)
    fs.writeFileSync(backup, '# original script\n')
    const manifest = JSON.parse(readText(root, receipt))
    const originalMode = manifest.entries[file].ownership.originalMode
    for (const invalid of [-1, 0o1000, '0600', 1.5]) {
      manifest.entries[file].ownership.originalMode = invalid
      writeFixture(root, receipt, JSON.stringify(manifest))
      expect(() => installExtension({ project: root, uninstall: true })).toThrow(/manifest entry/u)
      expect(readText(root, file)).toBe(installed)
    }
    manifest.entries[file].ownership.originalMode = originalMode
    manifest.entries['user-file.txt'] = manifest.entries[file]
    writeFixture(root, 'user-file.txt', installed)
    writeFixture(root, receipt, JSON.stringify(manifest))
    expect(() => installExtension({ project: root, uninstall: true })).toThrow(/manifest entry/u)
    expect(readText(root, 'user-file.txt')).toBe(installed)
  })

  it('rejects a symlinked manifest without following it or changing any project assets', () => {
    const root = projectFixture()
    const foreign = writeFixture(root, 'foreign.json', '{"schemaVersion":1,"entries":{},"platforms":[]}')
    try {
      fs.symlinkSync(foreign, path.join(root, receipt), 'file')
    }
    catch {
      return
    }
    expect(() => installExtension({ project: root, platforms: ['all'] })).toThrow(/Unsafe extension manifest/u)
    expect(fs.existsSync(path.join(root, '.trellis/scripts/knowledge-hook.py'))).toBe(false)
    expect(readText(root, 'foreign.json')).toBe('{"schemaVersion":1,"entries":{},"platforms":[]}')
  })

  it('uses restrictive defaults on a fresh install and keeps the existing mode even under a stricter umask', () => {
    for (const mask of [0, 0o022, 0o077]) {
      const root = projectFixture()
      const existing = writeFixture(root, '.codex/hooks.json', '{}', 0o640)
      const run = runInstaller(root, ['--platform', 'all'], mask)
      expect(run.status, run.stderr).toBe(0)
      checkMode(existing, 0o640)
      checkMode(path.join(root, '.claude/settings.json'), 0o600)
      checkMode(path.join(root, receipt), 0o600)
      expect(runInstaller(root, ['--uninstall'], mask).status).toBe(0)
      checkMode(existing, 0o640)
      expect(fs.existsSync(path.join(root, '.claude/settings.json'))).toBe(false)
    }
  })

  it.each(['inputs/skills/init-project', 'skills/init-project'])('uses the distribution layout for %s and removes only owned directories', (relative) => {
    const root = projectFixture()
    const distribution = path.join(root, 'bundle')
    const staged = path.join(distribution, relative)
    fs.cpSync(skillRoot, staged, { recursive: true })
    fs.mkdirSync(path.join(distribution, 'hosts'))
    fs.copyFileSync(path.resolve('hosts/project.json'), path.join(distribution, 'hosts/project.json'))
    const run = (...args: string[]) => spawnSync(process.execPath, [path.join(staged, 'scripts/install-extension.mjs'), '--project', root, ...args], { cwd: root, encoding: 'utf8' })
    if (relative.startsWith('inputs/')) {
      fs.mkdirSync(path.join(root, 'hosts'))
      fs.renameSync(path.join(distribution, 'hosts/project.json'), path.join(root, 'hosts/project.json'))
      const missing = run('--platform', 'all', '--dry-run')
      expect(missing.status).not.toBe(0)
      expect(missing.stderr).toContain('Missing project host layout')
      fs.renameSync(path.join(root, 'hosts/project.json'), path.join(distribution, 'hosts/project.json'))
    }
    const retained = path.join(root, '.agents/skills/trellis-knowledge')
    fs.mkdirSync(retained, { recursive: true })
    const install = run('--platform', 'all')
    expect(install.status, install.stderr).toBe(0)
    expect(fs.existsSync(path.join(root, '.claude/skills/trellis-knowledge/SKILL.md'))).toBe(true)
    const removal = run('--uninstall')
    expect(removal.status, removal.stderr).toBe(0)
    expect(fs.existsSync(path.join(root, '.claude'))).toBe(false)
    expect(fs.readdirSync(retained)).toEqual([])
    expect(fs.existsSync(path.join(root, '.trellis/knowledge/sources'))).toBe(true)
  })

  it.each(settingsPaths)('exposes one rendered $platform knowledge skill only after initialization', ({ platform, skills }) => {
    const root = projectFixture()
    const staged = path.join(root, skills, 'init-project')
    fs.cpSync(skillRoot, staged, { recursive: true })
    const parentLayout = path.join(staged, '../../hosts/project.json')
    fs.mkdirSync(path.dirname(parentLayout), { recursive: true })
    fs.copyFileSync(path.resolve('hosts/project.json'), parentLayout)
    const missing = spawnSync(process.execPath, [path.join(staged, 'scripts/install-extension.mjs'), '--project', root, '--platform', platform, '--dry-run'], { cwd: root, encoding: 'utf8' })
    expect(missing.status).not.toBe(0)
    expect(missing.stderr).toContain('Missing project host layout')
    fs.copyFileSync(path.resolve('hosts/project.json'), path.join(staged, 'scripts/airules-hosts.json'))
    const entries = () => fs.readdirSync(path.join(root, skills), { recursive: true, encoding: 'utf8' })
      .filter(file => path.basename(file) === 'SKILL.md')
      .map(file => readText(root, path.join(skills, file)))
      .filter(text => text.includes('name: trellis-knowledge'))
    expect(entries()).toEqual([])
    const run = spawnSync(process.execPath, [path.join(staged, 'scripts/install-extension.mjs'), '--project', root, '--platform', platform], { cwd: root, encoding: 'utf8' })
    expect(run.status, run.stderr).toBe(0)
    expect(entries()).toHaveLength(1)
    expect(entries()[0]).not.toContain('{{PYTHON_COMMAND}}')
  })
})
