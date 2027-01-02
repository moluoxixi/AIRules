import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { it, vi } from 'vitest'
import * as vendors from '../../../scripts/lib/vendor-sync.ts'
import { loadVendorManifest } from '../../../scripts/lib/vendors.ts'
import { packProject } from '../../../scripts/pack-project.mjs'
import { stageShared } from './vendor-fixture.ts'

const bundle = path.dirname(path.dirname(fileURLToPath(import.meta.url)))

function run(project, ...args) {
  const entry = path.join(project, '.agents/lite-workflow/install.mjs')
  return spawnSync(process.execPath, [entry, ...args], { cwd: project, encoding: 'utf8' })
}

function runRole(project, host, role) {
  const entry = path.join(project, host, 'skills/lite-workflow/scripts/role.py')
  return spawnSync('python3', ['-B', entry, '--project', project, role], { cwd: project, encoding: 'utf8' })
}

// Only the external checkouts are fixtures. Use the production packer,
// portable runtime, two entrypoints and project installer end to end.
async function pack(root) {
  const manifest = await loadVendorManifest(path.join(bundle, 'role.yaml'))
  const upstream = path.join(root, 'upstream')
  await stageShared(upstream, manifest)
  const checkout = vi.spyOn(vendors, 'ensureVendorRepo').mockImplementation((scratch, vendor) => {
    const dir = path.join(scratch, vendor.cloneDir)
    fs.cpSync(path.join(upstream, vendor.cloneDir), dir, { recursive: true })
    return dir
  })
  const revision = vi.spyOn(vendors, 'verifyVendorRepoRevision').mockImplementation(() => {})
  try {
    return await packProject(path.resolve(bundle, '../..'), 'lite-workflow', path.join(root, 'dist'))
  }
  finally {
    checkout.mockRestore()
    revision.mockRestore()
  }
}

