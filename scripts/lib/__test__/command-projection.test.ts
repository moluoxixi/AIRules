import type { HostConfig } from '../types/hosts.js'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { parse } from 'yaml'
import { projectCommandsToHost, verifyCommandsForHost } from '../command-projection.js'
import { readCommandSource } from '../command-source.js'
import { findHostConfig, resolveHostPaths } from '../hosts.js'
import { projectHostById } from '../install.js'
import { verifyHost } from '../verify.js'

const temporaryRoots: string[] = []

afterEach(() => {
  vi.restoreAllMocks()
  for (const root of temporaryRoots.splice(0))
    fs.rmSync(root, { recursive: true, force: true })
})

function write(filename: string, content: string, mode = 0o644): void {
  fs.mkdirSync(path.dirname(filename), { recursive: true })
  fs.writeFileSync(filename, content, { mode })
}

function fixture(host: string | HostConfig = 'codex') {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-command-projection-'))
  temporaryRoots.push(root)
  const userHome = path.join(root, 'user')
  const moluoHome = path.join(root, 'airules')
  const config = typeof host === 'string' ? findHostConfig(host)! : host
  const { hostHome } = resolveHostPaths(config, userHome)
  fs.mkdirSync(hostHome, { recursive: true })
  fs.mkdirSync(path.join(moluoHome, 'vendor', 'commands'), { recursive: true })
  const command = (name: string, body = `Run ${name}. $ARGUMENTS\n`) => {
    const filename = path.join(moluoHome, 'vendor', 'commands', `${name}.md`)
    write(filename, body)
    return filename
  }
  const bundle = (name: string, body = 'Use {{COMMAND_DIR}}/scripts/run.sh.\n') => {
    const directory = path.join(moluoHome, 'vendor', 'commands', name)
    write(path.join(directory, 'COMMAND.md'), body)
    return directory
  }
  return {
    root,
    userHome,
    moluoHome,
    config,
    hostHome,
    command,
    bundle,
    project: () => projectCommandsToHost(config, moluoHome, userHome),
    verify: () => verifyCommandsForHost(config, moluoHome, userHome),
  }
}

