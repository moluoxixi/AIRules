import type { HostConfig } from '../types/hosts.js'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { projectCommandsToHost, verifyCommandsForHost } from '../command-projection.js'
import { findHostConfig, resolveHostPaths } from '../hosts.js'
import { projectHostById } from '../install.js'

const temporaryRoots: string[] = []

// Exercise the general Skill fallback independently of the native adapter.
const nativeCommands = findHostConfig('claude')!.commands
afterEach(() => {
  findHostConfig('claude')!.commands = nativeCommands
  vi.restoreAllMocks()
  for (const root of temporaryRoots.splice(0))
    fs.rmSync(root, { recursive: true, force: true })
})

function write(filename: string, contents: string): string {
  fs.mkdirSync(path.dirname(filename), { recursive: true })
  fs.writeFileSync(filename, contents)
  return filename
}

function fixture(host = 'codex') {
  // Match the canonical destination observed by the rename failure fixture on macOS.
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'airules-command-review-')))
  temporaryRoots.push(root)
  const userHome = path.join(root, 'user')
  const moluoHome = path.join(root, 'airules')
  const config = findHostConfig(host)!
  const { hostHome } = resolveHostPaths(config, userHome)
  fs.mkdirSync(hostHome, { recursive: true })
  const sourceRoot = path.join(moluoHome, 'vendor', 'commands')
  const command = () => write(path.join(sourceRoot, 'review.md'), 'Review the requested change.\n')
  const bundle = () => {
    const directory = path.join(sourceRoot, 'review')
    write(path.join(directory, 'COMMAND.md'), 'Use {{COMMAND_DIR}}/payload.\n')
    return directory
  }
  return {
    root,
    userHome,
    moluoHome,
    hostHome,
    config,
    command,
    bundle,
    project: () => projectCommandsToHost(config, moluoHome, userHome),
    verify: () => verifyCommandsForHost(config, moluoHome, userHome),
  }
}

