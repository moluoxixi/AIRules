// Exercise a locally compiled bundle through the normal, receipt-based project installer.
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { runProject } from '../../../scripts/lib/project-install.ts'
import { loadVendorManifest } from '../../../scripts/lib/vendors.ts'
import { build, historyFile, sync } from './compile.mjs'

const repo = fileURLToPath(new URL('../../../', import.meta.url))
const role = 'lite-workflow'

// The installer clones a role source. Only stage the selected bundle and shared
// workflow tools, never the working tree, authoring profiles or the user's Git index.
export async function localManifest(profile, scratch, installing, plan = build(profile)) {
  sync(plan, false)
  const manifest = await loadVendorManifest(path.join(plan.root, 'role.yaml'))
  if (!installing)
    return manifest

  const source = path.join(scratch, 'source')
  const home = path.join(scratch, 'git-home')
  fs.mkdirSync(home)
  fs.mkdirSync(source)
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith('GIT_')))
  const git = (...args) => execFileSync('git', args, {
    cwd: source,
    env: { ...env, HOME: home, USERPROFILE: home, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: path.join(home, 'gitconfig') },
  })
  git('init', '-q', '-b', 'main')
  const dest = path.join(source, 'bundles', role)
  for (const [relative, bytes] of plan.inputsForInstall) {
    const file = path.join(dest, relative)
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.writeFileSync(file, bytes)
  }
  const copy = (from, to) => fs.cpSync(from, to, {
    recursive: true,
    filter(file) {
      if (fs.lstatSync(file).isSymbolicLink())
        throw new Error(`分发输入不允许符号链接 ${file}`)
      return !path.basename(file).startsWith('.') && path.basename(file) !== '__pycache__'
    },
  })
  if (plan.shared) {
    for (const relative of plan.core)
      copy(path.join(plan.root, relative), path.join(dest, relative))
  }
  for (const { root } of plan.dependencies.values()) {
    const target = path.join(source, path.relative(repo, root))
    copy(root, target)
  }
  copy(path.join(repo, 'common'), path.join(source, 'common'))
  for (const { vendors } of Object.values(manifest.common)) {
    const vendor = vendors['airules-common']
    vendor.repo = source
    for (const { source: relative } of vendor.links)
      copy(path.join(repo, relative), path.join(source, relative))
  }
  git('add', 'bundles', 'capabilities', 'common')
  git('-c', 'user.name=LW local', '-c', 'user.email=local@example.invalid', 'commit', '-qm', 'Compiled LW distribution')
  manifest.vendors['requirement-flow-role'].repo = source
  return manifest
}

function history(project, storage) {
  const receipt = path.join(fs.realpathSync(project), '.airules', `${role}.json`)
  if (!fs.existsSync(receipt))
    return
  if (fs.realpathSync(receipt) !== receipt || !fs.statSync(receipt).isFile())
    throw new Error('安装清单路径不符合预期')
  const bytes = fs.readFileSync(receipt)
  const state = JSON.parse(bytes)
  if (!Array.isArray(state?.assets?.localSkills))
    return storage(createHash('sha256').update(bytes).digest('hex'))
  // The immutable base contains all template bytes and initial rules. The
  // project may legitimately regenerate the host agents and local skills.
  const local = new Set(state.assets.localSkills)
  const fixed = Object.entries(state.files).filter(([file]) => {
    const [host, type, name] = file.split('/')
    return !(type === 'agents' && ['.codex', '.claude'].includes(host))
      && !(type === 'skills' && ['.agents', '.claude'].includes(host) && local.has(name))
  })
  // Refreshing roles also records their former digests. Keep these on the
  // project receipt for replay, outside the lookup key for the installed base.
  const key = { ...state, assets: { ...state.assets, localSkills: [] }, files: Object.fromEntries(fixed) }
  delete key.retiredAgents
  return storage(createHash('sha256').update(JSON.stringify(key)).digest('hex'))
}

// History can supply a previous contract only. The installer checks the full
// receipt, including every generated file, before changing the project.
export function applyProfile(action, manifest, project, hosts, fingerprint, storage = historyFile) {
  const userHome = os.homedir()
  const paths = { role, userHome, moluoHome: path.join(userHome, '.moluoxixi') }
  const key = history(project, storage)
  const previous = key && fs.existsSync(key) ? JSON.parse(fs.readFileSync(key, 'utf8')) : undefined
  const run = operation => runProject(operation, manifest, paths, hosts, project, false, false, { previous, explicitHosts: true })
  if (action === 'verify') {
    const root = run(action)
    if (previous?.fingerprint !== fingerprint)
      throw new Error('无法确认安装内容与当前编排一致，请核对配置并重新安装')
    return root
  }
  const root = run(action)
  if (action === 'install')
    run('verify')
  const saved = history(root, storage)
  if (saved) {
    const record = action === 'install'
      ? { project: manifest.project, requiredSkillFiles: manifest.requiredSkillFiles, fingerprint }
      : previous
    if (record) {
      fs.mkdirSync(path.dirname(saved), { recursive: true })
      fs.writeFileSync(saved, `${JSON.stringify(record)}\n`)
    }
  }
  return root
}

async function main() {
  const [action, ...args] = process.argv.slice(2)
  const options = new Map()
  for (let i = 0; i < args.length; i += 2)
    options.set(args[i], args[i + 1])
  const host = options.get('--host')
  const project = options.get('--project')
  const profile = options.get('--profile')
  if (!['install', 'verify', 'uninstall'].includes(action) || args.length !== 6 || !profile || !project
    || !['codex', 'claude', 'all'].includes(host)) {
    throw new Error('node --import tsx scripts/profile.mjs install|verify|uninstall --profile NAME --project DIR --host codex|claude|all')
  }

  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'lw-local-'))
  try {
    const plan = build(profile)
    const manifest = await localManifest(profile, scratch, action === 'install', plan)
    const hosts = host === 'all' ? ['codex', 'claude'] : [host]
    const root = applyProfile(action, manifest, project, hosts, plan.fingerprint)
    console.log(JSON.stringify({ action, root, hosts, version: manifest.project.version }))
  }
  finally {
    fs.rmSync(scratch, { recursive: true, force: true })
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    console.error(error.message)
    process.exitCode = 1
  })
}
