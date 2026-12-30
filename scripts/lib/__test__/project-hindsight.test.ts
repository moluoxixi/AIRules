import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { stringify } from 'smol-toml'
import { expect, it, vi } from 'vitest'
import { hindsightStatus, setHindsightProject } from '../project-hindsight.js'

it('checks the selected Codex instance, the Claude user registration and project shadowing', ({ onTestFinished }) => {
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hindsight-home-')))
  onTestFinished(() => {
    vi.restoreAllMocks()
    vi.unstubAllEnvs()
    fs.rmSync(home, { recursive: true, force: true })
  })
  const root = path.join(home, 'work')
  const codex = path.join(home, 'second instance')
  const runtime = path.join(home, '.hindsight/coding-agents')
  const dist = path.join(runtime, 'dist')
  vi.spyOn(os, 'homedir').mockReturnValue(home)
  vi.stubEnv('CODEX_HOME', codex)
  vi.stubEnv('CLAUDE_CONFIG_DIR', undefined)
  vi.stubEnv('HINDSIGHT_CONFIG', undefined)
  function write(file: string, data: unknown) {
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.writeFileSync(file, typeof data === 'string' ? data : JSON.stringify(data))
  }
  fs.mkdirSync(root)
  setHindsightProject(home, root, true)
  const check = () => hindsightStatus(home, root, ['codex', 'claude'])
  expect(check().ready).toBe(false)
  write(path.join(runtime, 'package.json'), { name: '@vectorize-io/hindsight-coding-agents', version: '0.10.1' })
  const mcp = path.join(dist, 'mcp-server.js')
  write(mcp, '')
  const server = (harness: string) => ({ command: 'node', args: [mcp], env: { HINDSIGHT_MCP_HARNESS: harness } })
  const extra = { hooks: [{ type: 'command', command: 'mine' }] }
  for (const host of ['codex', 'claude']) {
    const hooks = Object.fromEntries(Object.entries({ SessionStart: '-sessionstart', UserPromptSubmit: '', Stop: '-stop' })
      .map(([event, suffix]) => {
        const file = path.join(dist, `${host + suffix}-hook.js`)
        write(file, '')
        return [event, [extra, { hooks: [{ type: 'command', command: `node "${file}"` }] }]]
      }))
    write(path.join(home, host === 'codex' ? '.codex/hooks.json' : '.claude/settings.json'), { hooks })
    write(path.join(home, host === 'codex' ? '.agents' : '.claude', 'skills/hindsight-coding-agent/SKILL.md'), 'official')
  }
  write(path.join(home, '.claude.json'), { mcpServers: { hindsight: server('claude-code') } })
  const config = stringify({ features: { hooks: true }, mcp_servers: { hindsight: server('codex') } })
  write(path.join(home, '.codex/config.toml'), config)
  expect(check().message).toContain('CODEX_HOME')
  write(path.join(codex, 'config.toml'), config)
  const file = path.join(codex, 'hooks.json')
  write(file, { hooks: { Stop: [extra] } })
  expect(check().message).toContain('SessionStart')
  const link = () => execFileSync(process.execPath, ['capabilities/hindsight/skills/hindsight-deployment/scripts/link-codex-hooks.mjs'], {
    env: { ...process.env, HOME: home, USERPROFILE: home, CODEX_HOME: codex },
    stdio: 'pipe',
  })
  link()
  const once = fs.readFileSync(file, 'utf8')
  link()
  expect(fs.readFileSync(file, 'utf8')).toBe(once)
  const { hooks } = JSON.parse(once)
  expect(hooks.Stop).toHaveLength(2)
  expect(hooks.Stop[0]).toEqual(extra)
  expect(hooks.SessionStart).toHaveLength(1)
  expect(check().ready).toBe(true)
  const child = path.join(root, 'api')
  const sibling = `${root}-old`
  fs.mkdirSync(child)
  fs.mkdirSync(sibling)
  const userFile = path.join(home, '.hindsight/coding-agent.json')
  const parent = fs.readFileSync(userFile, 'utf8')
  expect(hindsightStatus(home, child, ['codex', 'claude']).ready).toBe(true)
  expect(hindsightStatus(home, sibling, ['codex']).message).toContain('未确认白名单')
  setHindsightProject(home, child, true)
  expect(fs.readFileSync(userFile, 'utf8')).toBe(parent)
  setHindsightProject(home, child, false)
  expect(fs.readFileSync(userFile, 'utf8')).toBe(parent)
  write(userFile, { optInOnly: true, optInPaths: ['~/work/'] })
  expect(hindsightStatus(home, child, ['codex']).ready).toBe(true)
  expect(hindsightStatus(home, sibling, ['codex']).ready).toBe(false)
  write(userFile, parent)
  const conflicting = once.replace('node ', 'echo ')
  write(file, conflicting)
  expect(check().message).toContain('Stop')
  expect(() => link()).toThrow(/Conflicting Stop/u)
  expect(fs.readFileSync(file, 'utf8')).toBe(conflicting)
  write(file, once)
  write(path.join(root, '.mcp.json'), { mcpServers: { hindsight: { command: 'custom' } } })
  expect(check().message).toContain('同名 MCP')
  vi.stubEnv('HINDSIGHT_CONFIG', path.join(root, 'coding-agent.json'))
  expect(() => setHindsightProject(home, root, true)).toThrow(/outside the project/u)
  expect(fs.existsSync(path.join(root, 'coding-agent.json'))).toBe(false)
})
