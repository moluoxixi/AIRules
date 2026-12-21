import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { parseDocument } from 'yaml'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'

interface RoleManifest {
  canonical_root: string
  extends_roles?: string[]
  provides: { capabilities: string[] }
  installation: {
    assets: { mcp: string, packages: string, skills: string }
    hosts: string | string[]
    packages: Array<{
      name: string
      path: string
      install?: { kind: string, version?: string }
    }>
    distribution: {
      bootstrap_manifest: string
      full_role_path_required: boolean
      npm_embedded_source: boolean
    }
    entrypoints: {
      initialize_project_script: string
      initialize_project_skill: string
    }
    role_vendor: {
      name: string
      source: string
      revision?: string
      setup?: unknown[]
      projections: unknown[]
    }
  }
  role_id: string
  role_version: string
}

const roleRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const mattSkillsSource = 'https://github.com/mattpocock/skills.git'
const mattSkillsRevision = '8b78b531ab965735c5dc74f6f7a219e1e37326df'
const anthropicSkillsSource = 'https://github.com/anthropics/skills.git'
const anthropicSkillsRevision = '3b3fad96af16a10759d930941b4520ba0c40edae'

const publishedPackageVersion = '0.6.23'
const publishedRepository = 'https://github.com/moluoxixi/AIRules'

const migratedRuntimePaths = [
  'packages/core',
  'packages/cli',
]

function sortPaths(paths: string[]): string[] {
  return paths.sort((left, right) => left < right ? -1 : left > right ? 1 : 0)
}

function resolveRolePath(relativePath: string): string {
  return path.join(roleRoot, ...relativePath.split('/'))
}

function collectFiles(relativeRoot: string): string[] {
  const files: string[] = []

  function visit(relativePath: string): void {
    const segments = relativePath.split('/')
    if (relativePath === '.sync' || relativePath.startsWith('.sync/') || segments.includes('node_modules'))
      return
    const absolutePath = resolveRolePath(relativePath)
    const stats = fs.lstatSync(absolutePath)

    if (stats.isSymbolicLink()) {
      throw new Error(`Selected Moluoxixi path must not be a symbolic link: ${relativePath}`)
    }
    if (stats.isFile()) {
      files.push(relativePath)
      return
    }
    if (!stats.isDirectory()) {
      throw new Error(`Unsupported selected Moluoxixi entry: ${relativePath}`)
    }

    for (const name of sortPaths(fs.readdirSync(absolutePath))) {
      visit(path.posix.join(relativePath, name))
    }
  }

  visit(relativeRoot)
  return files
}

function readRoleManifest(): RoleManifest {
  const document = parseDocument(
    fs.readFileSync(path.join(roleRoot, 'role.yaml'), 'utf8'),
    { merge: false, prettyErrors: true, strict: true, uniqueKeys: true },
  )
  if (document.errors.length > 0) {
    throw new Error(document.errors.map(error => error.message).join('; '))
  }
  return document.toJS({ maxAliasCount: 0 }) as RoleManifest
}

