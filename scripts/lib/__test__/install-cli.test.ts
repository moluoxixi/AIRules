import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, it } from 'vitest'

const currentDir = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(currentDir, '../../..')
const airulesCli = path.join(repoRoot, 'scripts', 'cli.ts')
const airulesWrapper = path.join(repoRoot, 'bin', 'airules.js')
const builtCli = path.join(repoRoot, 'dist', 'scripts', 'cli.js')

function runCli(args: string[]) {
  return spawnSync(process.execPath, ['--import', 'tsx', airulesCli, ...args], {
    cwd: repoRoot,
    encoding: 'utf8',
  })
}

function timed<T>(stage: string, action: () => T): T {
  const started = performance.now()
  try {
    return action()
  }
  finally {
    console.info(`[install-cli timing] ${stage}: ${(performance.now() - started).toFixed(1)}ms`)
  }
}

function runGit(cwd: string, args: string[]): string {
  const result = timed(`git ${args[0] === '-c' ? 'commit' : args[0]}`, () => spawnSync('git', args, { cwd, encoding: 'utf8' }))
  if (result.status !== 0)
    throw new Error(`git ${args.join(' ')} failed: ${result.stderr}`)
  return result.stdout.trim()
}

function writeFile(filePath: string, content: string): void {
  fs.mkdirSync(path.dirname(filePath), { recursive: true })
  fs.writeFileSync(filePath, content)
}

it('documents role-first install and verify commands', () => {
  const result = runCli(['--help'])

  expect(result.status).toBe(0)
  expect(result.stdout).toContain('airules install <role>')
  expect(result.stdout).toContain('airules verify <role>')
})

