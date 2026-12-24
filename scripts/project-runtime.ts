// Public functions used by installed bundle scripts. Built into one offline module.
export { readRuleDocument, ruleYaml, validateRules } from './lib/agent-rules.mjs'
export { composeProject, projectReport, runPreparedProject } from './lib/project-install.js'
export { assertProjectionDirectory } from './lib/skill-projection.js'
