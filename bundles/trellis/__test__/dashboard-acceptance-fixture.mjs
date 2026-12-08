#!/usr/bin/env node

import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { installExtension } from '../skills/init-project/scripts/install-extension.mjs'

// A fresh fixture only: never point an acceptance test at a user's real project.
const { values } = parseArgs({ options: { output: { type: 'string' } } })
if (!values.output)
  throw new Error('Usage: node dashboard-acceptance-fixture.mjs --output <new-directory>')
const output = path.resolve(values.output)
fs.mkdirSync(path.dirname(output), { recursive: true })
fs.mkdirSync(output) // EEXIST deliberately rejects accidental reuse or overwrites.
const project = path.join(output, 'project with spaces 中文')
const files = {
  '.trellis/config.yaml': 'project_name: AIRules-console-acceptance\n',
  '.trellis/tasks/acceptance/task.json': `${JSON.stringify({ title: 'Windows 中文 task', status: 'planning', priority: 'P1' })}\n`,
  '.trellis/tasks/acceptance/prd.md': '# Acceptance PRD\nPRD_MARKER_CONSOLE\n',
  '.trellis/spec/frontend/acceptance.md': '# Acceptance spec\nSPEC_MARKER_CONSOLE\n',
  '.trellis/workspace/acceptance/journal-1.md': '## Session 1: Console acceptance\nJOURNAL_MARKER_CONSOLE\n',
}
for (const [relative, content] of Object.entries(files)) {
  const target = path.join(project, relative)
  fs.mkdirSync(path.dirname(target), { recursive: true })
  fs.writeFileSync(target, content, { flag: 'wx', encoding: 'utf8' })
}
const projected = installExtension({ project, platforms: ['codex'] })
assert.deepEqual(projected.conflicts, [])
assert.ok(projected.created.includes('.trellis/scripts/airules-dashboard.mjs'))
const launcher = path.join(project, '.trellis/scripts/airules-dashboard.mjs')
const asset = fileURLToPath(new URL('../skills/init-project/assets/project-extension/runtime/airules-dashboard.mjs', import.meta.url))
assert.deepEqual(fs.readFileSync(launcher), fs.readFileSync(asset))
const metadata = {
  project,
  launcher,
  launcherSha256: createHash('sha256').update(fs.readFileSync(launcher)).digest('hex'),
  package: '@terranc/trellis-dashboard@0.1.5',
  node: process.version,
  createdAt: new Date().toISOString(),
}
fs.writeFileSync(path.join(output, 'fixture.json'), `${JSON.stringify(metadata, null, 2)}\n`)
console.log(JSON.stringify(metadata, null, 2))
