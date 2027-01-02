import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { parse as toml } from 'smol-toml'
import { afterEach, expect, it } from 'vitest'
import { parse } from 'yaml'
import { build, sync } from '../scripts/compile.mjs'

const root = fileURLToPath(new URL('../', import.meta.url))
const temporary = []
const read = file => fs.readFileSync(file, 'utf8')
const agent = (plan, role) => toml(plan.outputs.get(`agents/${role}.toml`)).developer_instructions
const roleFiles = fs.readdirSync(path.join(root, 'agents')).sort()
const roles = roleFiles.map(file => path.basename(file, '.toml')).sort()
const core = ['lite-workflow', 'lw-glossary', 'lw-rephrase', 'requirement-flow', 'requirement-task']
const common = fs.readdirSync(path.join(root, 'skills'), { withFileTypes: true })
  .filter(d => d.isDirectory() && !core.includes(d.name))
  .map(d => d.name)
  .sort()
const routePattern = /^- (.+时)，使用 `([a-z0-9-]+)`。$/gmu

afterEach(() => {
  for (const dir of temporary.splice(0))
    fs.rmSync(dir, { recursive: true, force: true })
})

it('keeps maintenance guides outside the host instruction search path', () => {
  for (const dir of [root, path.join(root, 'authoring')]) {
    expect(fs.readdirSync(dir)).not.toContain('AGENTS.md')
    expect(fs.readdirSync(dir)).not.toContain('CLAUDE.md')
  }
  expect(read(path.join(root, 'README.md'))).toContain('(MAINTAINING.md)')
  expect(read(path.join(root, 'MAINTAINING.md'))).toContain('(authoring/SKILL-AUTHORING.md)')
  expect(fs.statSync(path.join(root, 'authoring', 'SKILL-AUTHORING.md')).isFile()).toBe(true)
})

it('ships exactly nine up-to-date roles, with only short conditions and resolvable skill names injected', () => {
  const plan = build('default')
  sync(plan, false)
  expect(roles).toHaveLength(9)
  expect(fs.existsSync(path.join(root, 'authoring/agents'))).toBe(false)
  const manifest = parse(plan.outputs.get('role.yaml'))
  const local = manifest.installation.role_vendor.projections.find(p => p.kind === 'skills').skills
  expect(local).toEqual(fs.readdirSync(path.join(root, 'skills'), { withFileTypes: true }).filter(d => d.isDirectory()).map(d => d.name).sort())
  expect(manifest.installation.project.agents.toSorted()).toEqual(roles)
  expect(manifest.installation.project.read_only_agents).toEqual(['lw-pm-review', 'lw-code-reviewer'])
  expect(manifest.installation.distribution.optional_skills).toEqual(fs.readdirSync(path.join(root, 'extensions/skills')).sort())
  const required = manifest.installation.distribution.required_skill_files
  const development = parse(read(path.join(root, '../../common/development.yaml'))).skills
  expect(required).not.toHaveProperty('grilling')
  expect(development).toContain('grilling')
  const used = new Set()
  for (const role of roles) {
    const raw = agent(plan, role)
    const template = read(path.join(root, 'agents', `${role}.toml`))
    expect(plan.inputsForInstall.get(`agents/${role}.toml`)).toBe(template)
    expect(template).not.toContain('，使用 `')
    const base = toml(template).developer_instructions
    expect(raw.startsWith(base)).toBe(true)
    expect(raw).not.toMatch(/x-lw:|version: 1|authoring\/|retail-promotion|operator-guide|allow_implicit_invocation/u)
    const rules = [...raw.matchAll(routePattern)]
    expect(rules.length).toBe(plan.stats[role].triggers)
    expect(rules.length).toBeGreaterThan(0)
    expect(raw.slice(base.length).trim().split('\n').slice(1)).toEqual(rules.map(match => match[0]))
    for (const [, when, key] of rules) {
      expect([...when].length).toBeLessThanOrEqual(65)
      expect([...Object.keys(required), ...development]).toContain(key)
      expect(['reframe', 'sharpen', 'handoff', 'lw-experience', 'grill-me']).not.toContain(key)
      used.add(key)
    }
  }
  for (const key of common) {
    expect(used.has(key)).toBe(true)
    expect(read(path.join(root, 'skills', key, 'SKILL.md'))).toMatch(/^x-lw:/mu)
    const doc = plan.outputs.get(`skills/${key}/SKILL.md`)
    expect(doc).not.toMatch(/^x-lw:/mu)
    expect(parse(doc.split('---\n')[1]).name).toBe(key)
    const policy = plan.outputs.get(`skills/${key}/agents/openai.yaml`)
    expect(parse(policy.toString()).policy.allow_implicit_invocation).toBe(false)
  }
})