describe('command projection update regressions', () => {
  it('replaces a stale internal skill link when the same name becomes a fallback command', () => {
    const f = fixture()
    f.command()
    const oldSkill = path.join(f.moluoHome, 'vendor', 'skills', 'review')
    fs.mkdirSync(path.dirname(oldSkill), { recursive: true })
    const privateSkill = path.join(f.hostHome, 'skills', 'review')
    const canonicalSkill = path.join(f.userHome, '.agents', 'skills', 'review')
    for (const target of [privateSkill, canonicalSkill]) {
      fs.mkdirSync(path.dirname(target), { recursive: true })
      fs.symlinkSync(oldSkill, target, process.platform === 'win32' ? 'junction' : 'dir')
    }

    expect(() => projectHostById('codex', f.userHome, f.moluoHome)).not.toThrow()
    expect(fs.lstatSync(privateSkill).isSymbolicLink()).toBe(false)
    expect(fs.readFileSync(path.join(privateSkill, 'SKILL.md'), 'utf8')).toContain('Review the requested change.')
    expect(fs.lstatSync(canonicalSkill, { throwIfNoEntry: false })).toBeUndefined()
    expect(f.verify).not.toThrow()
  })

  it('preserves a user-owned dangling skill link while repairing only internal links', () => {
    const f = fixture()
    f.command()
    const target = path.join(f.hostHome, 'skills', 'review')
    const external = path.join(f.root, 'personal-skills', 'review')
    fs.mkdirSync(path.dirname(target), { recursive: true })
    fs.symlinkSync(external, target, process.platform === 'win32' ? 'junction' : 'dir')
    const originalLink = fs.readlinkSync(target)

    expect(f.project).toThrow(/symlink/u)
    expect(fs.lstatSync(target).isSymbolicLink()).toBe(true)
    expect(fs.readlinkSync(target)).toBe(originalLink)
  })

  it.each(['vendor', 'canonical'] as const)('preserves user additions before a fallback command is replaced by an ordinary %s skill', (source) => {
    const f = fixture('claude')
    delete f.config.commands
    const command = f.command()
    fs.mkdirSync(path.join(f.moluoHome, 'vendor', 'skills'), { recursive: true })
    projectHostById('claude', f.userHome, f.moluoHome)
    const privateSkill = path.join(f.hostHome, 'skills', 'review')
    const entry = path.join(privateSkill, 'SKILL.md')
    const before = fs.readFileSync(entry, 'utf8')
    const personal = write(path.join(privateSkill, 'personal.txt'), 'Keep my personal notes.\n')
    fs.rmSync(command)
    const ordinaryRoot = source === 'vendor'
      ? path.join(f.moluoHome, 'vendor', 'skills')
      : path.join(f.userHome, '.agents', 'skills')
    write(path.join(ordinaryRoot, 'review', 'SKILL.md'), 'New ordinary skill.\n')

    expect(() => projectHostById('claude', f.userHome, f.moluoHome)).toThrow()
    expect(fs.lstatSync(privateSkill).isSymbolicLink()).toBe(false)
    expect(fs.readFileSync(personal, 'utf8')).toBe('Keep my personal notes.\n')
    expect(fs.readFileSync(entry, 'utf8')).toBe(before)
    expect(fs.existsSync(path.join(privateSkill, 'agents', 'openai.yaml'))).toBe(true)
  })

  it('allows an ordinary skill to replace a fully owned fallback command', () => {
    const f = fixture('claude')
    delete f.config.commands
    const command = f.command()
    fs.mkdirSync(path.join(f.moluoHome, 'vendor', 'skills'), { recursive: true })
    projectHostById('claude', f.userHome, f.moluoHome)
    fs.rmSync(command)
    const skill = write(path.join(f.moluoHome, 'vendor', 'skills', 'review', 'SKILL.md'), 'New ordinary skill.\n')

    expect(projectHostById('claude', f.userHome, f.moluoHome)).toEqual({ success: true })
    const privateSkill = path.join(f.hostHome, 'skills', 'review')
    expect(fs.lstatSync(privateSkill).isSymbolicLink()).toBe(true)
    expect(fs.realpathSync(path.join(privateSkill, 'SKILL.md'))).toBe(fs.realpathSync(skill))
    expect(fs.readFileSync(path.join(privateSkill, 'SKILL.md'), 'utf8')).toBe('New ordinary skill.\n')
    expect(fs.existsSync(path.join(privateSkill, 'agents', 'openai.yaml'))).toBe(false)
    expect(f.verify).not.toThrow()
  })

  it('can sync native commands again after a fallback conversion preserves user notes', () => {
    const f = fixture('claude')
    f.command()
    const fallback: HostConfig = {
      ...f.config,
      commands: { format: 'skill', relDir: 'skills', invocationPolicy: 'frontmatter' },
    }
    projectCommandsToHost(fallback, f.moluoHome, f.userHome)
    const privateSkill = path.join(f.hostHome, 'skills', 'review')
    const note = write(path.join(privateSkill, 'notes.txt'), 'Keep my notes.\n')

    expect(f.project).not.toThrow()
    expect(fs.existsSync(path.join(privateSkill, 'SKILL.md'))).toBe(false)
    expect(fs.readFileSync(note, 'utf8')).toBe('Keep my notes.\n')
    expect(f.project).not.toThrow()
    expect(f.verify).not.toThrow()
    expect(fs.readFileSync(note, 'utf8')).toBe('Keep my notes.\n')
  })

  it.each(['file-to-directory', 'directory-to-file'] as const)('updates fully owned package resources from %s', (direction) => {
    const f = fixture()
    const bundle = f.bundle()
    const source = path.join(bundle, 'payload')
    if (direction === 'file-to-directory')
      write(source, 'Old file.\n')
    else
      write(path.join(source, 'old.txt'), 'Old directory contents.\n')
    f.project()
    const personal = write(path.join(f.hostHome, 'skills', 'review', 'personal.txt'), 'Keep this user file.\n')

    fs.rmSync(source, { recursive: true })
    if (direction === 'file-to-directory')
      write(path.join(source, 'new.txt'), 'New directory contents.\n')
    else
      write(source, 'New file.\n')

    expect(f.project).not.toThrow()
    const output = path.join(f.hostHome, 'skills', 'review', 'payload')
    if (direction === 'file-to-directory') {
      expect(fs.statSync(output).isDirectory()).toBe(true)
      expect(fs.readFileSync(path.join(output, 'new.txt'), 'utf8')).toBe('New directory contents.\n')
    }
    else {
      expect(fs.statSync(output).isFile()).toBe(true)
      expect(fs.readFileSync(output, 'utf8')).toBe('New file.\n')
    }
    expect(fs.readFileSync(personal, 'utf8')).toBe('Keep this user file.\n')
    expect(f.verify).not.toThrow()
  })

  it('refuses a resource directory-to-file replacement that would erase user additions', () => {
    const f = fixture()
    const bundle = f.bundle()
    const source = path.join(bundle, 'payload')
    write(path.join(source, 'owned.txt'), 'Owned contents.\n')
    f.project()
    const output = path.join(f.hostHome, 'skills', 'review', 'payload')
    const personal = write(path.join(output, 'personal.txt'), 'User contents.\n')
    fs.rmSync(source, { recursive: true })
    write(source, 'Replacement file.\n')

    expect(f.project).toThrow()
    expect(fs.readFileSync(personal, 'utf8')).toBe('User contents.\n')
    expect(fs.readFileSync(path.join(output, 'owned.txt'), 'utf8')).toBe('Owned contents.\n')
  })

  it('can retry an initial fallback projection after a partial write failure', () => {
    const f = fixture()
    f.command()
    const personal = write(path.join(f.hostHome, 'skills', 'personal', 'SKILL.md'), 'User skill.\n')
    const policy = path.join(f.hostHome, 'skills', 'review', 'agents', 'openai.yaml')
    const rename = fs.renameSync.bind(fs)
    let failed = false
    const spy = vi.spyOn(fs, 'renameSync').mockImplementation((source, target) => {
      if (!failed && String(target) === policy) {
        failed = true
        throw new Error('Simulated initial policy write failure')
      }
      rename(source, target)
    })

    expect(f.project).toThrow(/Simulated initial policy write failure/u)
    spy.mockRestore()
    expect(fs.readFileSync(personal, 'utf8')).toBe('User skill.\n')
    expect(f.project).not.toThrow()
    expect(f.verify).not.toThrow()
    expect(fs.readFileSync(personal, 'utf8')).toBe('User skill.\n')
  })

  it('does not adopt or remove a pre-existing empty user package directory', () => {
    const f = fixture()
    f.command()
    const personal = path.join(f.hostHome, 'skills', 'review')
    fs.mkdirSync(personal, { recursive: true })

    expect(f.project).toThrow(/unmanaged directory/u)
    expect(fs.statSync(personal).isDirectory()).toBe(true)
    expect(fs.readdirSync(personal)).toEqual([])
  })
})
