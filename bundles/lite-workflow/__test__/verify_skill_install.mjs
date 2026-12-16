// Opt-in integration check. Supply local mirrors or fetch the two pinned public repositories.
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

async function main() {
  const args = process.argv.slice(2)
  const mirrors = args.length && !args[0].startsWith('--') ? args.shift() : undefined
  const profile = args[0] === '--profile' ? args.splice(0, 2)[1] : 'default'
  assert.ok(profile)
  assert.ok(!args.length || (args.length === 3 && args[0] === '--sample'), 'Expected [mirrors] [--profile NAME] [--sample CASE NEW_DIRECTORY]')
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
      vendor.repo = mirrors ? fs.realpathSync(path.resolve(mirrors, mirror)) : fetchRevision(fixture, mirror, vendor)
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
    assert.equal(sources.length, 16)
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