describe('moluoxixi finalized role assets', () => {
  it('keeps the role root limited to finalized distribution assets', () => {
    const distributedEntries = fs.readdirSync(roleRoot).filter(name => !['.sync', 'node_modules', 'pnpm-lock.yaml'].includes(name))
    expect(sortPaths(distributedEntries)).toEqual(sortPaths([
      '.gitignore',
      'README.md',
      '__test__',
      'mcp',
      'package.json',
      'packages',
      'pnpm-workspace.yaml',
      'registry',
      'role.yaml',
      'skills',
    ]))

    const distributedSkills = fs.readdirSync(resolveRolePath('skills'), { withFileTypes: true })
    expect(distributedSkills.every(entry => entry.isDirectory())).toBe(true)
    expect(distributedSkills.map(entry => entry.name)).toEqual(['init-project'])
    expect(collectFiles('skills/init-project').filter(file => path.posix.basename(file) === 'SKILL.md')).toEqual([
      'skills/init-project/SKILL.md',
    ])

    expect(fs.readFileSync(resolveRolePath('.gitignore'), 'utf8')).toContain('.sync/')
    expect(fs.existsSync(resolveRolePath('overlays'))).toBe(false)
  })

  it('keeps native templates and skill references out of automatic host discovery', () => {
    const root = 'packages/cli/src/templates'
    const meta = `${root}/common/bundled-skills/moluoxixi-meta`
    const reference = 'references/platform-files/agent-files.md'
    expect(collectFiles(root).filter(file => /^(?:agents|claude)\.md$/i.test(path.posix.basename(file)))).toEqual([])
    expect(fs.readFileSync(resolveRolePath(`${root}/markdown/index.ts`), 'utf8')).toContain('readLocalTemplate("AGENTS.md.tmpl")')
    expect(fs.statSync(resolveRolePath(`${root}/markdown/AGENTS.md.tmpl`)).isFile()).toBe(true)
    expect(fs.readFileSync(resolveRolePath(`${meta}/SKILL.md`), 'utf8')).toContain(reference)
    expect(fs.statSync(resolveRolePath(`${meta}/${reference}`)).isFile()).toBe(true)
  })

  it('keeps the AIRules extension separate from synchronized package assets', () => {
    expect(fs.existsSync(resolveRolePath('skills/init-project/assets/project-extension'))).toBe(true)
    expect(fs.existsSync(resolveRolePath('skills/init-project/references/asset-layout.md'))).toBe(true)
    expect(fs.existsSync(resolveRolePath('skills/init-project/assets/runtime'))).toBe(false)
    expect(fs.existsSync(resolveRolePath('skills/init-project/assets/project'))).toBe(false)
    expect(fs.existsSync(resolveRolePath('references'))).toBe(false)
  })

  it.each([
    '.git',
    '.github',
    '.husky',
    '.moluoxixi',
    '.agents/skills/contribute',
    '.claude/commands/moluoxixi/create-manifest.md',
    '.claude/commands/moluoxixi/improve-ut.md',
    '.claude/commands/moluoxixi/publish-skill.md',
    '.claude/skills/contribute',
    '.claude/skills/gitnexus',
    '.codex/skills/create-manifest',
    '.cursor/commands/moluoxixi-create-manifest.md',
    '.cursor/commands/moluoxixi-publish-skill.md',
    '.opencode/package-lock.json',
    'apps',
    'assets',
    'docs',
    'docs-site',
    'drafts',
    'examples',
    'marketplace',
  ])('does not distribute repository-only path %s', (relativePath) => {
    expect(fs.existsSync(resolveRolePath(relativePath))).toBe(false)
  })

  it('maps native assets and distributes the self-contained initializer', async () => {
    const manifest = readRoleManifest()
    expect(manifest).toMatchObject({
      provides: { capabilities: ['common', 'coding', 'productivity', 'frontend'] },
      installation: {
        assets: {
          mcp: 'mcp',
          packages: 'packages',
          skills: 'skills',
        },
        distribution: {
          bootstrap_manifest: 'role.yaml',
          full_role_path_required: true,
          npm_embedded_source: false,
        },
        entrypoints: {
          initialize_project_script: 'skills/init-project/scripts/run-role-cli.mjs',
          initialize_project_skill: 'init-project',
        },
      },
      canonical_root: 'bundles/moluoxixi',
      role_id: 'moluoxixi',
      role_version: '0.5.1',
    })
    expect(fs.statSync(resolveRolePath(manifest.installation.assets.skills)).isDirectory()).toBe(true)
    expect(fs.statSync(resolveRolePath(manifest.installation.assets.mcp)).isDirectory()).toBe(true)
    expect(fs.statSync(resolveRolePath(manifest.installation.assets.packages)).isDirectory()).toBe(true)
    expect(fs.statSync(resolveRolePath(manifest.installation.entrypoints.initialize_project_script)).isFile()).toBe(true)
    expect(fs.existsSync(resolveRolePath('skills/init-project/scripts/migrations/manifests'))).toBe(false)

    expect(manifest.extends_roles).toEqual([])
    expect(manifest.installation.hosts).toBe('all')
    expect(manifest.installation.packages).toEqual([
      {
        name: '@moluoxixi/airules-moluoxixi-core',
        path: 'packages/core',
      },
      {
        name: '@moluoxixi/airules-moluoxixi-cli',
        path: 'packages/cli',
      },
    ])
    expect(manifest.installation.role_vendor).toEqual({
      name: 'moluoxixi',
      source: 'https://github.com/moluoxixi/AIRules.git',
      projections: [
        { kind: 'role-assets', source_dir: 'bundles/moluoxixi' },
      ],
    })
    const loaded = await loadVendorManifest(resolveRolePath('role.yaml'))
    expect(Object.keys(loaded.vendors)).toEqual(['moluoxixi', 'hindsight-memory', 'mattpocock', 'anthropic-skills'])
    expect(loaded.vendors.moluoxixi?.setup).toBeUndefined()
    expect(loaded.vendors.moluoxixi?.links).toEqual([
      { kind: 'role-assets-dir', source: 'bundles/moluoxixi', target: 'vendor' },
      { kind: 'namespace-dir', source: 'capabilities/common/skills', target: 'vendor/skills/common' },
      { kind: 'mcp-file', source: 'capabilities/common/mcps.json', target: 'vendor/mcps/common/mcp.json' },
      { kind: 'mcp-file', source: 'capabilities/coding/mcps.json', target: 'vendor/mcps/code/mcp.json' },
      { kind: 'mcp-file', source: 'capabilities/frontend/mcps.json', target: 'vendor/mcps/frontend/mcp.json' },
    ])
    expect(loaded.vendors.mattpocock).toMatchObject({
      repo: mattSkillsSource,
      revision: mattSkillsRevision,
      links: [
        {
          kind: 'namespace-dir',
          source: 'skills/productivity',
          target: 'vendor/skills/productivity',
        },
      ],
    })
    expect(loaded.vendors['anthropic-skills']).toMatchObject({
      repo: anthropicSkillsSource,
      revision: anthropicSkillsRevision,
      links: [
        {
          kind: 'skill',
          source: 'skills/frontend-design',
          target: 'vendor/skills/frontend-design',
        },
      ],
    })
    expect(loaded.vendors['hindsight-memory']).toMatchObject({
      repo: 'https://github.com/vectorize-io/hindsight.git',
      revision: '9269b88417ed263e5a8350f2e416ca2b322756b1',
      links: [
        { kind: 'skill', source: 'skills/hindsight-docs', target: 'vendor/skills/hindsight-docs' },
      ],
    })
    expect(JSON.parse(fs.readFileSync(resolveRolePath('mcp/mcp.json'), 'utf8'))).toEqual({
      mcpServers: {},
    })
    const runtimeFiles = migratedRuntimePaths.flatMap(collectFiles)
    expect(runtimeFiles.length).toBeGreaterThan(0)
    expect(fs.statSync(resolveRolePath('packages/cli/bin/moluoxixi.js')).isFile()).toBe(true)
  })

  it('keeps complete role-local packages public, collision-resistant, and publication-capable', () => {
    const workspace = JSON.parse(fs.readFileSync(resolveRolePath('package.json'), 'utf8'))
    const core = JSON.parse(fs.readFileSync(resolveRolePath('packages/core/package.json'), 'utf8'))
    const cli = JSON.parse(fs.readFileSync(resolveRolePath('packages/cli/package.json'), 'utf8'))

    expect(workspace).toMatchObject({
      name: '@moluoxixi/airules-moluoxixi-role',
      private: true,
      workspaces: ['packages/*'],
    })
    expect(fs.readFileSync(resolveRolePath('pnpm-workspace.yaml'), 'utf8')).toContain('- \'packages/*\'')
    expect(core).toMatchObject({
      name: '@moluoxixi/airules-moluoxixi-core',
      version: publishedPackageVersion,
      exports: {
        './task': expect.any(Object),
        './testing': expect.any(Object),
      },
      publishConfig: {
        access: 'public',
        provenance: true,
      },
      repository: {
        type: 'git',
        url: publishedRepository,
      },
      scripts: {
        'build': expect.any(String),
        'lint:publish': expect.any(String),
        'test': expect.any(String),
        'test:publish': expect.any(String),
        'typecheck': expect.any(String),
        'prepublishOnly': expect.stringContaining('test:publish'),
      },
    })
    expect(core).not.toHaveProperty('private')
    expect(cli).toMatchObject({
      name: '@moluoxixi/airules-moluoxixi-cli',
      version: publishedPackageVersion,
      bin: {
        moluoxixi: './bin/moluoxixi.js',
        ml: './bin/moluoxixi.js',
      },
      dependencies: {
        '@moluoxixi/airules-moluoxixi-core': 'workspace:*',
      },
      publishConfig: {
        access: 'public',
        provenance: true,
      },
      repository: {
        type: 'git',
        url: publishedRepository,
      },
      scripts: {
        'build': expect.any(String),
        'lint:publish': expect.any(String),
        'test': expect.any(String),
        'test:publish': expect.any(String),
        'typecheck': expect.any(String),
        'prepublishOnly': expect.stringContaining('test:publish'),
      },
    })
    expect(cli).not.toHaveProperty('private')
    expect(cli.bin).not.toHaveProperty('tl')
    expect(cli.files).toEqual(['dist', 'bin', 'README.md', 'LICENSE'])
    expect(workspace).toMatchObject({
      packageManager: 'pnpm@10.32.1',
      scripts: {
        'build': expect.any(String),
        'lint:publish': expect.any(String),
        'release': expect.any(String),
        'release:check': expect.any(String),
        'release:plan': expect.any(String),
        'publish:dry-run': expect.any(String),
        'test': expect.any(String),
        'test:publish': expect.any(String),
        'typecheck': expect.any(String),
        'verify:publish': expect.any(String),
        'verify:published': 'node packages/cli/scripts/release-preflight.js verify-npm --package all',
      },
    })
    expect(workspace.scripts).not.toHaveProperty('verify:identity')
    expect(workspace).not.toHaveProperty('publishConfig')
    expect(collectFiles('packages/core').length).toBeGreaterThan(0)
    expect(collectFiles('packages/cli').length).toBeGreaterThan(0)
    expect(fs.existsSync(resolveRolePath('skills/init-project/assets/project-extension'))).toBe(true)
    expect(fs.existsSync(resolveRolePath('packages/cli/src/templates/moluoxixi/knowledge'))).toBe(false)
    expect(fs.existsSync(resolveRolePath('packages/cli/src/templates/common/bundled-skills/moluoxixi-knowledge'))).toBe(false)
    expect(fs.existsSync(resolveRolePath('packages/cli/src/templates/moluoxixi/scripts/common/knowledge.py'))).toBe(false)
  })

  it('uses Moluoxixi project and channel state roots in the executable runtime', () => {
    const runtimeFiles = [
      'packages/cli/src/commands/channel/agent-loader.ts',
      'packages/cli/src/commands/channel/context-trust.ts',
      'packages/cli/src/commands/channel/store/paths.ts',
      'packages/core/src/channel/internal/store/paths.ts',
    ]
    for (const relativePath of runtimeFiles) {
      const content = fs.readFileSync(resolveRolePath(relativePath), 'utf8')
      expect(content).toContain('.moluoxixi')
    }
  })
})

it('documents the moluoxixi workflow and its project boundaries', () => {
  const guide = fs.readFileSync(path.join(roleRoot, '../../README.md'), 'utf8')
  expect(guide).toContain('请使用 init-project 初始化当前项目的 Moluoxixi 工作流')
  expect(guide).toContain('`moluoxixi-research`')
  expect(guide).toContain('`moluoxixi-implement`')
  expect(guide).toContain('`moluoxixi-check`')
  expect(guide).toContain('`relations.json` 是机器关系的唯一事实源')
  for (const name of ['README.md', 'README-en.md']) {
    const readme = fs.readFileSync(path.join(roleRoot, '../..', name), 'utf8')
    expect(readme).toContain('`.airules/moluoxixi.packages/`')
    expect(readme).toContain('`.airules/moluoxixi/runtime/`')
  }
  const manifest = JSON.parse(fs.readFileSync(path.join(roleRoot, '../../package.json'), 'utf8'))
  expect(manifest.scripts).not.toHaveProperty('verify:moluoxixi-identity')
})
