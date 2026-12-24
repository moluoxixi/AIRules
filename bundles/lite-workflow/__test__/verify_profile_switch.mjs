// Offline integration test: compile the four profiles below before running.
// Supply the directory containing the pinned mirrors used in verify_skill_install.mjs.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { build } from '../scripts/compile.mjs'
import { applyProfile, localManifest } from '../scripts/profile.mjs'

async function main() {
  const mirrors = process.argv[2]
  assert.ok(mirrors, '请提供包含工作流和 Common 上游的本地镜像目录')
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'lw-profiles-')))
  const project = path.join(root, 'project')
  const at = file => path.join(project, file)
  const receipt = () => fs.readFileSync(at('.airules/lite-workflow.json'), 'utf8')
  const storage = hash => path.join(root, 'records', `${hash}.json`)
  const both = ['codex', 'claude']

  try {
    fs.mkdirSync(project)
    fs.writeFileSync(at('keep.md'), 'unrelated')
    const profiles = new Map()
    for (const key of ['default', 'example', 'retail', 'store-team']) {
      const tmp = path.join(root, key)
      fs.mkdirSync(tmp)
      const plan = build(key)
      const manifest = await localManifest(key, tmp, true, plan)
      for (const [id, vendor] of [...Object.entries(manifest.vendors), ...Object.entries(manifest.common.hindsight.vendors)]) {
        if (vendor.revision) {
          const dir = id === 'cursor-plugins' && !fs.existsSync(path.join(mirrors, id)) ? 'cursor' : id
          vendor.repo = fs.realpathSync(path.join(mirrors, dir))
        }
      }
      profiles.set(key, (action, hosts = both, fingerprint = plan.fingerprint) => applyProfile(action, manifest, project, hosts, fingerprint, storage))
    }

    const standard = profiles.get('default')
    const example = profiles.get('example')
    standard('install', ['codex'])
    const first = receipt()
    assert.throws(() => example('install', ['claude']), /--host all/u)
    assert.equal(receipt(), first)
    assert.equal(fs.existsSync(at('.claude')), false)
    assert.throws(() => standard('verify', ['codex'], 'changed'), /当前编排/u)
    const own = '.airules/lite-workflow/skills/local-note/SKILL.md'
    const originalSource = '---\nname: local-note\ndescription: 当班盘点。\nx-lw:\n  version: 1\n  triggers:\n    - agent: lw-pm\n      when: 提交当地盘点小结时\n---\n交代未处理单据。\n'
    fs.mkdirSync(path.dirname(at(own)), { recursive: true })
    fs.writeFileSync(at(own), originalSource)
    const refresh = () => execFileSync(process.execPath, [at('.airules/lite-workflow.runtime/compose.mjs'), '--write'])
    refresh()
    const pm = '.codex/agents/lw-pm.toml'
    const prior = JSON.parse(first).files[pm]
    assert.ok(JSON.parse(receipt()).retiredAgents[pm][prior] > 0)
    const afterRefresh = receipt()
    standard('verify', ['codex'])
    assert.deepEqual(receipt(), afterRefresh)
    assert.throws(() => standard('verify', ['codex'], 'changed'), /当前编排/u)

    for (const name of ['example', 'store-team', 'retail', 'default']) {
      const run = profiles.get(name)
      run('install')
      run('verify')
      const state = JSON.parse(receipt())
      for (const host of ['.agents', '.claude']) {
        const has = key => fs.existsSync(at(`${host}/skills/${key}/SKILL.md`))
        const team = name === 'store-team'
        assert.equal(has('operator-guide'), name === 'example' || team)
        for (const key of ['appointment-capacity', 'ecommerce-fulfillment', 'interaction-copy', 'rule-audit', 'metric-reconcile'])
          assert.equal(has(key), team)
        assert.equal(has('retail-promotion'), name !== 'default')
        const agent = key => fs.readFileSync(at(host === '.agents' ? `.codex/agents/${key}.toml` : `.claude/agents/${key}.md`), 'utf8')
        assert.equal(has('local-note'), true)
        assert.equal(agent('lw-pm').includes('`local-note`'), true)
        assert.equal(fs.readFileSync(at(own), 'utf8'), originalSource)
        assert.equal(agent('lw-pm').includes('`operator-guide`'), name === 'example')
        assert.equal(agent('lw-pm-review').includes('`operator-guide`'), team)
        assert.equal(agent('lw-pm').includes('`rule-audit`'), team)
        assert.equal(agent('lw-pm-review').includes('`rule-audit`'), false)
        assert.equal(agent('lw-ui').includes('`interaction-copy`'), team)
      }
      assert.equal(fs.readFileSync(at('keep.md'), 'utf8'), 'unrelated')
      console.log(JSON.stringify({ name, hosts: state.hosts, skills: state.assets.skills.length }))
      if (name === 'example') {
        fs.appendFileSync(at(own), '\n检查未处理的跨班次单据。\n')
        refresh()
        run('verify')
        fs.writeFileSync(at(own), originalSource)
        refresh()
        const file = at('.agents/skills/operator-guide/SKILL.md')
        const original = fs.readFileSync(file)
        fs.appendFileSync(file, '\nlocal edit')
        assert.throws(() => profiles.get('retail')('install'), /operator-guide/u)
        assert.equal(fs.readFileSync(file, 'utf8').endsWith('local edit'), true)
        fs.writeFileSync(file, original)
      }
    }
    fs.rmSync(at('.airules/lite-workflow'), { recursive: true })
    refresh()
    standard('verify')
    standard('uninstall', ['claude'])
    standard('verify', ['codex'])
    standard('uninstall', ['codex'])
    assert.deepEqual(fs.readdirSync(project), ['keep.md'])
  }
  finally {
    fs.rmSync(root, { recursive: true, force: true })
  }
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
