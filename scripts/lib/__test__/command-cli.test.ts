import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, it } from 'vitest'
import { parse, stringify } from 'yaml'

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..')
const airulesCli = path.join(repoRoot, 'scripts', 'cli.ts')
const cliModes = [
  { name: 'source', nodeArgs: ['--import', 'tsx', airulesCli], skip: false },
  {
    name: 'built',
    nodeArgs: [path.join(repoRoot, 'bin', 'airules.js')],
    skip: !fs.existsSync(path.join(repoRoot, 'dist', 'scripts', 'cli.js')),
  },
]

function runGit(cwd: string, args: string[]): string {
  const result = spawnSync('git', args, { cwd, encoding: 'utf8' })
  if (result.status !== 0)
    throw new Error(`git ${args.join(' ')} failed: ${result.stderr}`)
  return result.stdout.trim()
}

function writeFile(filename: string, contents: string): void {
  fs.mkdirSync(path.dirname(filename), { recursive: true })
  fs.writeFileSync(filename, contents, 'utf8')
}

function readMarkdown(filename: string): { metadata: Record<string, unknown>, body: string } {
  const contents = fs.readFileSync(filename, 'utf8')
  const frontmatter = /^---\n([\s\S]*?)\n---\n/u.exec(contents)
  if (!frontmatter)
    throw new Error(`Generated command has no YAML frontmatter: ${filename}`)
  return {
    metadata: parse(frontmatter[1]!) as Record<string, unknown>,
    body: contents.slice(frontmatter[0].length),
  }
}

function portable(filename: string): string {
  return filename.split(path.sep).join('/')
}

