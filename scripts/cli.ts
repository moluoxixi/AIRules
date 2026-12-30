#!/usr/bin/env node
import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import kleur from 'kleur'
import {
  compareContractFiles,
  createContractErrorAudit,
  serializeContractAudit,
  writeContractAudit,
} from './lib/contract-diff.js'
import { HOST_IDS } from './lib/hosts.js'
import { memoryName } from './lib/project-common.js'
import { projectReport } from './lib/project-install.js'
import { requireRoleName } from './lib/role-assets.js'
import {
  getDefaultMoluoHome,
  resolveHostTargets,
  syncToHosts,
  uninstallProject,
  verifyHosts,
} from './lib/tool.js'

function findPackageRoot(fromFileUrl: string): string {
  let currentDir = path.dirname(fileURLToPath(fromFileUrl))

  while (!existsSync(path.join(currentDir, 'package.json'))) {
    const parentDir = path.dirname(currentDir)
    if (parentDir === currentDir) {
      throw new Error(`Unable to locate package.json from ${fromFileUrl}`)
    }

    currentDir = parentDir
  }

  return currentDir
}

const PACKAGE_ROOT = findPackageRoot(import.meta.url)
const PACKAGE_MANIFEST = JSON.parse(readFileSync(path.join(PACKAGE_ROOT, 'package.json'), 'utf8')) as {
  version?: unknown
}
const PACKAGE_VERSION = (() => {
  if (typeof PACKAGE_MANIFEST.version !== 'string' || !/^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$/u.test(PACKAGE_MANIFEST.version)) {
    throw new Error(`Invalid package version in ${path.join(PACKAGE_ROOT, 'package.json')}`)
  }
  return PACKAGE_MANIFEST.version
})()
function printHelp() {
  console.log(`Usage:
  airules install <role> [--project <dir>] [--host codex|claude|all] [--memory hindsight|basic-memory] [--extensions]
  airules common install development [--host codex|claude|all] [--memory hindsight|basic-memory]
  airules common update [--memory hindsight|basic-memory]
  airules common uninstall [--host codex|claude|all]
  airules update <role> [--project <dir>] [--memory hindsight|basic-memory]
  airules list [--project <dir>]
  airules verify [--project <dir>]
  airules verify <role> [--project <dir>] [--host <codex|claude|all>]
  airules uninstall <role> [--project <dir>] [--host <codex|claude|all>]
  airules sync <role> [options]  # deprecated install alias
  airules contract-diff --expected <openapi.json|yaml> --actual <openapi.json|yaml> [--output <audit.json>]
  airules --version

Commands:
  install        从远程安装或更新项目套装，执行声明的必需脚本并校验
  verify         校验一套已安装套装的宿主投影
  uninstall      校验并卸载项目套装，保留项目资料和其他技能
  sync           install 的兼容别名；套装名称仍为必填
  contract-diff  确定性比对两个 OpenAPI 3.x 契约

Selectable hosts:
  ${HOST_IDS.join(', ')}

Bundles: matt, lite-workflow, trellis, moluoxixi, superpowers.
Install accepts exactly one role. Built-in bundles default to the current project and Codex.
Use --project <existing directory> to choose another project. Existing hosts are retained.
Use --host all for both platforms. Claude Code also accepts --host claude-code.
--memory hindsight opts the selected project and its subdirectories into the user-level Coding Agents plugin.
`)
}

function printContractDiffHelp() {
  console.log(`Usage:
  airules contract-diff --expected <file> --actual <file> [options]

Options:
  --capabilities              输出稳定的机器可读能力握手
  --output <file>             原子写入 JSON 审计报告
  --expected-label <name>     权威侧标签，默认 expected
  --actual-label <name>       被比对侧标签，默认 actual
  --expected-version <value>  权威侧不可变版本或 revision
  --actual-version <value>    被比对侧不可变版本或 revision

Exit codes:
  0  无阻断差异
  1  输入无效、不支持或引用无法解析
  2  存在阻断差异
`)
}

function parseCommandArgs(args: string[]) {
  return parseArgs({
    args,
    allowPositionals: true,
    options: {
      'help': { type: 'boolean', short: 'h' },
      'home': { type: 'string' },
      'memory': { type: 'string' },
      'extensions': { type: 'boolean' },
      'host': { type: 'string' },
      'no-verify': { type: 'boolean' },
      'project': { type: 'string' },
      'repo-root': { type: 'string' },
      'role': { type: 'string' },
      'skip-vendors': { type: 'boolean' },
      'user-home': { type: 'string' },
    },
    strict: true,
  })
}

