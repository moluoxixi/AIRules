#!/usr/bin/env node
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { parse } from 'yaml'
import { roleInstallScenarios, runRoleInstallScenario } from './lib/__test__/fixtures/role-install.mjs'

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const packageJson = JSON.parse(fs.readFileSync(path.join(repoRoot, 'package.json'), 'utf8'))
const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'airules-packed-'))
const npmExecutable = process.platform === 'win32' ? 'npm.cmd' : 'npm'

function run(command, args, options = {}) {
  const result = spawnSync(command, args, {
    cwd: options.cwd ?? repoRoot,
    encoding: 'utf8',
    env: process.env,
    shell: process.platform === 'win32' && command.endsWith('.cmd'),
    stdio: options.capture ? ['ignore', 'pipe', 'pipe'] : 'inherit',
  })
  if (result.error)
    throw result.error
  if (result.status !== 0) {
    throw new Error(
      `${command} ${args.join(' ')} failed (${result.status ?? 'unknown'}):\n${result.stderr || result.stdout || ''}`,
    )
  }
  return result.stdout?.trim() ?? ''
}

try {
  const packOutput = run(npmExecutable, [
    'pack',
    '--json',
    '--pack-destination',
    temporaryRoot,
  ], { capture: true })
  const packed = JSON.parse(packOutput)
  if (packed[0]?.files?.some(({ path }) => path.startsWith('artifacts/') || /^bundles\/[^/]+\/(?:install|airules-install)\.mjs$/u.test(path)))
    throw new Error('Standalone project distributions must not enter the npm package')
  const filename = packed[0]?.filename
  if (typeof filename !== 'string')
    throw new Error(`npm pack did not return a tarball filename: ${packOutput}`)

  const consumerRoot = path.join(temporaryRoot, 'consumer')
  fs.mkdirSync(consumerRoot)
  fs.writeFileSync(path.join(consumerRoot, 'package.json'), '{"name":"airules-packed-consumer","private":true}\n')
  run(npmExecutable, [
    'install',
    '--ignore-scripts',
    '--no-audit',
    '--no-fund',
    path.join(temporaryRoot, filename),
  ], { cwd: consumerRoot })

  const airulesExecutable = path.join(
    consumerRoot,
    'node_modules',
    '.bin',
    process.platform === 'win32' ? 'airules.cmd' : 'airules',
  )
  const version = run(airulesExecutable, ['--version'], { cwd: consumerRoot, capture: true })
  if (version !== packageJson.version)
    throw new Error(`Packed airules --version returned ${JSON.stringify(version)}, expected ${packageJson.version}`)
  const help = run(airulesExecutable, ['--help'], { cwd: consumerRoot, capture: true })
  if (!help.includes('airules install <role>'))
    throw new Error('Packed airules --help does not expose the role install command')

  const installedPackageRoot = path.join(consumerRoot, 'node_modules', packageJson.name)
  const hostDeclaration = path.join(installedPackageRoot, 'hosts', 'hosts.yaml')
  if (!fs.existsSync(hostDeclaration))
    throw new Error('Packed AIRules is missing the host YAML declaration')
  const { HOST_IDS, findHostConfig, resolveHostPaths } = await import(
    pathToFileURL(path.join(installedPackageRoot, 'dist', 'scripts', 'lib', 'hosts.js')).href,
  )
  const declaredHosts = parse(fs.readFileSync(hostDeclaration, 'utf8'))
  if (JSON.stringify(HOST_IDS) !== JSON.stringify(declaredHosts.hosts.map(host => host.id)))
    throw new Error('Packed AIRules host registry does not match its YAML declaration')
  if (!help.includes(HOST_IDS.join(', ')))
    throw new Error('Packed CLI help does not expose the declared host order')
  const claude = findHostConfig('claude-code')
  if (!claude || resolveHostPaths(claude, consumerRoot).hostHome !== path.join(consumerRoot, '.claude'))
    throw new Error('Packed AIRules does not resolve declared host aliases and portable paths')
  if (fs.existsSync(path.join(installedPackageRoot, 'dist', 'constants', 'hosts.js')))
    throw new Error('Packed AIRules still contains the retired host constants module')
  for (const relativePath of [
    ...['manifest', 'tools', 'memory', 'skills', 'development'].map(name => `common/${name}.yaml`),
    'capabilities/basic-memory/skills/basic-memory/scripts/project.py',
    'capabilities/ego-browser/skills/ego-browser/SKILL.md',
    'capabilities/common/capability.yaml',
    'capabilities/productivity/capability.yaml',
    'capabilities/agent-orchestration/skills/compose-agents/SKILL.md',
    'dist/scripts/project-runtime.mjs',
    'dist/scripts/lib/agent-rules.mjs',
    'capabilities/hindsight/skills/hindsight-deployment/SKILL.md',
    'capabilities/hindsight/skills/hindsight-deployment/scripts/link-codex-hooks.mjs',
    'capabilities/hindsight/skills/hindsight-deployment/references/visualization.md',
    'capabilities/hindsight/skills/hindsight-deployment/assets/compose.yaml',
    'capabilities/hindsight/skills/hindsight-deployment/assets/hindsight.env.example',
  ]) {
    if (!fs.existsSync(path.join(installedPackageRoot, relativePath)))
      throw new Error(`Packed AIRules is missing a capability asset: ${relativePath}`)
  }

  const roles = fs.readdirSync(path.join(repoRoot, 'bundles'))
    .filter(role => fs.existsSync(path.join(repoRoot, 'bundles', role, 'role.yaml')))
  if (!roles.length || roles.some(role => ['general', 'development', 'memory-superpowers'].includes(role)))
    throw new Error('Unexpected built-in workflow list')
  for (const readme of ['README.md', 'README-en.md']) {
    const sections = new Set(Array.from(fs.readFileSync(path.join(repoRoot, readme), 'utf8').matchAll(/^## `([a-z0-9-]+)`$/gmu), match => match[1]))
    for (const role of roles) {
      if (!sections.has(role))
        throw new Error(`Missing bundle instructions in ${readme}: ${role}`)
    }
  }
  const { loadVendorManifest } = await import(pathToFileURL(path.join(installedPackageRoot, 'dist', 'scripts', 'lib', 'vendors.js')).href)
  const { roleOverlayOrder } = await import(pathToFileURL(path.join(installedPackageRoot, 'dist', 'scripts', 'lib', 'roles.js')).href)
  const { readRoleContract } = await import(pathToFileURL(path.join(installedPackageRoot, 'dist', 'scripts', 'lib', 'role-contract.js')).href)
  for (const role of roles) {
    const manifestPath = path.join(installedPackageRoot, 'bundles', role, 'role.yaml')
    if (!fs.existsSync(manifestPath))
      throw new Error(`Packed AIRules is missing a role declaration: ${role}`)
    const lineage = await roleOverlayOrder(installedPackageRoot, role)
    if (lineage.length !== 1 || lineage[0] !== role)
      throw new Error(`Built-in bundles must declare capabilities directly: ${role} requires ${lineage.join(' → ')}`)
    const roleContract = readRoleContract(manifestPath)
    const loaded = await loadVendorManifest(manifestPath)
    if (!loaded.project?.common || !loaded.vendors[roleContract.roleVendor?.name])
      throw new Error(`Missing Common range or workflow source: ${role}`)
    const { hindsight, 'basic-memory': personal } = loaded.common
    if (hindsight.spec.tools.hindsight.source !== '@vectorize-io/hindsight-coding-agents'
      || hindsight.spec.tools.hindsight.url || hindsight.spec.tools.hindsight.args
      || !hindsight.spec.groups.memory.includes('hindsight-deployment')
      || hindsight.vendors['anthropic-skills']?.revision !== '3b3fad96af16a10759d930941b4520ba0c40edae'
      || hindsight.vendors['hindsight-memory']?.revision !== '9269b88417ed263e5a8350f2e416ca2b322756b1'
      || hindsight.vendors.mattpocock?.revision !== '8b78b531ab965735c5dc74f6f7a219e1e37326df'
      || personal.vendors['hindsight-memory'] || Object.values(hindsight.spec.groups).flat().length !== 11) {
      throw new Error(`Invalid packed Common capabilities: ${role}`)
    }
    for (const source of [hindsight, personal]) {
      const names = [...Object.keys(source.spec.tools), ...Object.values(source.spec.groups).flat(), ...Object.keys(loaded.requiredSkillFiles ?? {}), ...(loaded.optionalSkills ?? [])]
      if (Object.keys(source.spec.tools).length !== 6
        || names.some(name => ['grill-me', 'handoff', 'playwright', 'sequential-thinking'].includes(name))) {
        throw new Error(`Missing or retired project capability: ${role}`)
      }
    }
  }

  const fixtureRoot = path.join(temporaryRoot, 'fixture')
  const airulesHome = path.join(temporaryRoot, 'airules-home')
  const userHome = path.join(temporaryRoot, 'user')
  fs.mkdirSync(path.join(fixtureRoot, 'bundles', 'smoke'), { recursive: true })
  fs.mkdirSync(path.join(userHome, '.codex'), { recursive: true })
  fs.writeFileSync(path.join(fixtureRoot, 'package.json'), '{"type":"module"}\n')
  fs.writeFileSync(path.join(fixtureRoot, 'bundles', 'smoke', 'role.yaml'), `${[
    'schema_version: 1',
    'role_id: smoke',
    'hosts: [codex]',
  ].join('\n')}\n`)
  const installOutput = run(airulesExecutable, [
    'install',
    'smoke',
    '--repo-root',
    fixtureRoot,
    '--home',
    airulesHome,
    '--user-home',
    userHome,
    '--host',
    'codex',
    '--skip-vendors',
    '--no-verify',
  ], { cwd: consumerRoot, capture: true })
  if (!installOutput.includes('[install] smoke 完成: codex'))
    throw new Error(`Packed airules install did not complete the fixture role:\n${installOutput}`)
  if (!fs.existsSync(path.join(userHome, '.agents', 'skills')))
    throw new Error('Packed airules install did not create the global Agent skills projection')

  for (const [name, scenario] of roleInstallScenarios) {
    await runRoleInstallScenario(installedPackageRoot, scenario)
    console.log(`Packed role installation: ${name}`)
  }
  console.log(`Packed ${packageJson.name}@${packageJson.version} installs and runs successfully.`)
}
finally {
  fs.rmSync(temporaryRoot, { recursive: true, force: true })
}