describe('host-local command projection', () => {
  it.each(['claude', 'cursor', 'qoder', 'trae-cn', 'opencode'])('uses native commands for %s without shared skill wrappers', (host) => {
    const f = fixture(host)
    const source = f.command('learn')
    expect(f.project()).toBe(1)
    const entry = path.join(f.hostHome, 'commands', 'learn.md')
    const { metadata, body } = readCommandSource(entry)
    expect(metadata.description).toContain('Manually run the learn command')
    expect(body).toBe('Run learn. $ARGUMENTS\n')
    expect(fs.readFileSync(source, 'utf8')).toBe('Run learn. $ARGUMENTS\n')
    expect(fs.existsSync(path.join(f.userHome, '.agents', 'skills', 'learn'))).toBe(false)
    expect(fs.existsSync(path.join(f.hostHome, 'skills', 'learn'))).toBe(false)
    if (host === 'claude')
      expect(metadata).toMatchObject({ 'disable-model-invocation': true, 'user-invocable': true })
    expect(f.verify).not.toThrow()
  })

  it.each(['""', '"  "', '', 'null'])('creates explicit-only Codex skills with default description for %j', (description) => {
    const f = fixture()
    f.command('learn', `---\ndescription: ${description}\n---\nRecord the lesson. $ARGUMENTS\n`)
    f.project()
    const skill = path.join(f.hostHome, 'skills', 'learn')
    const contents = fs.readFileSync(path.join(skill, 'SKILL.md'), 'utf8')
    expect(contents).toContain('name: learn')
    expect(contents).toContain('description: Manually run the learn command.')
    expect(contents).toContain('disable-model-invocation: true')
    expect(contents).toContain('user-invocable: true')
    expect(contents).toContain('$ARGUMENTS')
    expect(parse(fs.readFileSync(path.join(skill, 'agents', 'openai.yaml'), 'utf8')))
      .toEqual({ policy: { allow_implicit_invocation: false } })
    expect(fs.existsSync(path.join(f.moluoHome, 'vendor', 'skills', 'learn'))).toBe(false)
    expect(f.verify).not.toThrow()
  })

  it('preserves package resources, executable modes, description and unrelated policy metadata', () => {
    const f = fixture()
    const source = f.bundle('learn', '---\ndescription: Save verified lessons.\n---\nUse {{COMMAND_DIR}}/scripts/run.sh.\n')
    write(path.join(source, 'scripts', 'run.sh'), '#!/bin/sh\nexit 0\n', 0o755)
    write(path.join(source, 'references', 'guide.md'), 'Resource only.\n')
    write(path.join(source, 'agents', 'openai.yaml'), 'interface:\n  display_name: Learn\npolicy:\n  allow_implicit_invocation: true\n  custom: keep\n')
    f.project()
    const skill = path.join(f.hostHome, 'skills', 'learn')
    expect(fs.readFileSync(path.join(skill, 'SKILL.md'), 'utf8')).toContain('description: Save verified lessons.')
    expect(fs.readFileSync(path.join(skill, 'SKILL.md'), 'utf8')).toContain(skill.split(path.sep).join('/'))
    expect(fs.readFileSync(path.join(skill, 'references', 'guide.md'), 'utf8')).toBe('Resource only.\n')
    if (process.platform !== 'win32')
      expect(fs.statSync(path.join(skill, 'scripts', 'run.sh')).mode & 0o777).toBe(0o755)
    expect(parse(fs.readFileSync(path.join(skill, 'agents', 'openai.yaml'), 'utf8'))).toEqual({
      interface: { display_name: 'Learn' },
      policy: { allow_implicit_invocation: false, custom: 'keep' },
    })
    expect(f.verify).not.toThrow()
  })

  it('keeps native package Markdown resources outside the commands directory', () => {
    const f = fixture('claude')
    const source = f.bundle('learn')
    write(path.join(source, 'references', 'guide.md'), 'Not a second command.\n')
    f.project()
    expect(fs.readdirSync(path.join(f.hostHome, 'commands'))).toEqual(['learn.md'])
    expect(fs.readFileSync(path.join(f.hostHome, 'commands', 'learn.md'), 'utf8'))
      .toContain(path.join(f.hostHome, '.airules-command-assets', 'learn').split(path.sep).join('/'))
    expect(fs.readFileSync(path.join(f.hostHome, '.airules-command-assets', 'learn', 'references', 'guide.md'), 'utf8'))
      .toBe('Not a second command.\n')
  })

  it('warns for an unverified host and uses its declared private skills directory', () => {
    const f = fixture({ id: 'example', homeRelPath: '.example', skillsDirName: 'skills-private' })
    const warning = vi.spyOn(console, 'warn').mockImplementation(() => {})
    f.command('learn')
    f.project()
    expect(fs.existsSync(path.join(f.hostHome, 'skills-private', 'learn', 'SKILL.md'))).toBe(true)
    expect(warning).toHaveBeenCalledWith(expect.stringContaining('尚未确认'))
  })

  it('integrates with host installation and verification while keeping ordinary skills unchanged', async () => {
    const f = fixture()
    f.command('learn')
    write(path.join(f.moluoHome, 'vendor', 'skills', 'review', 'SKILL.md'), '---\nname: review\ndescription: Review code.\n---\nReview.\n')
    expect(projectHostById('codex', f.userHome, f.moluoHome)).toEqual({ success: true })
    const normalSkill = path.join(f.userHome, '.agents', 'skills', 'review')
    expect(fs.readFileSync(path.join(normalSkill, 'SKILL.md'), 'utf8')).not.toContain('disable-model-invocation')
    expect(fs.existsSync(path.join(normalSkill, 'agents', 'openai.yaml'))).toBe(false)
    expect(fs.existsSync(path.join(f.userHome, '.agents', 'skills', 'learn'))).toBe(false)
    expect(await verifyHost('codex', f.moluoHome, f.userHome)).toBe(true)
    fs.rmSync(path.join(f.hostHome, 'skills', 'learn', 'agents', 'openai.yaml'))
    expect(await verifyHost('codex', f.moluoHome, f.userHome)).toBe(false)
  })

  it('updates and removes owned commands while preserving unrelated user commands', () => {
    const f = fixture('opencode')
    const old = f.command('old')
    const kept = f.command('kept', 'First version.\n')
    f.project()
    write(path.join(f.hostHome, 'commands', 'personal.md'), 'User owned.\n')
    fs.rmSync(old)
    write(kept, 'Second version.\n')
    f.command('new')
    f.project()
    expect(fs.readdirSync(path.join(f.hostHome, 'commands')).sort()).toEqual(['kept.md', 'new.md', 'personal.md'])
    expect(fs.readFileSync(path.join(f.hostHome, 'commands', 'kept.md'), 'utf8')).toContain('Second version.')
    expect(fs.readFileSync(path.join(f.hostHome, 'commands', 'personal.md'), 'utf8')).toBe('User owned.\n')
    expect(f.verify).not.toThrow()
  })

  it('preflights all outputs before overwriting an unmanaged command', () => {
    const f = fixture('claude')
    f.command('alpha')
    f.command('zeta')
    write(path.join(f.hostHome, 'commands', 'zeta.md'), 'My command.\n')
    expect(f.project).toThrow(/unmanaged or locally modified/u)
    expect(fs.existsSync(path.join(f.hostHome, 'commands', 'alpha.md'))).toBe(false)
    expect(fs.readFileSync(path.join(f.hostHome, 'commands', 'zeta.md'), 'utf8')).toBe('My command.\n')
  })

  it('preserves local edits during updates and deletion, then repairs missing managed output', () => {
    const f = fixture('claude')
    const source = f.command('learn')
    f.project()
    const installed = path.join(f.hostHome, 'commands', 'learn.md')
    write(installed, 'Locally edited.\n')
    expect(f.verify).toThrow(/Missing or changed/u)
    expect(f.project).toThrow(/locally modified/u)
    fs.rmSync(source)
    expect(f.project).toThrow(/locally modified/u)
    expect(fs.readFileSync(installed, 'utf8')).toBe('Locally edited.\n')
    fs.rmSync(installed)
    f.command('learn', 'Changed source.\n')
    expect(f.project).not.toThrow()
    expect(fs.readFileSync(installed, 'utf8')).toContain('Changed source.')
  })

  it('removes only owned package files and keeps user additions', () => {
    const f = fixture()
    const source = f.bundle('learn')
    write(path.join(source, 'references', 'old.md'), 'Old reference.\n')
    f.project()
    const skill = path.join(f.hostHome, 'skills', 'learn')
    write(path.join(skill, 'personal.txt'), 'Keep this.\n')
    fs.rmSync(source, { recursive: true })
    f.project()
    expect(fs.readdirSync(skill)).toEqual(['personal.txt'])
    expect(f.verify).not.toThrow()
  })

  it('converts the same host between fallback and native without leaving duplicate entries', () => {
    const f = fixture()
    f.command('learn')
    f.project()
    const native: HostConfig = { ...f.config, commands: { format: 'markdown', relDir: 'commands', invocationPolicy: 'native' } }
    projectCommandsToHost(native, f.moluoHome, f.userHome)
    expect(fs.existsSync(path.join(f.hostHome, 'skills', 'learn'))).toBe(false)
    expect(fs.existsSync(path.join(f.hostHome, 'commands', 'learn.md'))).toBe(true)
    f.project()
    expect(fs.existsSync(path.join(f.hostHome, 'commands', 'learn.md'))).toBe(false)
    expect(fs.existsSync(path.join(f.hostHome, 'skills', 'learn', 'SKILL.md'))).toBe(true)
    expect(f.verify).not.toThrow()
  })

  it('rolls back partially written output and ownership after a write fails', () => {
    const f = fixture('claude')
    const alpha = f.command('alpha', 'Old alpha.\n')
    const zeta = f.command('zeta', 'Old zeta.\n')
    f.project()
    const before = fs.readFileSync(path.join(f.hostHome, 'commands', 'alpha.md'), 'utf8')
    write(alpha, 'New alpha.\n')
    write(zeta, 'New zeta.\n')
    const rename = fs.renameSync
    let failed = false
    vi.spyOn(fs, 'renameSync').mockImplementation((from, to) => {
      if (!failed && String(to).endsWith('zeta.md')) {
        failed = true
        throw new Error('Simulated write failure')
      }
      rename(from, to)
    })
    expect(f.project).toThrow(/Simulated write failure/u)
    expect(fs.readFileSync(path.join(f.hostHome, 'commands', 'alpha.md'), 'utf8')).toBe(before)
    expect(fs.readFileSync(path.join(f.hostHome, 'commands', 'zeta.md'), 'utf8')).toContain('Old zeta.')
    write(alpha, 'Old alpha.\n')
    write(zeta, 'Old zeta.\n')
    expect(f.verify).not.toThrow()
    expect(fs.readdirSync(path.join(f.hostHome, 'commands')).sort()).toEqual(['alpha.md', 'zeta.md'])
  })

  it('refuses symlink destinations without touching their external files', () => {
    const f = fixture()
    f.command('learn')
    const external = path.join(f.root, 'external')
    fs.mkdirSync(external)
    write(path.join(external, 'personal.md'), 'Keep me.\n')
    fs.symlinkSync(external, path.join(f.hostHome, 'skills'), process.platform === 'win32' ? 'junction' : 'dir')
    expect(f.project).toThrow(/symlink/u)
    expect(fs.readdirSync(external)).toEqual(['personal.md'])
  })

  it('rejects a pre-existing private skill package and case aliases', () => {
    const f = fixture()
    f.command('learn')
    const existing = path.join(f.hostHome, 'skills', 'learn')
    write(path.join(existing, 'SKILL.md'), 'User skill.\n')
    expect(f.project).toThrow(/unmanaged directory/u)
    fs.renameSync(existing, path.join(f.hostHome, 'skills', 'Learn'))
    expect(f.project).toThrow(/case collision/u)
  })

  it('rejects conflicts with user-owned canonical skills', () => {
    const f = fixture('claude')
    f.command('learn')
    write(path.join(f.userHome, '.agents', 'skills', 'learn', 'SKILL.md'), 'User skill.\n')
    expect(f.project).toThrow(/conflicts with an existing skill/u)
  })

  it.each(['policy: []\n', 'policy: null\n', 'policy: {}\npolicy: {}\n', 'policy: &policy {}\nother: *policy\n'])('rejects invalid bundled policy before creating host files (%s)', (policy) => {
    const f = fixture()
    const source = f.bundle('learn')
    write(path.join(source, 'agents', 'openai.yaml'), policy)
    expect(f.project).toThrow(/policy|YAML/u)
    expect(fs.existsSync(path.join(f.hostHome, 'skills'))).toBe(false)
  })

  it('uses source inventory to detect complete deletion or stale generated output', () => {
    const f = fixture()
    const source = f.command('learn')
    f.project()
    fs.rmSync(path.join(f.hostHome, 'skills'), { recursive: true })
    expect(f.verify).toThrow(/Missing or changed/u)
    f.project()
    write(source, 'New behavior.\n')
    expect(f.verify).toThrow(/Missing or changed/u)
    f.project()
    fs.rmSync(source)
    expect(f.verify).toThrow(/inventory differs/u)
    f.project()
    expect(f.verify).not.toThrow()
  })
})
