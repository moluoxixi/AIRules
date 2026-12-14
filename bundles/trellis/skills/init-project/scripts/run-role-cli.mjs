#!/usr/bin/env node

import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { assertProjectRoot, safeTarget } from './core/extension-transaction.mjs'
import { installExtension, normalizePlatforms, PLATFORM_ORDER } from './install-extension.mjs'
import { localizeBootstrapTask } from './localize-bootstrap.mjs'

const SKILL_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

function main() {
  const options = parseArgs(process.argv.slice(2))
  const projectRoot = assertProjectRoot(options.project ?? process.cwd())
  const platforms = normalizePlatforms(options.platforms)
  const cli = resolveRoleCli(projectRoot)
  const workflowRootExisted = fs.existsSync(path.join(projectRoot, '.trellis'))
  const bootstrapTaskExisted = fs.existsSync(path.join(projectRoot, '.trellis', 'tasks', '00-bootstrap-guidelines', 'task.json'))
  const cliArgs = [
    'init',
    ...platforms.map(nativePlatformFlag),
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
  if (!fs.statSync(path.join(projectRoot, '.trellis'), { throwIfNoEntry: false })?.isDirectory())
    throw new Error('Trellis initialization exited successfully but did not create .trellis')

  const bootstrapTaskCreated = !bootstrapTaskExisted
    && fs.existsSync(path.join(projectRoot, '.trellis', 'tasks', '00-bootstrap-guidelines', 'task.json'))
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
  const readme = injectReadme(projectRoot)
  process.stdout.write(`${JSON.stringify({
    freshInitialization: !workflowRootExisted,
    bootstrapTaskCreated,
    bootstrapLocalization,
    extension,
    readme,
  }, null, 2)}\n`)
  if (extension.conflicts.length > 0 || readme.status === 'conflict')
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
      options.passthrough.push('-u', requireValue(argv, ++index, '--developer'))
      continue
    }
    if (arg.startsWith('--developer=')) {
      options.passthrough.push('-u', requireValue([arg.slice('--developer='.length)], 0, '--developer'))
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
  if (arg === '--claude' || arg === '--claude-code')
    return 'claude'
  const value = arg.startsWith('--') ? arg.slice(2) : ''
  return PLATFORM_ORDER.includes(value) ? value : undefined
}

function nativePlatformFlag(platform) {
  return platform === 'claude' ? '--claude' : `--${platform}`
}

function requireValue(argv, index, option) {
  const value = argv[index]
  if (!value || value.startsWith('--'))
    throw new Error(`${option} requires a value`)
  return value
}

function resolveRoleCli(projectRoot) {
  if (process.env.TRELLIS_ROLE_CLI)
    return classifyEntry(path.resolve(process.env.TRELLIS_ROLE_CLI))
  const name = '@mindfoldhq/trellis'
  const runtime = '.airules/trellis/runtime'
  const directory = path.dirname(safeTarget(projectRoot, `${runtime}/.gitignore`))
  const packageFile = () => safeTarget(projectRoot, `${runtime}/node_modules/${name}/package.json`)
  if (!fs.lstatSync(packageFile(), { throwIfNoEntry: false })) {
    fs.mkdirSync(directory, { recursive: true })
    const ignored = path.join(directory, '.gitignore')
    if (!fs.existsSync(ignored))
      fs.writeFileSync(ignored, '*\n', { flag: 'wx' })
    safeTarget(projectRoot, `${runtime}/.npm-cache/.keep`)
    const child = spawnSync('npm', [
      'install',
      '--prefix',
      '.',
      '--cache',
      '.npm-cache',
      '--no-save',
      '--no-package-lock',
      '--ignore-scripts',
      '--no-audit',
      '--no-fund',
      `${name}@latest`,
    ], { cwd: directory, stdio: 'inherit', windowsHide: true, shell: process.platform === 'win32' })
    if (child.error || child.status !== 0)
      throw child.error ?? new Error(`Project CLI installation failed: ${name}`)
  }
  const filename = packageFile()
  if (!fs.lstatSync(filename).isFile())
    throw new Error(`Invalid project CLI manifest: ${filename}`)
  const manifest = JSON.parse(fs.readFileSync(filename, 'utf8'))
  const bin = typeof manifest.bin === 'string' ? manifest.bin : manifest.bin?.trellis
  if (manifest.name !== name || typeof bin !== 'string' || path.isAbsolute(bin) || bin.split(/[\\/]/u).includes('..'))
    throw new Error(`Invalid project CLI: ${filename}`)
  const entry = safeTarget(projectRoot, `${runtime}/node_modules/${name}/${bin}`)
  if (!fs.lstatSync(entry).isFile())
    throw new Error(`Invalid project CLI entry: ${entry}`)
  return { entry, kind: 'node' }
}

function classifyEntry(entry) {
  if (!fs.statSync(entry, { throwIfNoEntry: false })?.isFile())
    throw new Error(`Trellis role CLI does not exist: ${entry}`)
  return { entry, kind: /\.[cm]?js$/iu.test(entry) ? 'node' : 'command' }
}

function injectReadme(projectRoot) {
  const injector = process.env.TRELLIS_README_INJECTOR
    ? path.resolve(process.env.TRELLIS_README_INJECTOR)
    : path.join(SKILL_ROOT, 'scripts', 'inject-readme.mjs')
  if (!fs.statSync(injector, { throwIfNoEntry: false })?.isFile())
    throw new Error(`Trellis README injector does not exist: ${injector}`)
  const result = spawnSync(process.execPath, [injector, '--project', projectRoot], {
    cwd: projectRoot,
    encoding: 'utf8',
    env: process.env,
    windowsHide: true,
  })
  if (result.error)
    throw result.error
  if (result.status === 2) {
    if (result.stderr)
      process.stderr.write(result.stderr)
    return { status: 'conflict' }
  }
  if (result.status !== 0) {
    const error = new Error(`Trellis README injector failed with exit code ${result.status ?? 1}${result.stderr ? `: ${result.stderr.trim()}` : ''}`)
    error.exitCode = result.status ?? 1
    throw error
  }
  try {
    return JSON.parse(result.stdout)
  }
  catch {
    throw new Error('README injector returned invalid output')
  }
}

try {
  main()
}
catch (error) {
  process.stderr.write(`Error: ${error instanceof Error ? error.message : String(error)}\n`)
  process.exitCode = Number.isInteger(error?.exitCode) ? error.exitCode : 1
}
