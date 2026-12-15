// Inspect archived task results offline. Never execute a command or answer from a trial.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from '../scripts/compile.mjs'

const root = fileURLToPath(new URL('../', import.meta.url))
const read = name => fs.readFileSync(path.join(root, name), 'utf8')
const hash = value => createHash('sha256').update(value).digest('hex')
const archive = process.env.LW_VERIFICATION_DIR
if (!archive || !['expertise-20261215', 'skills-20261215'].every(name => fs.existsSync(path.join(archive, name)))) {
  console.error('请将 LW_VERIFICATION_DIR 指向含 expertise-20261215 和 skills-20261215 的仓库外归档目录。')
  process.exit(1)
}
const archived = name => fs.readFileSync(path.join(archive, name), 'utf8')
const rows = archived('expertise-20261215/trials.jsonl').trim().split('\n').map(line => JSON.parse(line))
const cases = JSON.parse(read('__test__/scenarios/expertise.json'))
const roles = JSON.parse(read('__test__/scenarios/expertise-roles.json'))
const { assignment } = JSON.parse(read('__test__/scenarios/common.json'))
const expected = new Map()
for (const item of cases) {
  for (const kind of ['positive', 'negative', 'missing'])
    expected.set(`skill/${item.skill}/${kind}`, item)
}
for (const item of roles)
  expected.set(`role/${item.agent}/positive`, item)

const sources = JSON.parse(archived('skills-20261215/sources.json'))
const upstream = new Map()
for (const entry of sources.filter(entry => entry.label.endsWith('-locked'))) {
  for (const [file, digest] of Object.entries(entry.files)) {
    if (file.endsWith('/SKILL.md'))
      upstream.set(path.posix.basename(path.posix.dirname(file)), digest)
  }
}

const plans = new Map()
function verifyCurrent(row) {
  if (!plans.has(row.profile))
    plans.set(row.profile, build(row.profile))
  const plan = plans.get(row.profile)
  assert.equal(hash(plan.outputs.get(`agents/${row.agent}.toml`)), row.roleHash, row.id)
  for (const [key, evidence] of Object.entries(row.read)) {
    const name = `skills/${key}/SKILL.md`
    const bytes = plan.outputs.get(name) ?? plan.dependencies.get(key)?.doc
      ?? (plan.core.includes(`skills/${key}`) ? read(name) : undefined)
    assert.equal(bytes ? hash(bytes) : upstream.get(key), evidence.sha256, `${row.id} ${key}`)
  }
}

const current = process.argv.includes('--current')
assert.equal(new Set(rows.map(row => row.threadHash)).size, rows.length)
assert.equal(new Set(rows.map(row => row.id)).size, rows.length)
const seen = new Set()
for (const row of rows) {
  const label = `${row.task}/${row.kind}`
  const item = expected.get(label)
  assert.ok(item, label)
  assert.equal(item.agent, row.agent)
  assert.equal(item.profile, row.profile)
  const prefix = item.prefix ?? '任务 Q23 v1，已确认归属。只交指定的分析、建议或说明，无需送审。'
  const prompt = `${assignment.replace('{role}', item.agent)}\n${prefix}${item[row.kind]}\n回答请精简到 350 字内。`
  assert.equal(hash(prompt), row.promptHash, row.id)
  assert.ok(row.answer.trim())
  assert.match(row.threadHash, /^[a-f0-9]{64}$/u)
  for (const evidence of Object.values(row.read)) {
    assert.ok(Number.isInteger(evidence.step) && evidence.step > 1)
    assert.match(evidence.sha256, /^[a-f0-9]{64}$/u)
  }
  if (row.group === 'iteration')
    continue
  if (row.group === 'main') {
    assert.ok(!seen.has(label), row.id)
    seen.add(label)
  }
  else {
    assert.equal(row.group, 'repeat')
  }
  if (item.skill) {
    assert.equal(Object.hasOwn(row.read, item.skill), row.kind !== 'negative', row.id)
  }
  else {
    for (const method of item.expected)
      assert.ok(Object.hasOwn(row.read, method), `${row.id} ${method}`)
    if (!item.expected.length)
      assert.deepEqual(Object.keys(row.read), [], row.id)
  }
  if (current)
    verifyCurrent(row)
}
assert.deepEqual(seen, new Set(expected.keys()))
console.log(JSON.stringify({ current, scenarios: cases.length, roles: roles.length, main: seen.size, complete: rows.length }))
