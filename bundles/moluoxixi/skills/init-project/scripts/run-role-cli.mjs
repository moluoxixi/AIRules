#!/usr/bin/env node

import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { assertProjectRoot, safeTarget } from './core/extension-transaction.mjs'
import { installExtension, normalizePlatforms, PLATFORM_ORDER } from './install-extension.mjs'
import { localizeBootstrapTask } from './localize-bootstrap.mjs'

function main() {
  const options = parseArgs(process.argv.slice(2))
  const projectRoot = assertProjectRoot(options.project ?? process.cwd())
  const platforms = normalizePlatforms(options.platforms)
  const cli = resolveRoleCli(projectRoot)
  const workflowRootExisted = fs.existsSync(path.join(projectRoot, '.moluoxixi'))
  const bootstrapTaskExisted = fs.existsSync(path.join(projectRoot, '.moluoxixi', 'tasks', '00-bootstrap-guidelines', 'task.json'))
  const cliArgs = [
    'init',
    ...platforms.map(platform => `--${platform}`),
    ...options.passthrough,
  ]
  const command = cli.kind === 'node' ? process.execPath : cli.entry
  const args = cli.kind === 'node' ? [cli.entry, ...cliArgs] : cliArgs
  const result = spawnSync(command, args, {
    cwd: projectRoot,
    env: process.env,
    stdio: 'inherit',
    windowsHide: true,
  })
  if (result.error)
    throw result.error
  if (result.status !== 0) {
    process.exitCode = result.status ?? 1
    return
  }
  if (!fs.statSync(path.join(projectRoot, '.moluoxixi'), { throwIfNoEntry: false })?.isDirectory())
    throw new Error('Moluoxixi initialization exited successfully but did not create .moluoxixi')

  const bootstrapTaskCreated = !bootstrapTaskExisted
    && fs.existsSync(path.join(projectRoot, '.moluoxixi', 'tasks', '00-bootstrap-guidelines', 'task.json'))
  const bootstrapLocalization = bootstrapTaskExisted
    ? { status: 'preserved', reason: 'preexisting-task' }
    : workflowRootExisted
      ? { status: 'preserved', reason: 'reinitialization' }
      : localizeBootstrapTask({
          project: projectRoot,
          enabled: true,
        })
  const extension = installExtension({
    project: projectRoot,
    platforms,
    force: options.force,
  })
  process.stdout.write(`${JSON.stringify({
    freshInitialization: !workflowRootExisted,
    bootstrapTaskCreated,
    bootstrapLocalization,
    extension,
  }, null, 2)}\n`)
  if (extension.conflicts.length > 0)
    process.exitCode = 2
}

function parseArgs(argv) {
  const options = { force: false, passthrough: [], platforms: [], project: undefined }
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index]
    if (arg === '--project') {
      options.project = requireValue(argv, ++index, '--project')
      continue
    }
    if (arg.startsWith('--project=')) {
      options.project = arg.slice('--project='.length)
      continue
    }
    if (arg === '--platform') {
      options.platforms.push(requireValue(argv, ++index, '--platform'))
      continue
    }
    if (arg.startsWith('--platform=')) {
      options.platforms.push(arg.slice('--platform='.length))
      continue
    }
    if (arg === '--developer') {
      options.passthrough.push('--user', requireValue(argv, ++index, '--developer'))
      continue
    }
    if (arg === '--force')
      options.force = true
    const platform = platformFlag(arg)
    if (platform)
      options.platforms.push(platform)
    else if (['--yes', '-y', '--force', '--skip-existing'].includes(arg))
      options.passthrough.push(arg)
    else if (arg === '--user' || arg === '-u')
      options.passthrough.push(arg, requireValue(argv, ++index, arg))
    else throw new Error(`Unsupported initialization option or platform: ${arg}`)
  }
  return options
}

function platformFlag(arg) {
  if (arg === '--claude-code')
    return 'claude'
  const value = arg.startsWith('--') ? arg.slice(2) : ''
  return PLATFORM_ORDER.includes(value) ? value : undefined
}

