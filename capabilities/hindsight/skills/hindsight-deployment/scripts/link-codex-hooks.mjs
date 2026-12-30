// Run explicitly after the official installer, never from a project installation.
import { randomUUID } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

const home = os.homedir()
const target = process.env.CODEX_HOME
if (!target || !path.isAbsolute(target) || !fs.lstatSync(target).isDirectory()
  || path.resolve(target) === path.resolve(home) || path.resolve(target) === path.resolve('.codex')) {
  throw new Error('Set CODEX_HOME to the existing absolute directory of the selected Codex instance.')
}

function read(file) {
  const stat = fs.lstatSync(file, { throwIfNoEntry: false })
  if (!stat)
    return
  if (!stat.isFile())
    throw new Error('Expected a plain hooks.json file.')
  return fs.readFileSync(file, 'utf8')
}

const source = JSON.parse(read(path.join(home, '.codex/hooks.json')) ?? '{}')
const file = path.join(target, 'hooks.json')
const before = read(file)
const doc = JSON.parse(before ?? '{}')
const object = value => !!value && typeof value === 'object' && !Array.isArray(value)
if (!object(doc) || ('hooks' in doc && !object(doc.hooks)))
  throw new Error('Invalid hooks.json, preserved.')
doc.hooks ??= {}
let changed = false
for (const [event, suffix] of Object.entries({ SessionStart: '-sessionstart', UserPromptSubmit: '', Stop: '-stop' })) {
  const script = path.join(home, '.hindsight/coding-agents/dist', `codex${suffix}-hook.js`)
  const matches = group => group.hooks?.some(h => h.type === 'command' && h.command?.includes(script))
  const original = source.hooks?.[event]?.find(matches)
  const permitted = ['node', process.execPath, `"${process.execPath}"`].map(node => `${node} "${script}"`)
  if (!original || original.hooks.length !== 1 || !permitted.includes(original.hooks[0].command) || !fs.existsSync(script))
    throw new Error(`Check the official installation in ~/.codex before linking ${event}`)
  const groups = doc.hooks[event] ??= []
  const existing = groups.find(matches)
  if (existing) {
    if (!existing.hooks.some(h => h.type === 'command' && permitted.includes(h.command)))
      throw new Error(`Conflicting ${event} hook, preserved. Check hooks.json before linking.`)
    continue
  }
  groups.push(original)
  changed = true
}
if (changed) {
  const next = `${file}.${randomUUID()}`
  try {
    fs.writeFileSync(next, `${JSON.stringify(doc, null, 2)}\n`, { flag: 'wx', mode: 0o600 })
    if (read(file) !== before)
      throw new Error('hooks.json changed during setup, preserved.')
    fs.renameSync(next, file)
  }
  finally {
    fs.rmSync(next, { force: true })
  }
}