it('installs the complete detached workflow, preserves extensions and protects changed files', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lite-workflow-install-'))
  const project = path.join(root, 'project')
  try {
    fs.mkdirSync(path.join(project, '.agents'), { recursive: true })
    const dir = path.join(project, '.agents/lite-workflow')
    const packed = await pack(root)
    fs.cpSync(packed, dir, { recursive: true })
    assert.deepEqual(fs.readFileSync(path.join(dir, 'install.mjs')), fs.readFileSync(path.join(dir, 'airules-install.mjs')))

    const custom = path.join(project, '.airules/lite-workflow/workflows/支付.md')
    const sourceText = '# 支付核验\n## 触发条件\n退款\n## 验收\n核对回读'
    fs.mkdirSync(path.dirname(custom), { recursive: true })
    fs.writeFileSync(custom, sourceText)
    const installed = run(project)
    assert.equal(installed.status, 0, installed.stderr)
    assert.ok(!fs.existsSync(path.join(project, '.claude')))
    assert.ok(!fs.existsSync(path.join(project, '.agents/skills/code-review')))
    assert.equal(run(project, 'verify', '--extensions').status, 1)
    assert.equal(run(project, '--host', 'all').status, 0)
    for (const host of ['.agents/skills', '.claude/skills']) {
      const guide = 'lite-workflow/references/experience.md'
      assert.equal(fs.readFileSync(path.join(project, host, guide), 'utf8'), fs.readFileSync(path.join(bundle, 'skills', guide), 'utf8'))
      for (const skill of ['lite-workflow', 'lw-glossary', 'lw-rephrase', 'requirement-flow', 'requirement-task', 'compose-agents', 'retro', 'lw-requirements-review', 'lw-test-execution', 'tdd'])
        assert.ok(fs.existsSync(path.join(project, host, `${skill}/SKILL.md`)))
      for (const extension of ['code-review', 'test-design'])
        assert.equal(fs.existsSync(path.join(project, host, `${extension}/SKILL.md`)), false)
    }
    for (const file of [
      '.agents/skills/requirement-flow/scripts/project.py',
      '.agents/skills/requirement-flow/references/project.md',
      '.agents/skills/requirement-flow/reader/metadata.mjs',
      '.agents/skills/requirement-flow/reader/assets/vendor/parse5.cjs',
      '.agents/skills/requirement-flow/reader/assets/vendor/marked.umd.js',
      '.agents/skills/lite-workflow/scripts/role.py',
      '.agents/skills/lite-workflow/scripts/workflows.py',
      '.agents/skills/requirement-flow/scripts/worktrees.py',
      '.agents/skills/requirement-task/agents/openai.yaml',
    ])
      assert.ok(fs.existsSync(path.join(project, file)), file)
    for (const agent of [
      'lw-pm',
      'lw-pm-review',
      'lw-ui',
      'lw-architect',
      'lw-developer',
      'lw-code-reviewer',
      'lw-test-designer',
      'lw-tester',
      'lw-bugfix',
    ]) {
      assert.ok(fs.existsSync(path.join(project, `.codex/agents/${agent}.toml`)))
      const installed = fs.readFileSync(path.join(project, `.claude/agents/${agent}.md`), 'utf8')
      assert.match(installed, new RegExp(`name: ${agent}`, 'u'))
      const readOnly = ['lw-pm-review', 'lw-code-reviewer'].includes(agent)
      assert.equal(installed.match(/^tools: (.*)$/mu)?.[1], readOnly ? 'Read, Glob, Grep' : undefined)
    }
    for (const generic of ['requirements-engineer', 'reviewer', 'software-engineer']) {
      assert.equal(fs.existsSync(path.join(project, `.codex/agents/${generic}.toml`)), false)
      assert.equal(fs.existsSync(path.join(project, `.claude/agents/${generic}.md`)), false)
    }
    const receipt = JSON.parse(fs.readFileSync(path.join(project, '.airules/lite-workflow.json'), 'utf8'))
    assert.deepEqual(receipt.hosts, ['claude', 'codex'])
    assert.equal(receipt.assets.skills.length, 34)
    assert.equal(fs.readFileSync(custom, 'utf8'), sourceText)
    assert.equal(Object.hasOwn(receipt.files, '.airules/lite-workflow/workflows/支付.md'), false)
    assert.equal(receipt.assets.agents.length, 9)
    assert.equal(receipt.assets.runtime, true)
    assert.ok(fs.existsSync(path.join(project, '.airules/lite-workflow.runtime/compose.mjs')))
    for (const name of Object.keys(receipt.files))
      assert.ok(name.startsWith('.') && fs.statSync(path.join(project, name)).isFile(), name)
    assert.equal(receipt.role, 'lite-workflow')
    assert.deepEqual(receipt.assets.localSkills, [])
    assert.match(receipt.files['.agents/skills/lite-workflow/SKILL.md'], /^[a-f0-9]{64}$/u)
    assert.match(receipt.files['.codex/agents/lw-pm.toml'], /^[a-f0-9]{64}$/u)
    for (const host of ['.agents', '.claude']) {
      const role = runRole(project, host, 'lw-pm')
      assert.equal(role.status, 0, role.stderr)
      assert.equal(JSON.parse(role.stdout).name, 'lw-pm')
      for (const section of ['design', 'frontend', 'backend', 'rollout']) {
        const file = `skills/lw-architecture/references/${section}.md`
        assert.match(receipt.files[`${host}/${file}`], /^[a-f0-9]{64}$/u)
        assert.deepEqual(fs.readFileSync(path.join(project, host, file)), fs.readFileSync(path.join(bundle, file)))
      }
    }
    const hostPath = path.join(project, '.agents/skills/requirement-flow/scripts/codex_host.py')
    const hostProbe = spawnSync('python3', [
      '-B',
      '-c',
      'import runpy, sys; module = runpy.run_path(sys.argv[1]); assert module["ROLE_TOOL"].is_file()',
      hostPath,
    ], { cwd: project, encoding: 'utf8' })
    assert.equal(hostProbe.status, 0, hostProbe.stderr)
    const approvalProbe = spawnSync('python3', [
      '-B',
      '-c',
      'import runpy, sys; module = runpy.run_path(sys.argv[1]); assert module["_loaded_role"](sys.argv[2], {"status": "failed", "exitCode": 1, "aggregatedOutput": ""}, {}, "lw-pm") is False',
      hostPath,
      project,
    ], { cwd: project, encoding: 'utf8' })
    assert.equal(approvalProbe.status, 0, approvalProbe.stderr)
    for (const name of ['lw-evolution', 'lw-experience']) {
      assert.deepEqual(
        fs.existsSync(path.join(project, `.agents/skills/${name}.md`)),
        false,
      )
      for (const file of [`.agents/skills/${name}/SKILL.md`, `.claude/commands/${name}.md`])
        assert.ok(fs.readFileSync(path.join(project, file), 'utf8').includes('lite-workflow/references/experience.md'))
      assert.equal(
        fs.readFileSync(path.join(project, `.agents/skills/${name}/agents/openai.yaml`), 'utf8').includes('allow_implicit_invocation: false'),
        true,
      )
      assert.match(fs.readFileSync(path.join(project, `.claude/commands/${name}.md`), 'utf8'), /disable-model-invocation: true/u)
    }

    for (const script of ['project.py', 'reader.py']) {
      const checked = spawnSync('python3', ['-B', path.join(project, `.agents/skills/requirement-flow/scripts/${script}`), '--help'], {
        cwd: project,
        encoding: 'utf8',
      })
      assert.equal(checked.status, 0, checked.stderr)
    }

    assert.equal(run(project, 'install', '--extensions').status, 0)
    assert.equal(run(project).status, 0)
    assert.equal(run(project, 'verify', '--extensions').status, 0)
    assert.equal(fs.readFileSync(custom, 'utf8'), sourceText)
    for (const extension of ['code-review', 'test-design'])
      assert.ok(fs.existsSync(path.join(project, '.agents/skills', extension, 'SKILL.md')))
    assert.equal(run(project, 'verify').status, 0)

    const skill = path.join(project, '.agents/skills/lw-rephrase/SKILL.md')
    const original = fs.readFileSync(skill)
    const evolved = path.join(project, '.agents/skills/lw-evolution/SKILL.md')
    const evolvedBefore = fs.readFileSync(evolved)
    const source = path.join(dir, 'inputs/skills/requirement-flow/scripts/project.py')
    const sourceBefore = fs.readFileSync(source)
    fs.appendFileSync(source, '\nsource change\n')
    const partial = run(project, 'install')
    assert.equal(partial.status, 1)
    assert.deepEqual(fs.readFileSync(evolved), evolvedBefore)
    assert.match(partial.stderr, /integrity/u)
    fs.writeFileSync(source, sourceBefore)

    fs.appendFileSync(skill, '\nlocal change\n')
    const rejected = run(project, 'verify')
    assert.equal(rejected.status, 1)
    assert.match(rejected.stderr, /lw-rephrase\/SKILL\.md/u)
    fs.writeFileSync(skill, original)

    assert.equal(run(project, 'uninstall', '--host', 'codex').status, 0)
    assert.equal(fs.existsSync(path.join(project, '.codex/agents/software-engineer.toml')), false)
    assert.equal(run(project, 'verify', '--host', 'claude').status, 0)
    assert.equal(run(project, 'uninstall').status, 0)
    assert.equal(fs.existsSync(path.join(project, '.claude/skills/requirement-flow')), false)
    assert.equal(fs.existsSync(path.join(project, '.agents/lite-workflow/install-state.json')), false)
    assert.equal(fs.existsSync(path.join(project, '.airules/lite-workflow.json')), false)
    assert.equal(fs.readFileSync(custom, 'utf8'), sourceText)
  }
  finally {
    fs.rmSync(root, { recursive: true, force: true })
  }
}, 30000)
