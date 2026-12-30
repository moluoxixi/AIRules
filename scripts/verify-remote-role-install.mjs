#!/usr/bin/env node
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { assertInstalledHosts, createInstallSandbox, writeFile, writeYaml } from './lib/__test__/fixtures/role-install.mjs'

const packageRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const sandbox = createInstallSandbox(packageRoot)

try {
  const revision = sandbox.git(['rev-parse', 'HEAD'], packageRoot)
  const marker = path.join(sandbox.root, 'remote-setup.txt')
  const setupScript = path.join(sandbox.root, 'setup.mjs')
  writeFile(setupScript, 'import fs from "node:fs"; fs.appendFileSync(process.argv[2], "setup\\n");\n')
  for (const [role, parents, capabilities] of [
    ['base', [], ['common', 'hindsight', 'ego-browser']],
    ['left', ['base'], ['productivity']],
    ['right', ['base'], ['common', 'frontend']],
    ['diamond', ['left', 'right'], ['common']],
  ]) {
    writeYaml(path.join(sandbox.runtime, 'bundles', role, 'role.yaml'), {
      schema_version: 2,
      role_id: role,
      extends_roles: parents,
      provides: { capabilities },
      installation: {
        hosts: role === 'diamond' ? ['claude', 'codex'] : ['claude'],
        role_vendor: {
          name: `${role}-role`,
          source: 'https://github.com/moluoxixi/AIRules.git',
          revision,
          setup: role === 'diamond'
            ? [{ command: process.execPath, args: [setupScript, marker] }]
            : [{ command: 'parent-setup-must-not-run' }],
          projections: [],
        },
      },
    })
  }
  assert.equal(fs.existsSync(sandbox.home), false)
  const installed = sandbox.cli()
  assert.equal(installed.status, 0, `${installed.stdout}\n${installed.stderr}`)
  const { loadVendorManifest } = await import(pathToFileURL(path.join(sandbox.runtime, 'dist', 'scripts', 'lib', 'vendors.js')).href)
  const { collectFlattenedSkillSources } = await import(pathToFileURL(path.join(sandbox.runtime, 'dist', 'scripts', 'lib', 'skill-projection.js')).href)
  const manifest = await loadVendorManifest(path.join(sandbox.runtime, 'bundles', 'diamond', 'role.yaml'))
  assert.deepEqual(Object.keys(manifest.vendors), ['diamond-role', 'hindsight-memory', 'mattpocock', 'anthropic-skills'])
  const expected = new Map()
  for (const [name, vendor] of Object.entries(manifest.vendors)) {
    const checkout = path.join(sandbox.home, vendor.cloneDir)
    assert.equal(sandbox.git(['rev-parse', 'HEAD'], checkout), vendor.revision)
    assert.equal(sandbox.git(['remote', 'get-url', 'origin'], checkout), vendor.repo)
    for (const link of vendor.links) {
      if (link.kind === 'namespace-dir') {
        for (const skill of collectFlattenedSkillSources(path.join(checkout, link.source)))
          expected.set(skill.name, path.join(skill.source, 'SKILL.md'))
      }
      else if (link.kind === 'skill') {
        expected.set(path.basename(link.target), path.join(checkout, link.source, 'SKILL.md'))
      }
    }
    console.log(`Remote vendor verified: ${name}@${vendor.revision}`)
  }
  for (const skill of ['hindsight-deployment', 'hindsight-docs', 'grilling', 'frontend-design', 'ego-browser'])
    assert.equal(expected.has(skill), true, `Missing real upstream skill: ${skill}`)
  assertInstalledHosts(sandbox, [...expected.keys()], [])
  for (const [name, source] of expected)
    assert.deepEqual(fs.readFileSync(path.join(sandbox.home, 'vendor', 'skills', name, 'SKILL.md')), fs.readFileSync(source))
  const visualization = path.join('skills', 'hindsight-deployment', 'assets', 'compose.yaml')
  assert.deepEqual(
    fs.readFileSync(path.join(sandbox.home, 'vendor', visualization)),
    fs.readFileSync(path.join(sandbox.home, 'vendor', 'repos', 'diamond-role', 'capabilities', 'hindsight', visualization)),
  )
  assert.equal(fs.readFileSync(marker, 'utf8'), 'setup\n')
  const verified = sandbox.cli('verify')
  assert.equal(verified.status, 0, `${verified.stdout}\n${verified.stderr}`)
  const project = path.join(sandbox.root, 'project')
  fs.mkdirSync(project)
  const workflow = await loadVendorManifest(path.join(packageRoot, 'bundles/matt/role.yaml'))
  workflow.vendors['matt-role'].revision = revision
  workflow.common.hindsight.vendors['airules-common'].revision = revision
  const { runProject } = await import(pathToFileURL(path.join(sandbox.runtime, 'dist/scripts/lib/project-install.js')).href)
  const paths = { role: 'matt', userHome: sandbox.userHome, moluoHome: sandbox.home }
  const operation = action => runProject(action, workflow, paths, ['codex', 'claude'], project, false, true, action === 'install' ? { memory: 'hindsight' } : {})
  const settings = () => JSON.parse(fs.readFileSync(path.join(sandbox.userHome, '.hindsight/coding-agent.json'), 'utf8'))
  operation('install')
  operation('verify')
  assert.equal(settings().optInOnly, true)
  assert.equal(settings().mapPathToBank[fs.realpathSync(project)], 'coding-agent::project')
  assert.doesNotMatch(fs.readFileSync(path.join(project, '.codex/config.toml'), 'utf8'), /mcp_servers\.hindsight/u)
  for (const host of ['.agents', '.claude']) {
    const skills = fs.readdirSync(path.join(project, host, 'skills'))
    assert.equal(skills.length, 29)
    assert.ok(skills.includes('ego-browser') && skills.includes('grilling'))
    assert.ok(skills.includes('hindsight-deployment') && !skills.includes('hindsight-memory'))
  }
  const mcp = JSON.parse(fs.readFileSync(path.join(project, '.mcp.json'), 'utf8'))
  assert.deepEqual(Object.keys(mcp.mcpServers).sort(), ['codegraph', 'context-mode', 'context7'])
  operation('uninstall')
  assert.deepEqual(settings().mapPathToBank, {})
  assert.deepEqual(fs.readdirSync(project), [])
  console.log(`Remote diamond installation verified: ${expected.size} real skills, memory visualization and two hosts.`)
}
finally {
  fs.rmSync(sandbox.root, { recursive: true, force: true })
}
