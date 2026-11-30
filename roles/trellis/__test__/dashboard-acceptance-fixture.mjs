#!/usr/bin/env node
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { installExtension } from '../skills/init-project/scripts/install-extension.mjs'

const outputArg = process.argv[2]
if (!outputArg)
  throw new Error('Usage: node dashboard-acceptance-fixture.mjs <fresh-output-directory>')
const output = path.resolve(outputArg)
fs.mkdirSync(path.dirname(output), { recursive: true })
fs.mkdirSync(output)
const project = path.join(output, 'project with spaces 中文')
const projectName = 'AIRules-Windows-browser-acceptance'
const files = {
  '.trellis/config.yaml': 'project_name: ' + projectName + '\n',
  '.trellis/tasks/acceptance/task.json': JSON.stringify({ title: 'Windows 中文 task', description: 'native acceptance', status: 'planning', priority: 'P1' }) + '\n',
  '.trellis/tasks/acceptance/prd.md': '# Acceptance PRD 中文\nPRD_MARKER_BROWSER\n',
  '.trellis/spec/frontend/acceptance.md': '# Acceptance spec 中文\nSPEC_MARKER_BROWSER\n',
  '.trellis/workspace/acceptance/journal-1.md': '## Session 1: Browser acceptance 中文\nJOURNAL_MARKER_BROWSER\n',
}
for (const [relative, content] of Object.entries(files)) {
  const dest = path.join(project, relative)
  fs.mkdirSync(path.dirname(dest), { recursive: true })
  fs.writeFileSync(dest, content, { encoding: 'utf8', flag: 'wx' })
}
const projected = installExtension({ project, platforms: ['codex'] })
assert.deepEqual(projected.conflicts, [])
assert.ok(projected.created.includes('.trellis/scripts/airules-dashboard.mjs'))
const launcher = path.join(project, '.trellis/scripts/airules-dashboard.mjs')
const asset = fileURLToPath(new URL('../skills/init-project/assets/project-extension/runtime/airules-dashboard.mjs', import.meta.url))
assert.deepEqual(fs.readFileSync(launcher), fs.readFileSync(asset))
const result = { project, launcher, projectName, sourcePackage: '@terranc/trellis-dashboard@0.1.5', createdAt: new Date().toISOString() }
fs.writeFileSync(path.join(output, 'fixture.json'), JSON.stringify(result, null, 2) + '\n')
console.log(JSON.stringify(result))
