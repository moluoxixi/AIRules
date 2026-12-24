// Opt-in integration check. Supply local mirrors or fetch the pinned public repositories.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { parse as toml } from 'smol-toml'
import { parse } from 'yaml'
import { runProject } from '../../../scripts/lib/project-install.ts'
import { build } from '../scripts/compile.mjs'
import { localManifest } from '../scripts/profile.mjs'

// Keep one revision in a disposable mirror so the installer and check share a single fetch.
function fetchRevision(fixture, mirror, vendor) {
  const repo = path.join(fixture, mirror)
  execFileSync('git', ['init', '--bare', '-q', '-b', 'main', repo])
  execFileSync('git', ['-C', repo, 'fetch', '--depth=1', '--no-tags', vendor.repo, `${vendor.revision}:refs/heads/main`])
  return repo
}

// Export only on request. Never run a prompt or a command from the evidence.
function readSample(id) {
  const archive = process.env.LW_VERIFICATION_DIR
  assert.ok(archive, '--sample 需要将 LW_VERIFICATION_DIR 指向含 skills-20261215 的仓库外归档目录。')
  const cases = JSON.parse(fs.readFileSync(path.join(archive, 'skills-20261215/cases.json'), 'utf8'))
  assert.ok(Object.hasOwn(cases, id), `Unknown sample: ${id}`)
  const { files, sandbox } = cases[id]
  for (const name of Object.keys(files))
    assert.match(name, /^[a-z_]+\.(?:py|txt|js|md)$/u)
  return { id, files, sandbox }
}

function prepareSample(project, { id, files, sandbox }, destination) {
  fs.mkdirSync(destination)
  fs.cpSync(project, destination, { recursive: true, force: false, errorOnExist: true })
  for (const [name, text] of Object.entries(files))
    fs.writeFileSync(path.join(destination, name), text, { flag: 'wx' })
  console.log(JSON.stringify({ id, sandbox, destination: path.resolve(destination) }))
}

// The CLI installation is the reference. A copied release must reproduce it
// with just Node, then maintain both a fresh project and the CLI's receipt.
function checkDistribution(fixture, distribution, project, userHome, receipt) {
  const other = path.join(fixture, 'other')
  const env = { HOME: userHome, USERPROFILE: userHome, PATH: userHome, SYSTEMROOT: process.env.SYSTEMROOT }
  const options = { env, cwd: fixture, encoding: 'utf8' }
  const file = root => path.join(root, '.airules/lite-workflow.json')
  function copy(root) {
    const dir = path.join(root, '.agents/lite-workflow')
    fs.cpSync(distribution, dir, { recursive: true })
    return (...args) => execFileSync(process.execPath, [path.join(dir, 'install.mjs'), ...args], options)
  }
  const run = copy(other)
  run()
  assert.deepEqual(JSON.parse(fs.readFileSync(file(other), 'utf8')).hosts, ['codex'])
  run('--host', 'all')
  run('verify')
  const state = JSON.parse(fs.readFileSync(file(other), 'utf8'))
  assert.deepEqual(state.assets.skills, receipt.assets.skills)
  assert.deepEqual(state.assets.commands, ['lw-evolution', 'lw-experience'])
  assert.deepEqual(state.files, receipt.files)
  const skill = path.join(other, '.airules/lite-workflow/skills/local-guide/SKILL.md')
  const content = [
    '---',
    'name: local-guide',
    'description: 仓库交接',
    'x-lw:',
    '  version: 1',
    '  triggers:',
    '    - agent: lw-pm',
    '      when: 需要交付仓管手册时',
    '---',
    '',
    '# 仓库交接',
    '',
  ].join('\n')
  fs.mkdirSync(path.dirname(skill), { recursive: true })
  fs.writeFileSync(skill, content)
  const compose = path.join(other, '.airules/lite-workflow.runtime/compose.mjs')
  execFileSync(process.execPath, [compose, '--write'], options)
  run()
  execFileSync(process.execPath, [compose, '--check'], options)
  for (const agent of ['.codex/agents/lw-pm.toml', '.claude/agents/lw-pm.md'])
    assert.match(fs.readFileSync(path.join(other, agent), 'utf8'), /local-guide/u)
  assert.deepEqual(JSON.parse(fs.readFileSync(file(project), 'utf8')), receipt)
  run('uninstall', '--host', 'codex')
  run()
  assert.deepEqual(JSON.parse(fs.readFileSync(file(other), 'utf8')).hosts, ['claude'])
  run('uninstall')
  assert.equal(fs.readFileSync(skill, 'utf8'), content)
  const maintain = copy(project)
  maintain('verify')
  maintain()
  maintain('uninstall')
  assert.deepEqual(fs.readdirSync(path.join(project, '.agents')), ['lite-workflow'])
  fs.rmSync(path.join(project, '.agents'), { recursive: true })
}