it('limits each profile to the selected industries and the assigned person per role', () => {
  const standard = build('default')
  const retail = build('retail')
  const personal = build('example')
  const changed = (a, b) => roles.filter(role => agent(a, role) !== agent(b, role))
  expect(changed(standard, retail)).toEqual(['lw-pm', 'lw-pm-review', 'lw-test-designer'])
  expect(changed(retail, personal)).toEqual(['lw-pm'])
  expect(agent(personal, 'lw-pm')).toContain('为一线人员编写操作说明时，使用 `operator-guide`。')
  expect(agent(personal, 'lw-pm-review')).toContain('审核零售促销活动规则时，使用 `retail-promotion`。')
  expect(agent(personal, 'lw-test-designer')).toContain('设计零售促销测试用例时')
  expect(standard.outputs.has('skills/retail-promotion/SKILL.md')).toBe(false)
  expect(retail.outputs.has('skills/operator-guide/SKILL.md')).toBe(false)
  expect(personal.outputs.has('skills/operator-guide/SKILL.md')).toBe(true)
  expect(retail.outputs.get('role.yaml')).not.toEqual(personal.outputs.get('role.yaml'))
  for (const [key, bytes] of personal.outputs) {
    expect(key).not.toMatch(/authoring|profiles|personal|lw\.yaml|example-writer/u)
    if (/\.(?:md|yaml|toml)$/u.test(key))
      expect(bytes.toString()).not.toMatch(/^x-lw:|example-writer/mu)
  }
})

function fixture() {
  const repo = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'lw-compile-')))
  temporary.push(repo)
  const dir = path.join(repo, 'bundles/lite-workflow')
  fs.symlinkSync(path.resolve(root, '../../node_modules'), path.join(repo, 'node_modules'), 'junction')
  const inputs = [
    'scripts/compile.mjs',
    'scripts/compose.mjs',
    '../../scripts/lib/agent-rules.mjs',
    'extensions',
    'commands',
    'skills/lite-workflow/references',
    'skills/requirement-flow/references/project.md',
    'skills/requirement-flow/references/solutions.md',
    'agents',
    'authoring/distribution.yaml',
    'authoring/external',
    'authoring/schemas',
    'authoring/profiles/default.yaml',
    '../../capabilities/workflow-tools',
    '../../capabilities/agent-orchestration',
    '../../capabilities/task-framing/capability.yaml',
    ...core.map(key => `skills/${key}/SKILL.md`),
    ...common.map(key => `skills/${key}`),
  ]
  for (const key of inputs)
    fs.cpSync(path.join(root, key), path.join(dir, key), { recursive: true })
  const run = (...args) => spawnSync(process.execPath, ['scripts/compile.mjs', ...args], { cwd: dir, encoding: 'utf8' })
  const write = () => {
    const r = run('--write')
    expect(r.status, r.stderr).toBe(0)
  }
  const at = key => path.join(dir, key)
  const skill = at('skills/new-guide/SKILL.md')
  const add = (body) => {
    fs.mkdirSync(path.dirname(skill), { recursive: true })
    fs.writeFileSync(skill, body)
  }
  return { dir, run, write, at, skill, add }
}
const sample = [
  '---',
  'name: new-guide',
  'description: 演示操作检查',
  'x-lw:',
  '  version: 1',
  '  triggers:',
  '    - agent: lw-pm',
  '      when: 需要交付仓管手册时',
  '---',
  '',
  '# 演示',
  '仅给仓管写明交接时点。',
  '',
].join('\n')

