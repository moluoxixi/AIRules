import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { it } from 'vitest'

const bundle = path.dirname(path.dirname(fileURLToPath(import.meta.url)))

function run(project, ...args) {
  const entry = path.join(project, '.agents/lite-workflow/install.mjs')
  return spawnSync(process.execPath, [entry, ...args], { cwd: project, encoding: 'utf8' })
}

function runRole(project, host, role) {
  const entry = path.join(project, host, 'skills/lite-workflow/scripts/role.py')
  return spawnSync('python3', ['-B', entry, '--project', project, role], { cwd: project, encoding: 'utf8' })
}

it('installs core assets, optional extensions, and protects changed files', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lite-workflow-install-'))
  const project = path.join(root, 'project')
  try {
    fs.mkdirSync(path.join(project, '.agents'), { recursive: true })
    fs.cpSync(bundle, path.join(project, '.agents/lite-workflow'), { recursive: true })

    const installed = run(project)
    assert.equal(installed.status, 0, installed.stderr)
    for (const host of ['.agents/skills', '.claude/skills']) {
      for (const skill of ['lite-workflow', 'lw-evolution', 'lw-glossary', 'lw-rephrase', 'requirement-flow', 'requirement-task'])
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
      assert.match(fs.readFileSync(path.join(project, `.claude/agents/${agent}.md`), 'utf8'), new RegExp(`name: ${agent}`, 'u'))
    }
    for (const generic of ['requirements-engineer', 'reviewer', 'software-engineer']) {
      assert.equal(fs.existsSync(path.join(project, `.codex/agents/${generic}.toml`)), false)
      assert.equal(fs.existsSync(path.join(project, `.claude/agents/${generic}.md`)), false)
    }
    const receipt = JSON.parse(fs.readFileSync(path.join(project, '.airules/lite-workflow.json'), 'utf8'))
    assert.deepEqual(receipt.hosts, [
      'codex',
      'claude',
    ])
    assert.equal(receipt.role, 'lite-workflow')
    assert.deepEqual(receipt.assets.localSkills, [])
    assert.match(receipt.files['skills/lite-workflow/SKILL.md'], /^[a-f0-9]{64}$/u)
    assert.match(receipt.files['.codex/agents/lw-pm.toml'], /^[a-f0-9]{64}$/u)
    for (const host of ['.agents', '.claude']) {
      const role = runRole(project, host, 'lw-pm')
      assert.equal(role.status, 0, role.stderr)
      assert.equal(JSON.parse(role.stdout).name, 'lw-pm')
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
      assert.ok(fs.existsSync(path.join(project, `.agents/skills/${name}/SKILL.md`)))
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
    for (const extension of ['code-review', 'test-design'])
      assert.ok(fs.existsSync(path.join(project, '.agents/skills', extension, 'SKILL.md')))
    assert.equal(run(project, 'verify').status, 0)

    const skill = path.join(project, '.agents/skills/lw-rephrase/SKILL.md')
    const original = fs.readFileSync(skill)
    const evolved = path.join(project, '.agents/skills/lw-evolution/SKILL.md')
    const evolvedBefore = fs.readFileSync(evolved)
    const source = path.join(project, '.agents/lite-workflow/software-engineering/core/skills/lw-evolution/SKILL.md')
    const sourceBefore = fs.readFileSync(source)
    fs.appendFileSync(source, '\nsource change\n')
    fs.appendFileSync(skill, '\nlocal change\n')
    const partial = run(project, 'install')
    assert.equal(partial.status, 1)
    assert.deepEqual(fs.readFileSync(evolved), evolvedBefore)
    fs.writeFileSync(source, sourceBefore)
    fs.writeFileSync(skill, original)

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
  }
  finally {
    fs.rmSync(root, { recursive: true, force: true })
  }
})