async function main() {
  const args = process.argv.slice(2)
  const mirrors = args.length && !args[0].startsWith('--') ? args.shift() : undefined
  const profile = args[0] === '--profile' ? args.splice(0, 2)[1] : 'default'
  assert.ok(profile)
  if (args[0] === '--distribution')
    assert.ok(args[1] && !args[1].startsWith('--'), 'Expected a standalone distribution directory')
  const distribution = args[0] === '--distribution' ? args.splice(0, 2)[1] : undefined
  assert.ok(!args.length || (args.length === 3 && args[0] === '--sample'), 'Expected [mirrors] [--profile NAME] [--distribution DIRECTORY] [--sample CASE NEW_DIRECTORY]')
  const sample = args.length ? readSample(args[1]) : undefined
  const fixture = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'lw-install-')))
  const project = path.join(fixture, 'project')
  const userHome = path.join(fixture, 'user')
  const read = file => fs.readFileSync(file, 'utf8')
  const digest = file => createHash('sha256').update(fs.readFileSync(file)).digest('hex')
  const role = 'lite-workflow'

  try {
    for (const dir of [project, userHome])
      fs.mkdirSync(dir)
    const plan = build(profile)
    const manifest = await localManifest(profile, fixture, true, plan)
    // Compare the installed files with Git blobs at the pinned revisions, even for local mirrors.
    const sources = []
    for (const [key, mirror] of [['mattpocock', 'mattpocock'], ['cursor-plugins', 'cursor']]) {
      const vendor = manifest.vendors[key]
      assert.match(vendor.revision, /^[0-9a-f]{40}$/u)
      const local = mirrors && fs.existsSync(path.join(mirrors, key)) ? key : mirror
      vendor.repo = mirrors ? fs.realpathSync(path.resolve(mirrors, local)) : fetchRevision(fixture, mirror, vendor)
      for (const link of vendor.links) {
        const name = path.posix.basename(link.target)
        const files = new Set(['SKILL.md', ...manifest.requiredSkillFiles[name]])
        for (const asset of files) {
          const file = path.posix.join(link.source, asset)
          const bytes = execFileSync('git', ['-C', vendor.repo, 'show', `${vendor.revision}:${file}`])
          sources.push({ name, asset, file, hash: createHash('sha256').update(bytes).digest('hex') })
        }
      }
    }
    for (const [id, vendor] of Object.entries(manifest.common.hindsight.vendors)) {
      if (vendor.revision) {
        vendor.repo = manifest.vendors[id]?.repo
          ?? (mirrors ? fs.realpathSync(path.resolve(mirrors, id)) : fetchRevision(fixture, id, vendor))
      }
    }
    const run = action => runProject(action, manifest, { role, userHome, moluoHome: path.join(userHome, '.moluoxixi') }, ['claude', 'codex'], project, false, true)
    run('install')
    run('verify')
    const receipt = JSON.parse(read(path.join(project, '.airules/lite-workflow.json')))
    for (const [file, hash] of Object.entries(receipt.files))
      assert.equal(digest(path.join(project, file)), hash, file)
    assert.equal(receipt.assets.agents.length, 9)
    for (const actor of receipt.assets.agents) {
      assert.equal(read(path.join(project, '.codex/agents', `${actor}.toml`)), plan.outputs.get(`agents/${actor}.toml`))
      const expected = toml(read(path.join(project, '.codex/agents', `${actor}.toml`))).developer_instructions.trim()
      const header = parse(read(path.join(project, '.claude/agents', `${actor}.md`)).split('---\n')[1])
      const reviewer = ['lw-pm-review', 'lw-code-reviewer'].includes(actor)
      assert.equal(header.tools, reviewer ? 'Read, Glob, Grep' : undefined, actor)
      for (const host of ['.agents', '.claude']) {
        const base = path.join(project, host, 'skills')
        const tool = path.join(base, 'lite-workflow/scripts/role.py')
        const loaded = JSON.parse(execFileSync('python3', ['-B', tool, '--project', project, actor], { encoding: 'utf8' }))
        assert.equal(loaded.project_file_matches, true)
        const instructions = loaded.role_toml
          ? toml(loaded.role_toml).developer_instructions.trim()
          : loaded.role_markdown.split('\n---\n')[1].trim()
        assert.equal(instructions, expected)
        assert.doesNotMatch(instructions, /x-lw:|authoring\//u)
        for (const [, key] of instructions.matchAll(/^- .+时，使用 `([a-z0-9-]+)`。$/gmu))
          assert.doesNotMatch(read(path.join(base, key, 'SKILL.md')), /^x-lw:/mu)
      }
    }
    assert.equal(sources.length, 10)
    const common = JSON.parse(read(path.join(project, '.airules/common.json')))
    assert.equal(common.assets.skills.length, 11)
    assert.ok(common.assets.skills.includes('grilling'))
    assert.ok(!receipt.assets.skills.includes('grilling'))
    for (const { name, asset, file, hash } of sources) {
      assert.ok(receipt.assets.skills.includes(name), name)
      const codex = path.join(project, '.agents/skills', name, asset)
      const claude = path.join(project, '.claude/skills', name, asset)
      assert.equal(digest(codex), hash, file)
      if (digest(claude) !== hash) {
        assert.equal(asset, 'SKILL.md')
        const header = /^---\r?\n([\s\S]*?)\r?\n---\r?\n/u
        const original = read(codex)
        const converted = read(claude)
        assert.equal(parse(read(path.join(project, '.agents/skills', name, 'agents/openai.yaml'))).policy.allow_implicit_invocation, false)
        assert.deepEqual(parse(header.exec(converted)[1]), { ...parse(header.exec(original)[1]), 'disable-model-invocation': true })
        assert.equal(converted.replace(header, ''), original.replace(header, ''))
      }
    }
    for (const name of ['sharpen', 'reframe']) {
      const policy = read(path.join(project, '.agents/skills', name, 'agents/openai.yaml'))
      assert.equal(parse(policy).policy.allow_implicit_invocation, false)
    }
    if (sample)
      prepareSample(project, sample, args[2])
    if (distribution)
      checkDistribution(fixture, distribution, project, userHome, receipt)
    else
      run('uninstall')
    assert.deepEqual(fs.readdirSync(project), [])
    assert.deepEqual(fs.readdirSync(userHome), [])
    console.log(JSON.stringify({ profile, roles: receipt.assets.agents.length * 2, version: receipt.version, files: Object.keys(receipt.files).length, external: sources.length * 2 }))
  }
  finally {
    fs.rmSync(fixture, { recursive: true, force: true })
  }
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
