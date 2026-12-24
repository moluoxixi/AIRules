import type { Buffer } from 'node:buffer'
import type { ProjectManifest, projectSources } from './project-hosts.js'
import { execFileSync, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { resolveHostDeclarationPath } from './hosts.js'
import { requireRoleName } from './role-assets.js'

let cached: Buffer | undefined
export function runtimeBytes() {
  if (!cached) {
    const location = fileURLToPath(import.meta.url)
    const scripts = path.resolve(path.dirname(location), '..')
    // A detached installer already is the runtime it must retain.
    const bundled = path.basename(location) === 'airules.mjs' ? location : path.join(scripts, 'project-runtime.mjs')
    cached = location.endsWith('.ts')
      ? execFileSync(process.execPath, [path.join(scripts, 'build-project-runtime.mjs'), '--stdout'], { maxBuffer: 8 * 1024 * 1024 })
      : fs.readFileSync(bundled)
  }
  return cached
}

export function runtimePath(role: string) {
  return `.airules/${requireRoleName(role)}.runtime`
}

export function checkedScript(root: string, file: string, digest: string) {
  const target = path.join(fs.realpathSync(root), file)
  if (!/^scripts\/[a-z][a-z0-9_-]*\.(?:mjs|py)$/u.test(file)
    || !fs.lstatSync(target, { throwIfNoEntry: false })?.isFile() || fs.realpathSync(target) !== target) {
    throw new Error(`Required script must be a regular file in the selected bundle: ${file}`)
  }
  const bytes = fs.readFileSync(target)
  if (createHash('sha256').update(bytes).digest('hex') !== digest)
    throw new Error(`Required script differs from installer declaration: ${file}`)
  return bytes
}

// Inventory checks the contents of each managed asset. Also check its parents
// here so misspelled or undeclared outputs cannot silently disappear at commit.
export function checkScriptOutputs(stage: string, entries: string[]) {
  const targets = new Set(entries)
  const parents = new Set<string>()
  for (const target of entries) {
    for (let dir = path.posix.dirname(target); dir !== '.'; dir = path.posix.dirname(dir))
      parents.add(dir)
  }
  function visit(dir: string) {
    for (const entry of fs.readdirSync(path.join(stage, dir), { withFileTypes: true })) {
      const rel = path.posix.join(dir, entry.name)
      if (targets.has(rel))
        continue
      if (!parents.has(rel) || !entry.isDirectory())
        throw new Error(`Unexpected required script output: ${rel}`)
      visit(rel)
    }
  }
  visit('')
}

// Execute only entries pinned by the bootstrap and matched against the remote
// project contract. The working directory is the pending projection. No hook is
// discovered from project files, no shell is involved and no host is run twice.
export function runRequiredScripts(
  next: string,
  role: string,
  hosts: string[],
  manifest: ProjectManifest,
  sources: ReturnType<typeof projectSources>,
  root: string,
) {
  const scripts = manifest.project.requiredScripts
  if (!scripts)
    return
  const checked = scripts.map(script => ({
    ...script,
    bytes: checkedScript(sources.roleSource, script.path, script.sha256),
  }))
  const runtime = path.join(next, runtimePath(role))
  const scratch = path.join(path.dirname(next), 'scripts')
  fs.mkdirSync(scratch)
  fs.mkdirSync(next, { recursive: true })
  if (sources.assets.runtime) {
    fs.mkdirSync(runtime, { recursive: true })
    if (manifest.project.orchestration) {
      fs.writeFileSync(path.join(runtime, 'airules.mjs'), runtimeBytes(), { flag: 'wx' })
      const declarations = path.dirname(resolveHostDeclarationPath())
      fs.mkdirSync(path.join(runtime, 'hosts'))
      for (const name of ['hosts.yaml', 'project.json'])
        fs.copyFileSync(path.join(declarations, name), path.join(runtime, 'hosts', name), fs.constants.COPYFILE_EXCL)
    }
  }
  const skills = [...sources.skills]
  for (const name of manifest.project.orchestration?.external ?? []) {
    if (manifest.project.common && !skills.some(skill => skill.name === name)) {
      const source = path.join(root, '.airules/common/development/skills', requireRoleName(name))
      if (!fs.lstatSync(path.join(source, 'SKILL.md'), { throwIfNoEntry: false })?.isFile())
        throw new Error(`Common skill missing: ${name}`)
      skills.push({ name, source, owned: false })
    }
  }
  const context = JSON.stringify({
    format: 1,
    role,
    hosts,
    project: manifest.project,
    ...(manifest.packages?.length ? { packages: manifest.packages } : {}),
    requiredSkillFiles: manifest.requiredSkillFiles,
    roleSource: sources.roleSource,
    skills,
  })
  const env = Object.fromEntries(Object.entries(process.env)
    .filter(([key]) => /^(?:PATH|SYSTEMROOT|WINDIR|PATHEXT|TEMP|TMP|TMPDIR|LANG|LC_ALL)$/iu.test(key)))
  for (const script of checked) {
    const entry = path.join(script.retain ? runtime : scratch, path.basename(script.path))
    fs.writeFileSync(entry, script.bytes, { flag: 'wx' })
    const commands = script.path.endsWith('.mjs')
      ? [[process.execPath]]
      : (process.platform === 'win32' ? [['py', '-3', '-I', '-B'], ['python', '-I', '-B']] : [['python3', '-I', '-B'], ['python', '-I', '-B']])
    for (const [command, ...args] of commands) {
      const result = spawnSync(command, [...args, entry, '--airules-install'], {
        cwd: next,
        input: context,
        env,
        encoding: 'utf8',
        timeout: 120000,
        maxBuffer: 1024 * 1024,
      })
      if (result.error && (result.error as NodeJS.ErrnoException).code === 'ENOENT' && command !== commands.at(-1)![0])
        continue
      if (result.error || result.status !== 0)
        throw new Error(`Required script failed: ${script.path}\n${result.error?.message || result.stderr || result.stdout || result.signal || result.status}`)
      break
    }
  }
}