it('keeps technical guidance reachable from author and reviewer roles without injecting the checklists', () => {
  const routes = [
    ['lw-architect', 'lw-architecture', ['design', 'frontend', 'backend', 'rollout']],
    ['lw-developer', 'lw-development', ['design', 'frontend', 'backend', 'rollout']],
    ['lw-code-reviewer', 'lw-code-review', ['design', 'rollout']],
    ['lw-code-reviewer', 'frontend-review', ['frontend']],
    ['lw-code-reviewer', 'backend-review', ['backend']],
    ['lw-test-designer', 'lw-test-cases', ['rollout']],
    ['lw-tester', 'lw-test-cases', ['rollout']],
    ['lw-tester', 'lw-test-execution', []],
  ]
  for (const profile of fs.readdirSync(path.join(root, 'authoring/profiles')).filter(file => file.endsWith('.yaml'))) {
    const plan = build(path.basename(profile, '.yaml'))
    const required = parse(plan.outputs.get('role.yaml')).installation.distribution.required_skill_files
    for (const [role, method, guides] of routes) {
      const instructions = agent(plan, role)
      expect([...instructions.matchAll(routePattern)].map(m => m[2])).toContain(method)
      expect(instructions).not.toMatch(/references\/(?:frontend|backend|rollout|design)\.md|缓存击穿|告警阈值/u)
      const doc = plan.outputs.get(`skills/${method}/SKILL.md`).toString()
      const links = [...doc.matchAll(/\]\(([^)#]+)\)/gu)].map(m => path.posix.join(method, m[1]))
      for (const part of guides) {
        const relative = `references/${part}.md`
        expect(links).toContain(`lw-architecture/${relative}`)
        expect(required['lw-architecture']).toContain(relative)
        const file = `skills/lw-architecture/${relative}`
        expect(plan.outputs.get(file).toString()).toBe(read(path.join(root, file)))
      }
    }
  }
})

it('rejects a broken link inside a nested technical reference before writing the distribution', () => {
  const { at, run } = fixture()
  const guide = at('skills/lw-architecture/references/design.md')
  fs.appendFileSync(guide, '\n[待补的恢复步骤](missing-rollback.md)\n')
  const result = run('--write')
  expect(result.status).toBe(1)
  expect(result.stderr).toContain('lw-architecture/references/design.md')
  expect(result.stderr).toContain('missing-rollback.md')
  expect(fs.existsSync(at('role.yaml'))).toBe(false)
})

it('compiles shared source headers only for selected namespaces and leaves their bodies intact', () => {
  const { at, run, write } = fixture()
  const shared = at('../../capabilities/workflow-tools/skills')
  const original = path.join(shared, 'review-architecture/SKILL.md')
  const sharedDoc = read(original)
  const file = path.join(shared, 'topic/new-guide/SKILL.md')
  fs.mkdirSync(path.dirname(file), { recursive: true })
  const manual = sample.replace(/x-lw:[\s\S]*?\n---/u, '---')
  fs.writeFileSync(file, manual)
  write()
  const pm = at('agents/lw-pm.toml')
  const reviewer = at('agents/lw-code-reviewer.toml')
  const before = read(pm)
  expect(read(reviewer)).not.toContain('review-architecture')
  const preview = run('--preview').stdout
  expect(preview).toContain('评估既有架构、模块耦合或重构边界时，使用 `review-architecture`。')
  expect(preview).toContain('检查实现是否符合既定模块边界时，使用 `review-architecture`。')
  expect(read(pm)).not.toContain('new-guide')
  fs.writeFileSync(file, sample)
  expect(run('--check').status).toBe(1)
  write()
  expect(run('--preview').stdout).toContain('需要交付仓管手册时，使用 `new-guide`。')
  expect(read(pm)).toBe(before)
  expect(read(pm)).not.toContain('仅给仓管')
  expect(read(file)).toBe(sample)
  expect(read(original)).toBe(sharedDoc)
  fs.appendFileSync(original, '\n共享方法改动。\n')
  expect(run('--check').status).toBe(1)
  write()
  expect(read(original)).toBe(`${sharedDoc}\n共享方法改动。\n`)
  expect(run('--check').status).toBe(0)
  expect(fs.existsSync(at('skills/new-guide'))).toBe(false)
  expect(parse(read(at('role.yaml'))).installation.distribution.required_skill_files).toHaveProperty('new-guide')
  fs.writeFileSync(file, manual)
  write()
  expect(read(pm)).toBe(before)
  fs.writeFileSync(file, sample.replace('lw-pm', 'unknown'))
  expect(run('--write').stderr).toContain('new-guide')
  fs.writeFileSync(file, manual)
  fs.mkdirSync(at('authoring/external/review-architecture'))
  fs.writeFileSync(at('authoring/external/review-architecture/lw.yaml'), sample)
  expect(run('--write').stderr).toContain('自研共享技能')
  expect(read(pm)).toBe(before)
}, 20000)

it('never overwrites source headers or bodies and rejects missing rules on local professional skills', () => {
  const { run, at, write, add, skill } = fixture()
  add(sample.replace(/x-lw:[\s\S]*?\n---/u, '---'))
  expect(run('--write').stderr).toContain('new-guide')
  add(sample)
  write()
  const original = read(at('agents/lw-pm.toml'))
  expect(read(skill)).toBe(sample)
  expect(parse(read(at('skills/new-guide/agents/openai.yaml'))).policy.allow_implicit_invocation).toBe(false)
  const changed = `${sample}只改方法，不改条件。\n`
  add(changed)
  expect(run('--check').status).toBe(1)
  write()
  expect(read(skill)).toBe(changed)
  expect(read(at('agents/lw-pm.toml'))).toBe(original)
  const coreFile = at('skills/requirement-task/SKILL.md')
  fs.writeFileSync(coreFile, sample.replace('new-guide', 'requirement-task'))
  expect(run('--write').stderr).toContain('流程入口')
}, 15000)

it('keeps industry and personal examples opt-in, even for skills shared across multiple roles', () => {
  const standard = build('default')
  const team = build('store-team')
  const has = (plan, key) => plan.outputs.has(`skills/${key}/SKILL.md`)
  for (const key of ['retail-promotion', 'retail-stock', 'retail-membership', 'appointment-capacity', 'ecommerce-fulfillment', 'rule-audit', 'metric-reconcile', 'operator-guide', 'decision-brief', 'interaction-copy']) {
    expect(has(team, key)).toBe(true)
    expect(has(standard, key)).toBe(false)
  }
  expect(has(team, 'enterprise-approval')).toBe(false)
  expect(agent(team, 'lw-pm')).toContain('`rule-audit`')
  expect(agent(team, 'lw-pm')).not.toContain('`operator-guide`')
  expect(agent(team, 'lw-pm-review')).toContain('`operator-guide`')
  expect(agent(team, 'lw-pm-review')).not.toContain('`rule-audit`')
  expect(agent(team, 'lw-ui')).toContain('`interaction-copy`')
  for (const role of ['lw-architect', 'lw-developer', 'lw-code-reviewer', 'lw-tester', 'lw-bugfix'])
    expect(agent(team, role)).toBe(agent(standard, role))
  for (const [key, bytes] of team.outputs) {
    if (key.endsWith('SKILL.md') || key.endsWith('.toml') || key === 'role.yaml')
      expect(bytes.toString()).not.toMatch(/^x-lw:|example-(?:writer|analyst|designer)/mu)
  }
})

it('binds every professional scenario to an installed method while keeping its examples out of role text', () => {
  const cases = JSON.parse(read(path.join(root, '__test__/scenarios/expertise.json')))
  const architecture = JSON.parse(read(path.join(root, '__test__/scenarios/architecture.json')))
  cases.push(architecture.skill)
  const plans = new Map()
  for (const item of cases) {
    if (!plans.has(item.profile))
      plans.set(item.profile, build(item.profile))
    const plan = plans.get(item.profile)
    const skill = plan.outputs.get(`skills/${item.skill}/SKILL.md`)
    expect(skill, item.skill).toBeTruthy()
    const raw = agent(plan, item.agent)
    expect([...raw.matchAll(routePattern)].map(match => match[2])).toContain(item.skill)
    expect(new Set([item.positive, item.negative, item.missing]).size).toBe(3)
    for (const detail of [item.positive, item.negative, item.missing, item.observe]) {
      expect(detail.trim()).not.toBe('')
      expect(raw).not.toContain(detail)
    }
  }
  expect(new Set(cases.map(c => c.skill)).size).toBe(cases.length)
  const assignments = JSON.parse(read(path.join(root, '__test__/scenarios/expertise-roles.json')))
  assignments.push(architecture.role)
  expect(assignments.map(c => c.agent).sort()).toEqual(roles)
  for (const { agent: role, profile, expected } of assignments) {
    const lines = [...agent(plans.get(profile), role).matchAll(routePattern)].map(match => match[2])
    expect(lines).toEqual(expect.arrayContaining(expected))
  }
})

it('keeps unselected methods out of every agent and grows only by selected one-line rules', () => {
  const { run, at } = fixture()
  const preview = (...args) => {
    const result = run('--preview', ...args)
    expect(result.status, result.stderr).toBe(0)
    return JSON.parse(result.stdout.trim().split('\n').at(-1)).agents
  }
  const before = preview()
  fs.writeFileSync(at('authoring/profiles/scale.yaml'), 'version: 1\nindustries: [scale]\npersonal: {}\n')
  for (let i = 0; i < 100; i++) {
    const key = `sample-${i}`
    const dir = at(`authoring/industries/scale/${key}`)
    fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(path.join(dir, 'SKILL.md'), sample.replace('new-guide', key)
      .replace('需要交付仓管手册时', `需要核对第${i}号样本时`) + '只在方法里保留此段。'.repeat(500))
  }
  expect(preview()).toEqual(before)
  const selected = preview('--profile', 'scale')
  for (const role of roles.filter(key => key !== 'lw-pm'))
    expect(selected[role]).toEqual(before[role])
  expect(selected['lw-pm'].triggers).toBe(before['lw-pm'].triggers + 100)
  const cost = Array.from({ length: 100 }, (_, i) => `- 需要核对第${i}号样本时，使用 \`sample-${i}\`。\n`).join('').length
  expect(selected['lw-pm'].characters).toBe(before['lw-pm'].characters + cost)
}, 15000)

it('supports one-file changes, body-only edits, idempotence, asset removal and pruning', () => {
  const { run, write, at, skill, add } = fixture()
  write()
  const previous = read(at('agents/lw-pm.toml'))
  const untouched = read(at('agents/lw-tester.toml'))
  add(sample)
  const source = path.join(path.dirname(skill), 'references/notes.md')
  fs.mkdirSync(path.dirname(source))
  fs.writeFileSync(source, '# check')
  expect(run('--check').status).toBe(1)
  expect(run('--preview').stdout).toContain('需要交付仓管手册时')
  expect(read(at('agents/lw-pm.toml'))).toBe(previous)
  write()
  const next = read(at('agents/lw-pm.toml'))
  expect(next).not.toContain('仓管写明交接')
  expect(next).toBe(previous)
  expect(run('--preview').stdout).toContain('需要交付仓管手册时')
  expect(read(at('agents/lw-tester.toml'))).toBe(untouched)
  expect(parse(read(at('role.yaml'))).installation.distribution.required_skill_files['new-guide']).toContain('references/notes.md')
  expect(read(at('skills/new-guide/references/notes.md'))).toBe('# check')
  fs.unlinkSync(source)
  add(`${sample}再补一行。`)
  write()
  expect(read(at('agents/lw-pm.toml'))).toBe(next)
  expect(fs.existsSync(at('skills/new-guide/references/notes.md'))).toBe(false)
  expect(read(at('skills/new-guide/SKILL.md'))).toContain('再补一行')
  const snapshot = read(at('authoring/generated.json'))
  write()
  expect(read(at('authoring/generated.json'))).toBe(snapshot)
  expect(run('--check').status).toBe(0)
  fs.rmSync(path.dirname(skill), { recursive: true })
  write()
  expect(read(at('agents/lw-pm.toml'))).toBe(previous)
  expect(read(at('role.yaml'))).not.toContain('new-guide')
  expect(fs.existsSync(at('skills/new-guide'))).toBe(false)
}, 20000)

it('rejects invalid and conflicting rules before writing any output', () => {
  const { run, at, add } = fixture()
  const plus = value => sample.replace('需要交付仓管手册时', value)
  const invalid = [
    `${sample}[依赖](../no-such-skill/SKILL.md)`,
    sample.replace('lw-pm', 'lw-director'),
    sample.replace('version: 1', 'version: 2'),
    sample.replace('version: 1', 'version: 1\n  version: 1'),
    sample.replace('when:', 'action: run\n      when:'),
    sample.replace('x-lw:', 'lw:'),
    sample.replace('new-guide', 'other-name'),
    sample.replace('    - agent:', '    - agent: lw-pm\n      when: 另一条件时\n    - agent:'),
    plus('""'),
    plus('"第一行\\n第二行"'),
    plus('x'.repeat(65)),
    plus('需要 `other` 时'),
    plus('分析新增或变更的业务动作时'),
    sample.replace('lw-pm', '&owner lw-pm').replace('需要交付仓管手册时', '*owner'),
  ]
  for (const raw of invalid) {
    add(raw)
    const result = run('--write')
    expect(result.status, raw).toBe(1)
    expect(result.stderr).toContain('new-guide')
    expect(fs.readdirSync(at('agents')).sort()).toEqual(roleFiles)
    expect(read(at('agents/lw-pm.toml'))).toBe(read(path.join(root, 'agents/lw-pm.toml')))
    expect(fs.existsSync(at('role.yaml'))).toBe(false)
  }
}, 20000)

it('keeps public files clean on a bad profile, manual edit or unsafe destination', () => {
  const { run, write, at, add } = fixture()
  write()
  const baseline = read(at('role.yaml'))
  const profile = at('authoring/profiles/default.yaml')
  const original = read(profile)
  for (const change of ['industries: [retail]', 'industries: [../other]', 'industries: [a, a]']) {
    fs.writeFileSync(profile, original.replace('industries: []', change))
    expect(run('--write').status).toBe(1)
  }
  fs.writeFileSync(profile, original)
  expect(run('--write', '--profile', '../default').status).toBe(1)
  const guide = at('role.yaml')
  add(sample)
  fs.appendFileSync(guide, '# independent edit')
  const changed = read(guide)
  expect(run('--write').stderr).toContain('手动改动')
  expect(read(guide)).toBe(changed)
  expect(read(at('role.yaml'))).toBe(changed)
  expect(read(at('skills/new-guide/SKILL.md'))).toBe(sample)
  expect(fs.existsSync(at('skills/new-guide/agents/openai.yaml'))).toBe(false)
  fs.writeFileSync(guide, baseline)
  fs.mkdirSync(at('outside'))
  fs.symlinkSync(at('outside'), at('skills/new-guide/agents'), 'junction')
  expect(run('--write').stderr).toContain('符号链接')
  expect(fs.readdirSync(at('outside'))).toEqual([])
  expect(read(at('role.yaml'))).toBe(baseline)
}, 15000)

it('prevents sidecars from enabling manual-only tools or shadowing distributed skills', () => {
  const { run, at, add, skill } = fixture()
  fs.renameSync(at('authoring/external/grilling'), at('authoring/external/sharpen'))
  expect(run('--write').stderr).toContain('手动调用')
  fs.renameSync(at('authoring/external/sharpen'), at('authoring/external/grilling'))
  add(sample.replace('new-guide', 'tdd'))
  fs.renameSync(path.dirname(skill), at('skills/tdd'))
  expect(run('--write').stderr).toContain('重名')
  expect(fs.existsSync(at('role.yaml'))).toBe(false)
})

it('ships the same lead and workflow references in profiles without a new agent or skill', () => {
  const entry = 'skills/lite-workflow'
  const profile = build('retail')
  const manifest = parse(profile.outputs.get('role.yaml')).installation
  expect(manifest.project.agents.toSorted()).toEqual(roles)
  expect(manifest.project.orchestration.skills).not.toContain('lw-lead')
  expect(profile.outputs.has('skills/lw-lead/SKILL.md')).toBe(false)
  const skill = profile.outputs.get(`${entry}/SKILL.md`).toString()
  for (const file of ['references/lw-lead.md', 'references/flow.md', 'references/experience.md']) {
    expect(skill).toContain(`](${file})`)
    expect(manifest.distribution.required_skill_files['lite-workflow']).toContain(file)
    expect(profile.outputs.get(`${entry}/${file}`).toString()).toBe(read(path.join(root, entry, file)))
  }
  const lead = profile.outputs.get(`${entry}/references/lw-lead.md`).toString()
  expect(lead).toMatch(/不再委派负责人.*最多两层/u)
  expect(lead).toMatch(/前置依赖.*验收依据.*并行/u)
  expect(lead).toMatch(/原始回执.*待回.*不重复派发/u)
  expect(lead).toMatch(/专业分歧.*成立条件.*验证办法/u)
  expect(lead).toMatch(/新条件.*受影响岗位.*评估/u)
  expect(lead).toMatch(/存在缺口.*部分完成.*未验证.*已满足/u)
})

it('reuses relevant experience without invoking a command or sharing the current review', () => {
  const guide = read(path.join(root, 'skills/lite-workflow/references/experience.md'))
  const lead = read(path.join(root, 'skills/lite-workflow/references/lw-lead.md'))
  const manual = read(path.join(root, 'commands/lw-experience.md'))
  const promote = read(path.join(root, 'commands/lw-evolution.md'))
  expect(lead).toMatch(/按需.*experience\.md/u)
  expect(guide).toMatch(/hindsight_search_pages.*hindsight_read_page/u)
  expect(guide).toMatch(/核收.*verify-risks/u)
  expect(guide).toMatch(/当前任务.*(排除|不采纳|不采用)/u)
  expect(guide).toContain('跨项目')
  expect(guide).toContain('hindsight_ingest_document')
  expect(guide).toContain('doc_id')
  for (const command of [manual, promote]) {
    expect(command).toContain('明确调用')
    expect(command).toContain('lite-workflow/references/experience.md')
  }
  expect(manual).toMatch(/查询.*总结.*纠正/u)
  expect(promote).toMatch(/反复验证.*规则/u)
})

it('keeps the human decisions and the integration defect handoff in the distributed workflow', () => {
  const standard = build('default')
  const entry = read(path.join(root, 'skills/lite-workflow/SKILL.md'))
  const scenarios = standard.outputs.get('skills/lw-scenarios/SKILL.md')
  const changes = standard.outputs.get('skills/lw-changes/SKILL.md')
  for (const guide of [entry, scenarios, changes]) {
    expect(guide).toContain('](../requirement-flow/references/project.md#小修与登记)')
    expect(guide).not.toMatch(/源码[里中]的文字.*(?:须获准开工|走正式流程)/u)
  }
  expect(scenarios).toMatch(/源码字符串勘误.*局部实现调整.*自检/u)
  expect(entry).toContain('要改动源码且超出小修范围')
  expect(entry).toContain('Claude Code 在这些步骤前停下')
  const workflow = read(path.join(root, 'skills/lite-workflow/references/flow.md'))
  for (const step of ['复述一次', '明确提问并等待本人答复', '技术修订只重做受影响的审核', '交付即停'])
    expect(workflow).toContain(step)
  expect(workflow).toContain('只有开发实现和缺陷修复派单')
  expect(workflow).toContain('历史任务仍核对原登记')
  expect(workflow).toMatch(/负责人实现、自测.*全新测试工程师独立实测/u)
  expect(workflow).toContain('只读 `inputs`')
  const lead = read(path.join(root, 'skills/lite-workflow/references/lw-lead.md'))
  expect(lead).toMatch(/旧版入口.*历史样本.*禁止转发.*阶段结论/u)
  const execution = standard.outputs.get('skills/lw-test-execution/SKILL.md')
  expect(execution).toMatch(/旧版.*新版.*办理/u)
  expect(execution).toContain('另一连接办理')
  expect(execution).toContain('锁按约定释放')
  expect(execution).toMatch(/操作中途.*共享数据.*时点/u)
  for (const method of [execution, standard.outputs.get('skills/lw-code-review/SKILL.md')])
    expect(method).toMatch(/打回.*触发条件.*业务约定/u)
  expect(entry).toContain('负责人交稿用 `submit`')
  expect(agent(standard, 'lw-pm-review')).toContain('goal.useCriteria=true')
  expect(agent(standard, 'lw-tester')).toContain('submit --bug')
  expect(entry).toContain('只确认理解不授权开发')
  expect(agent(standard, 'lw-pm')).toContain('外部产品稿也须逐条校验')
  expect(agent(standard, 'lw-pm-review')).toContain('独立推演成功与拒绝')
  for (const name of ['lw-pm', 'lw-pm-review', 'lw-developer', 'lw-test-designer', 'lw-tester', 'lw-bugfix'])
    expect(agent(standard, name)).not.toMatch(/人工[①②③④]/u)
  expect(workflow).toMatch(/状态机.*前后端逻辑闭环.*分别明确通过/u)
  expect(workflow).toContain('均不授权开工')
  expect(workflow).toContain('修复不限制轮数')
  expect(workflow).toContain('每批都要核对当前授权')
  expect(workflow).toContain('独立复测和必要回归')
  for (const instructions of [workflow, agent(standard, 'lw-tester'), agent(standard, 'lw-bugfix')]) {
    expect(instructions).not.toMatch(/修复额度|追加轮次|剩余轮次|修复预算/u)
  }
  expect(agent(standard, 'lw-architect')).toContain('拒绝自审')
  expect(agent(standard, 'lw-bugfix')).toContain('代码审核、联调或测试')
  expect(agent(standard, 'lw-developer')).toContain('仅可写获准的方案草稿')
  expect(agent(standard, 'lw-developer')).toContain('细化实施计划或准备跨端联调时')
  expect(agent(standard, 'lw-code-reviewer')).toContain('检查实现是否符合既定模块边界时')
  expect(agent(standard, 'lw-code-reviewer')).not.toContain('独立评审架构取舍时')
  expect(agent(standard, 'lw-pm')).toContain('不附请审、代派或内部交接')
  expect(agent(standard, 'lw-tester')).toContain('不同的全新独立会话')
  expect(read(path.join(root, 'skills/lite-workflow/references/recovery.md'))).toContain('代码审核或联调发现的问题由主会话')
})
