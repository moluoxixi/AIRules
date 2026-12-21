// Copied verbatim into each distribution. Load only Node builtins until the
// complete input tree, including the runtime and host layouts, is verified.
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const entry = fileURLToPath(import.meta.url)

export function bundleDigest(root) {
  const digest = createHash('sha256')
  function visit(dir) {
    const names = fs.readdirSync(path.join(root, dir)).sort()
    if (new Set(names.map(name => name.toLowerCase())).size !== names.length)
      throw new Error('Conflicting filenames in distribution')
    for (const name of names) {
      const relative = path.posix.join(dir, name)
      const file = path.join(root, relative)
      const stat = fs.lstatSync(file)
      if (/[\\:]/u.test(name) || (!stat.isDirectory() && !stat.isFile()))
        throw new Error(`Invalid distribution path or link: ${relative}`)
      if (relative === 'SHA256' && stat.isFile())
        continue
      digest.update(JSON.stringify(relative))
      if (stat.isDirectory()) {
        digest.update('/')
        visit(relative)
      }
      else {
        digest.update(createHash('sha256').update(fs.readFileSync(file)).digest('hex'))
      }
    }
  }
  visit('')
  return `${digest.digest('hex')}\n`
}

export function inputPath(dir, target) {
  if (/[\\:]/u.test(target) || target.split('/').some(part => !part || part === '.' || part === '..'))
    throw new Error(`Invalid distribution target: ${target}`)
  return path.join(dir, 'inputs', target)
}

function argumentsForProject(args) {
  const usage = 'node .agents/<role>/install.mjs [install|verify|uninstall] [--host codex|claude|all] [--extensions]'
  const action = !args.length || args[0].startsWith('--') ? 'install' : args.shift()
  if (!['install', 'verify', 'uninstall'].includes(action))
    throw new Error(usage)
  let host
  let extensions = false
  while (args.length) {
    const flag = args.shift()
    if (flag === '--extensions' && !extensions && action !== 'uninstall') {
      extensions = true
    }
    else if (!host && (flag === '--host' || flag.startsWith('--host='))) {
      host = flag === '--host' ? args.shift() : flag.slice('--host='.length)
      if (!['codex', 'claude', 'all'].includes(host))
        throw new Error(usage)
    }
    else {
      throw new Error(usage)
    }
  }
  return { action, host, extensions }
}

async function install() {
  const { action, host, extensions } = argumentsForProject(process.argv.slice(2))
  const dir = path.dirname(entry)
  const role = path.basename(dir)
  const agents = path.dirname(dir)
  const project = path.dirname(agents)
  const requested = process.argv[1]
  const installerName = path.basename(entry)
  if (!['airules-install.mjs', 'install.mjs'].includes(installerName) || path.basename(agents) !== '.agents'
    || !fs.lstatSync(requested).isFile() || path.basename(requested) !== installerName
    || path.basename(path.dirname(requested)) !== role || path.basename(path.dirname(path.dirname(requested))) !== '.agents') {
    throw new Error('Expected <project>/.agents/<role>/airules-install.mjs without links')
  }
  const expected = bundleDigest(dir)
  const checksum = path.join(dir, 'SHA256')
  if (!fs.lstatSync(checksum, { throwIfNoEntry: false })?.isFile() || fs.readFileSync(checksum, 'utf8') !== expected)
    throw new Error('Distribution integrity check failed. Restore the complete trusted package.')
  const data = JSON.parse(fs.readFileSync(path.join(dir, 'bundle.json'), 'utf8'))
  if (data.format !== 1 || data.role !== role)
    throw new Error('Distribution does not match the selected role directory')
  const { manifest, assets, roleVendorId, roleMcp } = data
  if (extensions && !manifest.scope.optionalSkills?.length)
    throw new Error(`No optional skills declared by ${role}`)
  const { runPreparedProject, assertProjectionDirectory } = await import(pathToFileURL(path.join(dir, 'airules.mjs')).href)
  assertProjectionDirectory(path.dirname(requested))
  const hosts = !host ? [] : host === 'all' ? manifest.hosts : [host]
  const userHome = os.homedir()
  const paths = { role, userHome, moluoHome: path.join(userHome, '.moluoxixi') }
  const installedHosts = !host || (action === 'uninstall' && host === 'all')
  const root = runPreparedProject(action, manifest, paths, hosts, project, installedHosts, (apply, optional) => apply({
    roleVendorId,
    roleSource: path.join(dir, 'role'),
    roleMcpPath: roleMcp ? path.join(dir, 'role/mcp.json') : undefined,
    assets: [
      ...assets,
      ...optional.map(name => ({ kind: 'skill', vendorId: roleVendorId, target: `skills/${name}`, setup: [], origin: role })),
    ].map(asset => ({ ...asset, source: inputPath(dir, asset.target) })),
  }), { distribution: expected.trim(), extensions })
  const status = { install: 'Installed and verified', verify: 'Verified', uninstall: 'Uninstalled' }
  console.log(status[action], role, root)
}

export function isMainModule(url) {
  const main = process.argv[1]
  if (!main || !path.isAbsolute(main) || !fs.existsSync(main))
    return false
  const file = fileURLToPath(url)
  return main === file || fs.realpathSync(main) === file
}

if (isMainModule(import.meta.url)) {
  install().catch((error) => {
    console.error(error.message)
    process.exitCode = 1
  })
}