function runCommandCliScenario(nodeArgs: string[]): void {
  function runCli(args: string[]) {
    return spawnSync(process.execPath, [...nodeArgs, ...args], {
      cwd: repoRoot,
      encoding: 'utf8',
    })
  }

  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'airules-command-cli-')))
  try {
    const fixtureRoot = path.join(root, 'fixture')
    const homeDir = path.join(root, 'airules-home')
    const userHome = path.join(root, 'user')
    const role = 'command-smoke'
    const vendorRoot = path.join(homeDir, 'vendor', 'repos', 'fixture')
    const vendorSource = 'https://fixture.invalid/commands.git'
    const roleRoot = path.join(vendorRoot, 'bundles', role)
    const commandRoot = path.join(roleRoot, 'commands')
    const ordinarySkill = '---\nname: ordinary-skill\ndescription: Regular skill\ndisable-model-invocation: false\nuser-invocable: false\n---\n# Ordinary skill\n'
    const ordinaryPolicy = 'policy:\n  allow_implicit_invocation: true\n'
    const reference = '# Release checklist\n\nReview the version and changelog.\n'

    writeFile(path.join(fixtureRoot, 'package.json'), '{"type":"module"}\n')
    for (const host of ['.claude', '.codex'])
      writeFile(path.join(userHome, host, '.keep'), '')
    writeFile(path.join(roleRoot, 'role.yaml'), stringify({
      schema_version: 2,
      role_id: role,
      canonical_root: `bundles/${role}`,
      provides: { capabilities: [] },
    }))
    writeFile(path.join(roleRoot, 'skills', 'ordinary-skill', 'SKILL.md'), ordinarySkill)
    writeFile(path.join(roleRoot, 'skills', 'ordinary-skill', 'agents', 'openai.yaml'), ordinaryPolicy)
    writeFile(path.join(commandRoot, 'review.md'), '# Review\n\nReview $ARGUMENTS.\n')
    writeFile(path.join(commandRoot, 'release', 'COMMAND.md'), '---\nname: release\ndescription: "   "\ndisable-model-invocation: false\nuser-invocable: false\n---\n# Release\n\nRead "{{COMMAND_DIR}}/references/checklist.md" before releasing $ARGUMENTS.\n')
    writeFile(path.join(commandRoot, 'release', 'references', 'checklist.md'), reference)
    writeFile(path.join(commandRoot, 'release', 'agents', 'openai.yaml'), 'interface:\n  display_name: Release command\npolicy:\n  allow_implicit_invocation: true\n')

    runGit(vendorRoot, ['init'])
    runGit(vendorRoot, ['config', 'user.email', 'ci@example.test'])
    runGit(vendorRoot, ['config', 'user.name', 'AIRules CI'])
    runGit(vendorRoot, ['config', 'commit.gpgsign', 'false'])
    runGit(vendorRoot, ['config', 'core.autocrlf', 'false'])
    runGit(vendorRoot, ['remote', 'add', 'origin', vendorSource])
    runGit(vendorRoot, ['add', '.'])
    runGit(vendorRoot, ['commit', '-m', 'command fixture'])

    function pinRole(revision: string): void {
      writeFile(path.join(fixtureRoot, 'bundles', role, 'role.yaml'), stringify({
        schema_version: 2,
        role_id: role,
        canonical_root: `bundles/${role}`,
        provides: { capabilities: [] },
        installation: {
          hosts: ['claude', 'codex'],
          role_vendor: {
            name: 'fixture',
            source: vendorSource,
            revision,
            projections: [{ kind: 'role-assets', source_dir: `bundles/${role}` }],
          },
        },
      }))
    }

    const firstRevision = runGit(vendorRoot, ['rev-parse', 'HEAD'])
    pinRole(firstRevision)
    const commonArgs = [role, '--repo-root', fixtureRoot, '--home', homeDir, '--user-home', userHome, '--host', 'all']
    const installArgs = ['install', ...commonArgs, '--skip-vendors']
    const verifyArgs = ['verify', ...commonArgs]
    const installed = runCli(installArgs)
    expect(installed.status, `${installed.stdout}\n${installed.stderr}`).toBe(0)
    expect(installed.stdout).toContain(`[install] ${role} 完成: claude, codex`)
    expect(runGit(vendorRoot, ['rev-parse', 'HEAD'])).toBe(firstRevision)
    expect(runGit(vendorRoot, ['status', '--porcelain'])).toBe('')

    const claudeCommands = path.join(userHome, '.claude', 'commands')
    const nativeResources = path.join(userHome, '.claude', '.airules-command-assets', 'release')
    const codexSkills = path.join(userHome, '.codex', 'skills')
    const canonicalSkills = path.join(userHome, '.agents', 'skills')
    for (const name of ['review', 'release']) {
      const native = readMarkdown(path.join(claudeCommands, `${name}.md`))
      const fallback = readMarkdown(path.join(codexSkills, name, 'SKILL.md'))
      for (const command of [native, fallback]) {
        expect(command.metadata.description).toEqual(expect.any(String))
        expect((command.metadata.description as string).trim()).not.toBe('')
        expect(command.metadata.description).toContain(name)
        expect(command.metadata['disable-model-invocation']).toBe(true)
        expect(command.metadata['user-invocable']).toBe(true)
        expect(command.body).toContain('$ARGUMENTS')
        expect(command.body).not.toContain('{{COMMAND_DIR}}')
      }
      expect(native.metadata.name).toBeUndefined()
      expect(fallback.metadata.name).toBe(name)
      const policy = parse(fs.readFileSync(path.join(codexSkills, name, 'agents', 'openai.yaml'), 'utf8')) as {
        policy: { allow_implicit_invocation: boolean }
        interface?: { display_name?: string }
      }
      expect(policy.policy.allow_implicit_invocation).toBe(false)
      if (name === 'release')
        expect(policy.interface?.display_name).toBe('Release command')
      expect(fs.existsSync(path.join(canonicalSkills, name))).toBe(false)
      expect(fs.existsSync(path.join(homeDir, 'vendor', 'skills', name))).toBe(false)
    }
    expect(readMarkdown(path.join(claudeCommands, 'release.md')).body)
      .toContain(`${portable(nativeResources)}/references/checklist.md`)
    expect(readMarkdown(path.join(codexSkills, 'release', 'SKILL.md')).body)
      .toContain(`${portable(path.join(codexSkills, 'release'))}/references/checklist.md`)
    for (const directory of [nativeResources, path.join(codexSkills, 'release')])
      expect(fs.readFileSync(path.join(directory, 'references', 'checklist.md'), 'utf8')).toBe(reference)
    expect(fs.readdirSync(claudeCommands).sort()).toEqual(['release.md', 'review.md'])
    expect(fs.readFileSync(path.join(homeDir, 'vendor', 'commands', 'release', 'COMMAND.md'), 'utf8'))
      .toBe(fs.readFileSync(path.join(commandRoot, 'release', 'COMMAND.md'), 'utf8'))

    function expectOrdinarySkillUnchanged(): void {
      for (const skillsRoot of [canonicalSkills, path.join(userHome, '.claude', 'skills')]) {
        expect(fs.readFileSync(path.join(skillsRoot, 'ordinary-skill', 'SKILL.md'), 'utf8')).toBe(ordinarySkill)
        expect(fs.readFileSync(path.join(skillsRoot, 'ordinary-skill', 'agents', 'openai.yaml'), 'utf8')).toBe(ordinaryPolicy)
      }
      expect(fs.existsSync(path.join(codexSkills, 'ordinary-skill'))).toBe(false)
    }

    expectOrdinarySkillUnchanged()
    const verified = runCli(verifyArgs)
    expect(verified.status, `${verified.stdout}\n${verified.stderr}`).toBe(0)
    expect(verified.stdout).toContain(`[verify] ${role} 通过: claude, codex`)

    fs.rmSync(path.join(commandRoot, 'release'), { recursive: true })
    runGit(vendorRoot, ['add', '-A'])
    runGit(vendorRoot, ['commit', '-m', 'remove release command'])
    const nextRevision = runGit(vendorRoot, ['rev-parse', 'HEAD'])
    expect(nextRevision).not.toBe(firstRevision)
    pinRole(nextRevision)
    const synced = runCli(['sync', ...commonArgs, '--skip-vendors'])
    expect(synced.status, `${synced.stdout}\n${synced.stderr}`).toBe(0)
    expect(synced.stderr).toContain('[deprecated]')
    for (const removed of [
      path.join(homeDir, 'vendor', 'commands', 'release'),
      path.join(claudeCommands, 'release.md'),
      nativeResources,
      path.join(codexSkills, 'release'),
    ]) {
      expect(fs.existsSync(removed), removed).toBe(false)
    }
    expect(fs.existsSync(path.join(claudeCommands, 'review.md'))).toBe(true)
    expect(fs.existsSync(path.join(codexSkills, 'review', 'SKILL.md'))).toBe(true)
    expectOrdinarySkillUnchanged()
    const verifiedAfterSync = runCli(verifyArgs)
    expect(verifiedAfterSync.status, `${verifiedAfterSync.stdout}\n${verifiedAfterSync.stderr}`).toBe(0)

    fs.rmSync(path.join(codexSkills, 'review'), { recursive: true })
    const missingFallback = runCli(verifyArgs)
    expect(missingFallback.status).toBe(1)
    expect(missingFallback.stderr).toContain('Missing or changed command output:')
    expect(missingFallback.stderr).toContain(path.join(codexSkills, 'review', 'SKILL.md'))

    const repaired = runCli(installArgs)
    expect(repaired.status, `${repaired.stdout}\n${repaired.stderr}`).toBe(0)
    fs.rmSync(claudeCommands, { recursive: true })
    const missingNative = runCli(verifyArgs)
    expect(missingNative.status).toBe(1)
    expect(missingNative.stderr).toContain('Missing or changed command output:')
    expect(missingNative.stderr).toContain(path.join(claudeCommands, 'review.md'))
    expectOrdinarySkillUnchanged()
  }
  finally {
    fs.rmSync(root, { recursive: true, force: true })
  }
}

for (const mode of cliModes) {
  it.skipIf(mode.skip)(`${mode.name} entry installs, synchronizes, and verifies commands from a pinned local checkout for Claude and Codex`, () => {
    runCommandCliScenario(mode.nodeArgs)
  }, 30_000)
}
