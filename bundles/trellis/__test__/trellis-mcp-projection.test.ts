import type { CommonRecord } from '../../../scripts/lib/project-common.js'
import fs from 'node:fs'
import path from 'node:path'
import { parse } from 'smol-toml'
import { expect, it } from 'vitest'
import { checkTools, commonServers } from '../../../scripts/lib/project-common.js'
import { projectHost } from '../../../scripts/lib/project-hosts.js'
import { planMcp } from '../../../scripts/lib/project-mcp.js'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'

it.each(['hindsight', 'basic-memory'] as const)('binds Common and %s to this project on both platforms', async (memory) => {
  const root = path.resolve('example project')
  const manifest = await loadVendorManifest('bundles/trellis/role.yaml')
  const { spec } = manifest.common![memory]
  const record: CommonRecord = { ...spec, hosts: [], explicitHosts: [], checks: checkTools(spec, root) }
  const servers = commonServers(record)
  const claude = planMcp(root, projectHost('claude'), servers, undefined, [])
  const codex = planMcp(root, projectHost('codex'), servers, undefined, [])
  expect(claude.edit!.relative).toBe('.mcp.json')
  expect(codex.edit!.relative).toBe('.codex/config.toml')
  const json = JSON.parse(claude.edit!.after!).mcpServers
  const toml = parse(codex.edit!.after!).mcp_servers as Record<string, unknown>
  for (const result of [json, toml]) {
    const names = ['codegraph', 'context-mode', 'context7']
    if (memory === 'basic-memory')
      names.push(memory)
    expect(Object.keys(result).sort()).toEqual(names.sort())
    expect(result.codegraph.args.slice(-4)).toEqual(['serve', '--mcp', '--path', root])
    if (memory === 'hindsight')
      expect(result).not.toHaveProperty('hindsight')
    else
      expect(result[memory].args).toContain(root)
  }
  expect(fs.existsSync(root)).toBe(false)
})
