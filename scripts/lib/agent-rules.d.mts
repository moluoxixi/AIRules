export interface Rules {
  version: 1
  triggers: { agent: string, when: string }[]
}
type AgentRoutes = Map<string, { key: string, line: string }>
export function ruleName(key: unknown): string
export function ruleYaml(raw: string, file: string): unknown
export function validateRules(value: unknown, file: string, agents: string[]): Rules
export function readRuleDocument(raw: string, key: string, file: string, field: string, required?: boolean): { file: string, rules: Rules | undefined, doc: string }
export function routeTable(agents: string[]): Map<string, AgentRoutes>
export function bindRoutes(routes: Map<string, AgentRoutes>, key: string, rules: Rules, file: string): void
export function renderAgentText(role: string, raw: string, rules: AgentRoutes): string