function requireCommandRole(command: 'install' | 'sync' | 'verify' | 'uninstall' | 'update', positionals: string[], roleOption: string | undefined): string {
  if (positionals.length > 1)
    throw new Error(`${command} accepts exactly one role`)
  if (positionals.length === 1 && roleOption !== undefined)
    throw new Error(`${command} received the role twice; use a positional role`)

  const role = positionals[0] ?? roleOption
  if (role === undefined || role === '')
    throw new Error(`${command} requires a role; use: airules install <role>`)
  if (role === 'general')
    return 'common'
  if (role === 'memory-superpowers')
    return 'superpowers'
  if (role === 'development')
    throw new Error('Use airules common install development')
  return requireRoleName(role)
}

function commonOptions(values: Record<string, string | boolean | undefined>, role: string) {
  return {
    home: String(values.home ?? getDefaultMoluoHome()),
    host: String(values.host ?? 'all'),
    defaultHost: values.host === undefined,
    extensions: values.extensions === true,
    project: values.project === undefined ? undefined : String(values.project),
    repoRoot: String(values['repo-root'] ?? PACKAGE_ROOT),
    role,
    userHome: values['user-home'] === undefined ? undefined : String(values['user-home']),
  }
}

function parseContractDiffArgs(args: string[]) {
  return parseArgs({
    args,
    allowPositionals: false,
    options: {
      'actual': { type: 'string' },
      'actual-label': { type: 'string' },
      'actual-version': { type: 'string' },
      'capabilities': { type: 'boolean' },
      'expected': { type: 'string' },
      'expected-label': { type: 'string' },
      'expected-version': { type: 'string' },
      'help': { type: 'boolean', short: 'h' },
      'output': { type: 'string', short: 'o' },
    },
    strict: true,
  })
}

function preScanContractDiffPaths(args: string[]): { expected?: string, actual?: string, output?: string } {
  const found: Record<'expected' | 'actual' | 'output', string[]> = {
    expected: [],
    actual: [],
    output: [],
  }
  const names = new Map([
    ['--actual', 'actual'],
    ['--expected', 'expected'],
    ['--output', 'output'],
    ['-o', 'output'],
  ] as const)

  for (let index = 0; index < args.length; index += 1) {
    const argument = args[index]
    if (argument === '--') {
      break
    }
    const inline = /^--(actual|expected|output)=(.*)$/u.exec(argument)
    if (inline) {
      const [, name, value] = inline
      if (value !== '') {
        found[name as keyof typeof found].push(value)
      }
      continue
    }
    const name = names.get(argument as '--actual' | '--expected' | '--output' | '-o')
    const candidate = args[index + 1]
    if (name !== undefined && candidate !== undefined && candidate !== '' && !candidate.startsWith('-')) {
      found[name].push(candidate)
      index += 1
    }
  }

  const single = (values: string[]): string | undefined => values.length === 1 ? values[0] : undefined
  return {
    expected: single(found.expected),
    actual: single(found.actual),
    output: single(found.output),
  }
}

async function runInstall(args: string[], command: 'install' | 'sync' | 'update') {
  const { positionals, values } = parseCommandArgs(args)
  if (values.help === true) {
    printHelp()
    return
  }

  const role = requireCommandRole(command, positionals, values.role)
  if (command === 'sync')
    console.warn(kleur.yellow('[deprecated] Use `airules install <role>`; `sync` will be removed in a future release.'))

  const options = commonOptions(values, role)
  const result = await syncToHosts({
    ...options,
    memory: values.memory === undefined ? undefined : memoryName(values.memory),
    update: command === 'update',
    skipVendors: values['skip-vendors'] === true,
    verify: values['no-verify'] !== true,
  })

  console.log(kleur.green(`[install] ${role} 完成: ${result.projectedHosts.join(', ') || '无宿主投影'}`))
  console.log(result.project ? `[project] ${result.project}` : `[home] ${result.moluoHome}`)
  if (result.skippedHosts.length > 0) {
    console.log(`[skip] 宿主目录不存在: ${result.skippedHosts.join(', ')}`)
  }
}

async function runVerifyOrUninstall(command: 'verify' | 'uninstall', args: string[]) {
  const { positionals, values } = parseCommandArgs(args)
  if (values.help === true) {
    printHelp()
    return
  }

  if (values.memory !== undefined || (values.extensions && command !== 'verify'))
    throw new Error(`Unexpected option for ${command}`)
  if (command === 'verify' && !positionals.length && values.role === undefined) {
    projectReport(values.project ?? process.cwd(), true, values.host ? resolveHostTargets(values.host) : [], values['user-home'])
    return
  }
  const role = requireCommandRole(command, positionals, values.role)
  const options = commonOptions(values, role)
  if (command === 'uninstall') {
    const root = await uninstallProject(options)
    console.log(kleur.green(`[uninstall] ${role} 已从 ${root} 移除`))
    return
  }
  const targets = await verifyHosts(options)
  console.log(kleur.green(targets.length > 0
    ? `[verify] ${role} 通过: ${targets.join(', ')}`
    : `[verify] ${role} 公共层通过，无宿主投影`))
}

