// AIRules places this pinned entry next to its portable runtime before invoking it.
// The same file remains callable in a project without the AIRules checkout.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { composeProject, readRuleDocument, ruleYaml, validateRules } from './airules.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const role = 'lite-workflow'

function text(root, relative) {
  const file = path.join(fs.realpathSync(root), relative)
  if (!fs.lstatSync(file).isFile() || fs.realpathSync(file) !== file)
    throw new Error(`编排输入必须为普通文件 ${file}`)
  return fs.readFileSync(file, 'utf8')
}

// Only the selected first-party headers and explicitly bound external skills
// contribute rules. No user paths or upstream instructions are persisted.
function prepare({ format, role: selected, project, packages, roleSource, skills, requiredSkillFiles }) {
  if (format !== 1 || selected !== role || project.orchestration?.field !== 'x-lw')
    throw new Error('LW 安装脚本与岗位清单不匹配')
  const declared = project.agents.map(name => `${name}.toml`).sort()
  const originals = fs.readdirSync(path.join(roleSource, 'agents')).filter(name => name.endsWith('.toml')).sort()
  if (!declared.length || JSON.stringify(declared) !== JSON.stringify(originals))
    throw new Error('LW 安装脚本与岗位清单不匹配')
  const config = project.orchestration
  const templates = Object.fromEntries(project.agents.map(name => [name, text(roleSource, `agents/${name}.toml`)]))
  const rules = {}
  const assets = new Map(skills.map(skill => [skill.name, skill]))
  for (const key of config.skills) {
    const skill = assets.get(key)
    if (!skill?.owned || ['lite-workflow', 'requirement-flow', 'requirement-task', 'compose-agents'].includes(key))
      throw new Error(`只允许套装已选的自有专业技能 ${key}`)
    const doc = readRuleDocument(text(skill.source, 'SKILL.md'), key, `${key}/SKILL.md`, config.field, false)
    rules[key] = validateRules(doc.rules, doc.file, project.agents)
  }
  for (const key of config.external) {
    const skill = assets.get(key)
    if (!skill || skill.owned || !['codebase-design', 'grilling', 'tdd'].includes(key))
      throw new Error(`外部技能未绑定 ${key}`)
    const file = `authoring/external/${key}/lw.yaml`
    const sidecar = ruleYaml(text(roleSource, file), file)
    if (Object.keys(sidecar).length !== 1)
      throw new Error(`${file} 只允许 x-lw`)
    rules[key] = validateRules(sidecar[config.field], file, project.agents)
  }
  const base = { format, role, project, packages, requiredSkillFiles, templates, rules }
  fs.writeFileSync(path.join(here, 'base.json'), `${JSON.stringify(base, null, 2)}\n`, { flag: 'wx' })
}

try {
  const [action = '--preview', ...extra] = process.argv.slice(2)
  if (extra.length || !['--airules-install', '--preview', '--check', '--write'].includes(action))
    throw new Error('node .airules/lite-workflow.runtime/compose.mjs [--preview|--write|--check]')
  if (action === '--airules-install') {
    prepare(JSON.parse(fs.readFileSync(0, 'utf8')))
  }
  else {
    const root = path.resolve(here, '../..')
    if (here !== path.join(root, '.airules', `${role}.runtime`))
      throw new Error('请使用项目内已安装的编排工具')
    console.log(JSON.stringify(composeProject(root, role, action), null, 2))
  }
}
catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