function requireValue(argv, index, option) {
  const value = argv[index]
  if (!value || value.startsWith('--'))
    throw new Error(`${option} requires a value`)
  return value
}

function resolveRoleCli(projectRoot) {
  if (process.env.MOLUOXIXI_ROLE_CLI)
    return classifyEntry(path.resolve(process.env.MOLUOXIXI_ROLE_CLI))
  const local = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../packages/cli/dist/cli/index.js')
  if (fs.statSync(local, { throwIfNoEntry: false })?.isFile() && fs.existsSync(path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../role.yaml')))
    return classifyEntry(local)
  const source = '.airules/moluoxixi.packages'
  const receipt = safeTarget(projectRoot, '.airules/moluoxixi.json')
  if (!fs.lstatSync(receipt, { throwIfNoEntry: false })?.isFile())
    throw new Error('Install moluoxixi in the target project before initialization')
  const { files } = JSON.parse(fs.readFileSync(receipt, 'utf8'))
  const packages = Object.entries(files).filter(([file]) => file.startsWith(`${source}/`))
  if (!packages.length)
    throw new Error('Project package sources are missing. Reinstall moluoxixi.')
  const digest = createHash('sha256').update(JSON.stringify(packages)).digest('hex')
  const cache = '.airules/moluoxixi/runtime'
  const runtime = `${cache}/${digest}`
  const entry = safeTarget(projectRoot, `${runtime}/cli/dist/cli/index.js`)
  if (fs.lstatSync(entry, { throwIfNoEntry: false })?.isFile())
    return classifyEntry(entry)
  const directory = path.dirname(safeTarget(projectRoot, `${cache}/.gitignore`))
  fs.mkdirSync(directory, { recursive: true })
  const ignore = path.join(directory, '.gitignore')
  if (!fs.existsSync(ignore))
    fs.writeFileSync(ignore, '*\n', { flag: 'wx' })
  const work = fs.mkdtempSync(path.join(directory, 'build-'))
  try {
    const cli = path.join(work, 'cli')
    const coreName = '@moluoxixi/airules-moluoxixi-core'
    const core = path.join(work, 'node_modules', coreName)
    const src = path.dirname(safeTarget(projectRoot, `${source}/cli/package.json`))
    const { dependencies, devDependencies } = JSON.parse(fs.readFileSync(path.join(src, 'package.json'), 'utf8'))
    delete dependencies[coreName]
    dependencies.typescript = devDependencies.typescript
    fs.writeFileSync(path.join(work, 'package.json'), JSON.stringify({ private: true, dependencies }))
    function run(command, args, cwd = work) {
      const result = spawnSync(command, args, {
        cwd,
        stdio: 'inherit',
        windowsHide: true,
        shell: process.platform === 'win32' && command === 'npm',
      })
      if (result.error || result.status !== 0)
        throw result.error ?? new Error(`Project CLI build failed: ${command}`)
    }
    run('npm', ['install', '--prefix', '.', '--cache', '../.npm-cache', '--no-package-lock', '--ignore-scripts', '--no-audit', '--no-fund'])
    for (const [name, destination] of [['core', core], ['cli', cli]]) {
      const folder = path.dirname(safeTarget(projectRoot, `${source}/${name}/package.json`))
      fs.cpSync(folder, destination, { recursive: true })
      run(process.execPath, [path.join(work, 'node_modules/typescript/bin/tsc'), '--noCheck'], destination)
    }
    run(process.execPath, ['scripts/copy-templates.js'], cli)
    fs.renameSync(work, path.join(projectRoot, runtime))
    return classifyEntry(entry)
  }
  finally {
    fs.rmSync(work, { recursive: true, force: true })
  }
}

function classifyEntry(entry) {
  if (!fs.statSync(entry, { throwIfNoEntry: false })?.isFile())
    throw new Error(`Moluoxixi role CLI does not exist: ${entry}`)
  return { entry, kind: /\.[cm]?js$/iu.test(entry) ? 'node' : 'command' }
}

try {
  main()
}
catch (error) {
  process.stderr.write(`Error: ${error instanceof Error ? error.message : String(error)}\n`)
  process.exitCode = 1
}
