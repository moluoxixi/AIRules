import fs from 'node:fs'
import path from 'node:path'
import { parse } from 'smol-toml'
import { expect, it } from 'vitest'
import { loadMcpCatalog } from '../../../scripts/lib/mcp-catalog.js'
import { projectHost } from '../../../scripts/lib/project-hosts.js'
import { planMcp } from '../../../scripts/lib/project-mcp.js'

it('binds the shared development servers to the selected project on each platform', () => {
  const root = path.resolve('example project')
  expect(fs.existsSync(root)).toBe(false)
  const servers = Object.assign({}, ...['common', 'coding', 'frontend'].map((name) => {
    const catalog = loadMcpCatalog(path.resolve('capabilities', name, 'mcps.json'))
    expect(catalog.setup).toEqual([])
    return catalog.servers
  }))
  const claude = planMcp(root, projectHost('claude'), servers, undefined, [])
  const codex = planMcp(root, projectHost('codex'), servers, undefined, [])
  expect(claude.edit!.relative).toBe('.mcp.json')
  expect(codex.edit!.relative).toBe('.codex/config.toml')
  const json = JSON.parse(claude.edit!.after!).mcpServers
  const toml = parse(codex.edit!.after!).mcp_servers as Record<string, unknown>
  const codegraph = { command: 'npx', args: ['-y', '@colbymchenry/codegraph', 'serve', '--mcp', '--path', root] }
  expect(json.codegraph).toEqual({ type: 'stdio', ...codegraph })
  expect(toml.codegraph).toEqual(codegraph)
  expect(json.hindsight).toEqual({ type: 'http', url: 'http://localhost:8888/mcp/' })
  expect(toml.hindsight).toEqual({ url: 'http://localhost:8888/mcp/' })
  for (const result of [json, toml])
    expect(Object.keys(result).sort()).toEqual(['codegraph', 'context7', 'hindsight', 'playwright', 'sequential-thinking'])
  expect(fs.existsSync(root)).toBe(false)
})
