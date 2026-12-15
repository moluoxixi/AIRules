// Shared by bundle previews, the installer and the offline project command.
// No knowledge of specific bundles, host paths or a user's home directory.
import { parse as toml } from 'smol-toml'
import { parseDocument, stringify, visit } from 'yaml'

const intro = '条件符合时，读取本项目同版技能目录下对应的 SKILL.md。只用适用方法，不扩大权限。'

function ensure(ok, message) {
  if (!ok)
    throw new Error(message)
}

export function ruleName(key) {
  ensure(typeof key === 'string' && key.length <= 64 && /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/u.test(key), `无效名称 ${key}`)
  return key
}

export function ruleYaml(raw, file) {
  const doc = parseDocument(raw, { strict: true, uniqueKeys: true, merge: false })
  const issues = [...doc.errors, ...doc.warnings]
  ensure(!issues.length, `${file} ${issues.map(e => e.message).join('\n')}`)
  visit(doc, {
    Alias() {
      throw new Error(`${file} 不允许 YAML 别名`)
    },
  })
  return doc.toJS({ maxAliasCount: 0 })
}

function onlyKeys(value, keys) {
  return !!value && typeof value === 'object' && !Array.isArray(value) && Object.keys(value).every(key => keys.includes(key))
}

export function validateRules(rules, file, agents) {
  ensure(onlyKeys(rules, ['version', 'triggers']) && rules.version === 1
    && Array.isArray(rules.triggers) && rules.triggers.length, `${file} 需要 version: 1 和非空 triggers`)
  const seen = new Set()
  for (const rule of rules.triggers) {
    ensure(onlyKeys(rule, ['agent', 'when']) && agents.includes(rule.agent), `${file} 请核对 agent 和 when，允许的岗位为 ${agents.join(', ')}`)
    const { agent, when } = rule
    ensure(!seen.has(agent), `${file} 重复岗位 ${agent}，请合并同一技能的条件`)
    seen.add(agent)
    ensure(typeof when === 'string' && [...when].length <= 64 && /^[\p{L}\p{N}][\p{L}\p{N} 、，（）()/.+_-]*[\p{L}\p{N}）)]$/u.test(when)
      && !/[\r\n]/u.test(when), `${file} ${agent} 的 when 必须为 2 至 64 字的单行条件`)
  }
  return rules
}

export function readRuleDocument(raw, key, file, field, required = true) {
  const input = raw.replaceAll('\r\n', '\n')
  const match = /^---\n([\s\S]*?)\n---\n([\s\S]+)$/u.exec(input)
  ensure(match?.[2].trim(), `${file} 缺少 YAML 头部或正文`)
  const meta = ruleYaml(match[1], file)
  ensure(meta?.name === ruleName(key) && typeof meta.description === 'string' && meta.description.trim()
    && !/[\r\n]/u.test(meta.description) && (!required || onlyKeys(meta, ['name', 'description', field])), `${file} 请核对 name、description 和 ${field}`)
  if (!Object.hasOwn(meta, field)) {
    ensure(!required, `${file} 缺少 ${field}`)
    return { file, rules: undefined, doc: input }
  }
  const rules = meta[field]
  ensure(rules, `${file} 缺少 ${field} 内容`)
  delete meta[field]
  return { file, rules, doc: `---\n${stringify(meta, { lineWidth: 0 })}---\n${match[2]}` }
}

export function routeTable(agents) {
  return new Map(agents.map(agent => [agent, new Map()]))
}

export function bindRoutes(routes, key, rules, file) {
  ruleName(key)
  validateRules(rules, file, [...routes.keys()])
  for (const { agent, when } of rules.triggers) {
    const condition = when.endsWith('时') ? when : `${when}时`
    const table = routes.get(agent)
    const normalized = condition.normalize('NFKC').replaceAll(' ', '').toLowerCase()
    ensure(!table.has(normalized), `${file} 与 ${table.get(normalized)?.key} 在 ${agent} 上条件重复`)
    table.set(normalized, { key, line: `- ${condition}，使用 \`${key}\`。` })
  }
}

export function renderAgentText(role, raw, rules) {
  const template = raw.replaceAll('\r\n', '\n')
  const data = toml(template)
  ensure(data.name === role && typeof data.description === 'string' && data.description.trim()
    && typeof data.developer_instructions === 'string' && data.developer_instructions.trim()
    && !template.includes(intro) && !template.includes('，使用 `'), `${role} 岗位模板格式或生成区错误`)
  if (!rules.size)
    return template
  const lines = [...rules.values()].map(r => r.line)
  const addition = `\n${intro}\n${lines.join('\n')}\n`
  // Keep the original TOML and its non-instruction fields byte-for-byte.
  ensure(/\ndeveloper_instructions = """\n/u.test(template) && template.endsWith('\n"""\n'), `${role} 请将 developer_instructions 放在 TOML 末尾，使用三双引号多行字符串`)
  const result = `${template.slice(0, -4)}${addition}"""\n`
  ensure(toml(result).developer_instructions === data.developer_instructions + addition, `${role} 岗位生成失败`)
  return result
}