function runContractDiff(args: string[]) {
  const preScannedPaths = preScanContractDiffPaths(args)
  let parsed: ReturnType<typeof parseContractDiffArgs>
  try {
    parsed = parseContractDiffArgs(args)
  }
  catch (error) {
    const options = {
      expectedPath: preScannedPaths.expected ?? '<missing --expected>',
      actualPath: preScannedPaths.actual ?? '<missing --actual>',
    }
    let audit = createContractErrorAudit(options, error)
    if (preScannedPaths.output !== undefined) {
      try {
        writeContractAudit(
          preScannedPaths.output,
          audit,
          [preScannedPaths.expected, preScannedPaths.actual].filter((value): value is string => value !== undefined),
        )
      }
      catch (writeError) {
        audit = createContractErrorAudit(options, writeError)
      }
    }
    process.stdout.write(serializeContractAudit(audit))
    process.exitCode = 1
    return
  }
  const { values } = parsed
  if (values.help === true) {
    printContractDiffHelp()
    return
  }
  if (values.capabilities === true) {
    process.stdout.write(`${JSON.stringify({
      name: 'airules-contract-diff',
      report_version: 1,
      cli_version: PACKAGE_VERSION,
      exit_codes: { pass: 0, fail: 2, error: 1 },
    })}\n`)
    process.exitCode = 0
    return
  }

  const expectedPath = values.expected === undefined || values.expected === ''
    ? '<missing --expected>'
    : values.expected
  const actualPath = values.actual === undefined || values.actual === ''
    ? '<missing --actual>'
    : values.actual
  const expectedLabel = values['expected-label']?.trim() ? values['expected-label'] : undefined
  const actualLabel = values['actual-label']?.trim() ? values['actual-label'] : undefined
  const expectedVersion = values['expected-version']?.trim() ? values['expected-version'] : undefined
  const actualVersion = values['actual-version']?.trim() ? values['actual-version'] : undefined
  const options = {
    expectedPath,
    actualPath,
    expectedLabel,
    actualLabel,
    expectedVersion,
    actualVersion,
  }
  let audit
  let exitCode = 0
  try {
    if (values.expected === undefined || values.expected === '' || values.actual === undefined || values.actual === '') {
      throw new Error('contract-diff requires non-empty --expected and --actual paths')
    }
    const emptyMetadata = [
      ['--expected-label', values['expected-label']],
      ['--actual-label', values['actual-label']],
      ['--expected-version', values['expected-version']],
      ['--actual-version', values['actual-version']],
    ].find(([, value]) => typeof value === 'string' && value.trim() === '')
    if (emptyMetadata) {
      throw new Error(`contract-diff requires a non-empty ${emptyMetadata[0]} value`)
    }
    audit = compareContractFiles(options)
    exitCode = audit.status === 'fail' ? 2 : 0
  }
  catch (error) {
    audit = createContractErrorAudit(options, error)
    exitCode = 1
  }

  if (values.output !== undefined) {
    try {
      writeContractAudit(values.output, audit, [values.expected, values.actual].filter((value): value is string => value !== undefined && value !== ''))
    }
    catch (error) {
      audit = createContractErrorAudit(options, error)
      exitCode = 1
    }
  }
  process.stdout.write(serializeContractAudit(audit))
  process.exitCode = exitCode
}

async function main() {
  const [command, ...commandArgs] = process.argv.slice(2)

  if (command === undefined || command === 'help' || command === '--help' || command === '-h') {
    printHelp()
    return
  }

  if (command === 'list') {
    const { values } = parseArgs({ args: commandArgs, options: { project: { type: 'string' } } })
    projectReport(values.project ?? process.cwd())
    return
  }
  if (command === 'common') {
    const [action, ...args] = commandArgs
    if (action === 'install' && args[0] === 'development')
      return runInstall(['common', ...args.slice(1)], 'install')
    if (action === 'update')
      return runInstall(['common', ...args], 'update')
    if (action === 'uninstall')
      return runVerifyOrUninstall('uninstall', ['common', ...args])
    if (action === '--help' || action === '-h')
      return printHelp()
    throw new Error('Use airules common install development, common update or common uninstall')
  }
  if (command === 'install' || command === 'sync' || command === 'update') {
    await runInstall(commandArgs, command)
    return
  }

  if (command === 'verify' || command === 'uninstall') {
    await runVerifyOrUninstall(command, commandArgs)
    return
  }

  if (command === '--version') {
    console.log(PACKAGE_VERSION)
    return
  }

  if (command === 'contract-diff') {
    runContractDiff(commandArgs)
    return
  }

  throw new Error(`Unknown command: ${command}`)
}

main().catch((error) => {
  console.error(kleur.red(String(error)))
  process.exit(1)
})