it('documents package installation without a source-link workflow', () => {
  for (const readmeName of ['README.md', 'README-en.md']) {
    const readme = fs.readFileSync(path.join(repoRoot, readmeName), 'utf8')
    expect(readme).toContain('pnpm pack:project')
    expect(readme).toContain('npm install --global moluoxixi-ai-rules')
    for (const action of ['install', 'verify', 'uninstall'])
      expect(readme).toMatch(new RegExp(`airules ${action} [a-z-]+ --project`, 'u'))
    expect(readme).not.toMatch(/npm install --global (?!moluoxixi-ai-rules\b)/u)
    expect(readme).toContain('`.airules/moluoxixi.packages/`')
    expect(readme).toContain('`.airules/moluoxixi/runtime/`')
    expect(readme).toContain('`.codex/config.toml`')
    expect(readme).toContain('`.mcp.json`')
    expect(readme).not.toMatch(/npm link|git clone/u)
  }

  const defaultReadme = fs.readFileSync(path.join(repoRoot, 'README.md'), 'utf8')
  const englishReadme = fs.readFileSync(path.join(repoRoot, 'README-en.md'), 'utf8')
  expect(defaultReadme).toContain('[English](README-en.md)')
  expect(englishReadme).toContain('[简体中文](README.md)')
  const roles = fs.readdirSync(path.join(repoRoot, 'bundles'))
    .filter(role => fs.existsSync(path.join(repoRoot, 'bundles', role, 'role.yaml')))
  for (const role of roles) {
    expect(defaultReadme).toContain(`## \`${role}\``)
    expect(englishReadme).toContain(`## \`${role}\``)

    const defaultRoleSection = defaultReadme.slice(
      defaultReadme.indexOf(`## \`${role}\``),
      defaultReadme.indexOf('\n## ', defaultReadme.indexOf(`## \`${role}\``) + 1),
    )
    expect(defaultRoleSection.indexOf('### 安装')).toBeLessThan(defaultRoleSection.indexOf('### 功能'))
    expect(defaultRoleSection.indexOf('### 功能')).toBeLessThan(defaultRoleSection.indexOf('### 用法'))

    const englishRoleSection = englishReadme.slice(
      englishReadme.indexOf(`## \`${role}\``),
      englishReadme.indexOf('\n## ', englishReadme.indexOf(`## \`${role}\``) + 1),
    )
    for (const section of [defaultRoleSection, englishRoleSection]) {
      expect(section).toContain(`cp -R /path/to/dist/${role} .agents/`)
      const installer = role === 'lite-workflow' ? 'install.mjs' : 'airules-install.mjs'
      expect(section.split(/\r?\n/u)).toContain(`node .agents/${role}/${installer}`)
      expect(section).toContain(`node .agents/${role}/${installer} verify`)
      expect(section).not.toContain('npm install --global')
    }
    expect(englishRoleSection.indexOf('### Install')).toBeLessThan(englishRoleSection.indexOf('### Features'))
    expect(englishRoleSection.indexOf('### Features')).toBeLessThan(englishRoleSection.indexOf('### Usage'))
  }
  expect(defaultReadme.match(/^### 功能$/gmu)).toHaveLength(roles.length)
  expect(defaultReadme.match(/^### 安装$/gmu)).toHaveLength(roles.length)
  expect(defaultReadme.match(/^### 用法$/gmu)).toHaveLength(roles.length)
  expect(englishReadme.match(/^### Features$/gmu)).toHaveLength(roles.length)
  expect(englishReadme.match(/^### Install$/gmu)).toHaveLength(roles.length)
  expect(englishReadme.match(/^### Usage$/gmu)).toHaveLength(roles.length)
  expect(defaultReadme).toContain('请使用 init-project 初始化当前项目的 Moluoxixi 工作流')
  expect(defaultReadme).toContain('无需运行 `init-project`')
  expect(defaultReadme).toContain('请使用 init-project 初始化当前项目的 Trellis 工作流')
  expect(defaultReadme).toContain('规划（Plan）→ 执行（Execute）→ 完成（Finish）')
  expect(defaultReadme).not.toContain('是否必须使用 init-project')
  expect(defaultReadme).toContain('项目只需 Node.js')
  expect(defaultReadme).toContain('`moluoxixi-research`')
  expect(defaultReadme).toContain('`moluoxixi-implement`')
  expect(defaultReadme).toContain('`moluoxixi-check`')
  expect(defaultReadme).toContain('`matt` 没有项目级 agent scheduler')
  expect(defaultReadme).toContain('`trellis-implement -> trellis-check`')
  expect(defaultReadme).toContain('CodeGraph、Context7、Sequential Thinking 和 Playwright MCP')
  expect(defaultReadme).toContain('`relations.json` 是机器关系的唯一事实源')
  expect(englishReadme).toContain('Plan → Execute → Finish')
  expect(englishReadme).toContain('needs only Node.js')
  expect(englishReadme).toContain('`matt` has no project agent scheduler')
  expect(englishReadme).toContain('`trellis-implement -> trellis-check`')
  expect(fs.existsSync(path.join(repoRoot, 'README-zh.md'))).toBe(false)

  const manifest = JSON.parse(fs.readFileSync(path.join(repoRoot, 'package.json'), 'utf8')) as {
    scripts?: Record<string, string>
  }
  expect(manifest.scripts).not.toHaveProperty('verify:moluoxixi-identity')
})

it.each(['install', 'sync', 'verify'])('%s rejects a missing role', (command) => {
  const result = runCli([command])

  expect(result.status).toBe(1)
  expect(result.stderr).toContain(`${command} requires a role`)
})

it('rejects duplicate and extra role arguments', () => {
  const duplicate = runCli(['install', 'moluoxixi', '--role', 'moluoxixi'])
  const extra = runCli(['install', 'moluoxixi', 'matt'])

  expect(duplicate.status).toBe(1)
  expect(duplicate.stderr).toContain('received the role twice')
  expect(extra.status).toBe(1)
  expect(extra.stderr).toContain('accepts exactly one role')
})

it('accepts help without a role', () => {
  const result = runCli(['install', '--help'])

  expect(result.status).toBe(0)
  expect(result.stdout).toContain('airules install <role>')
})

it('installs and verifies a pinned local role, using the built CLI wrapper when present', () => {
  const started = performance.now()
  const root = timed('fixture:temp-directory', () => fs.mkdtempSync(path.join(os.tmpdir(), 'airules-cli-install-')))
  try {
    const fixtureRoot = path.join(root, 'fixture')
    const homeDir = path.join(root, 'airules-home')
    const userHome = path.join(root, 'user')
    const vendorRoot = path.join(homeDir, 'vendor', 'repos', 'fixture')
    const vendorSource = 'https://fixture.invalid/vendor.git'

    timed('fixture:files', () => {
      writeFile(path.join(fixtureRoot, 'package.json'), '{"type":"module"}\n')
      writeFile(path.join(userHome, '.codex', '.keep'), '')
      writeFile(path.join(vendorRoot, 'roles', 'smoke', 'role.yaml'), 'role_id: smoke\ncanonical_root: roles/smoke\n')
      writeFile(path.join(vendorRoot, 'roles', 'smoke', 'constants', 'skills.ts'), 'export const vendors = []\n')
      writeFile(path.join(vendorRoot, 'roles', 'smoke', 'skills', 'smoke-skill', 'SKILL.md'), '---\nname: smoke-skill\ndescription: smoke\n---\n')
      writeFile(path.join(vendorRoot, 'roles', 'smoke', 'skills', 'smoke-skill', 'scripts', 'check.py'), 'print("ok")\n')
    })
    runGit(vendorRoot, ['init'])
    runGit(vendorRoot, ['remote', 'add', 'origin', vendorSource])
    runGit(vendorRoot, ['add', '.'])
    runGit(vendorRoot, ['-c', 'user.email=ci@example.test', '-c', 'user.name=AIRules CI', 'commit', '-m', 'fixture'])
    const revision = runGit(vendorRoot, ['rev-parse', 'HEAD'])

    timed('fixture:manifest', () => writeFile(path.join(fixtureRoot, 'roles', 'smoke', 'constants', 'skills.js'), `
export const hosts = ['codex']
export const vendors = [{
  name: 'fixture',
  source: '${vendorSource}',
  revision: '${revision}',
  projections: [{ kind: 'role-assets', sourceDir: 'roles/smoke' }],
}]
`))

    const verifyArgs = ['verify', 'smoke', '--repo-root', fixtureRoot, '--home', homeDir, '--user-home', userHome, '--host', 'codex']
    const built = fs.existsSync(builtCli)
    // Use the same compiled CLI as the wrapper, without another wrapper or tsx startup.
    const verifyCli = (stage: string) => timed(`verify:${stage}:${built ? 'built' : 'source'}`, () => built
      ? spawnSync(process.execPath, [builtCli, ...verifyArgs], { cwd: repoRoot, encoding: 'utf8' })
      : runCli(verifyArgs))
    timed('fixture:other-role', () => {
      for (const skillsRoot of [path.join(homeDir, 'vendor', 'skills'), path.join(userHome, '.agents', 'skills')])
        writeFile(path.join(skillsRoot, 'other-skill', 'SKILL.md'), 'Other role\n')
    })
    const missing = verifyCli('missing-install')
    expect(missing.status).toBe(1)
    expect(missing.stderr).toContain('Missing installed asset for AIRules role "smoke"')

    const installArgs = [
      'install',
      'smoke',
      '--repo-root',
      fixtureRoot,
      '--home',
      homeDir,
      '--user-home',
      userHome,
      '--host',
      'codex',
      '--skip-vendors',
    ]
    const result = timed(`install:${built ? 'wrapper' : 'source'}`, () => built
      ? spawnSync(process.execPath, [airulesWrapper, ...installArgs], { cwd: repoRoot, encoding: 'utf8' })
      : runCli(installArgs))

    expect(result.status, result.stderr).toBe(0)
    if (built)
      expect(result.stdout).toContain('[update] Git checkout unavailable; using packaged AIRules')
    expect(result.stdout).toContain('[install] smoke 完成: codex')
    expect(fs.existsSync(path.join(homeDir, 'roles', 'smoke', 'skills', 'smoke-skill', 'SKILL.md'))).toBe(true)
    expect(fs.existsSync(path.join(userHome, '.agents', 'skills', 'smoke-skill', 'SKILL.md'))).toBe(true)
    expect(fs.existsSync(path.join(userHome, '.codex', 'skills', 'smoke-skill', 'SKILL.md'))).toBe(false)
    expect(verifyCli('intact').status).toBe(0)

    const stagedSkill = path.join(homeDir, 'vendor', 'skills', 'smoke-skill')
    const installedScript = path.join(stagedSkill, 'scripts', 'check.py')
    timed('fixture:modify-file', () => fs.writeFileSync(installedScript, 'print("no")\n'))
    const modified = verifyCli('modified-file')
    expect(modified.status).toBe(1)
    expect(modified.stderr).toContain('Installed asset differs from AIRules role "smoke"')
    timed('fixture:delete-file', () => fs.unlinkSync(installedScript))
    const deleted = verifyCli('deleted-file')
    expect(deleted.status).toBe(1)
    expect(deleted.stderr).toContain(installedScript)
    timed('fixture:delete-projection', () => fs.rmSync(stagedSkill, { recursive: true }))
    const lostProjection = verifyCli('deleted-projection')
    expect(lostProjection.status).toBe(1)
    expect(lostProjection.stderr).toContain(stagedSkill)
  }
  finally {
    try {
      timed('fixture:cleanup', () => fs.rmSync(root, { recursive: true, force: true }))
    }
    finally {
      console.info(`[install-cli timing] total: ${(performance.now() - started).toFixed(1)}ms`)
    }
  }
})
