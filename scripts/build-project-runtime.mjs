// One self-contained Node module for retained project scripts. The npm package
// carries the bundle. Source-mode tests use the same build without writing dist.
import fs from 'node:fs'
import { fileURLToPath } from 'node:url'
import { buildSync } from 'esbuild'

const result = buildSync({
  absWorkingDir: fileURLToPath(new URL('../', import.meta.url)),
  entryPoints: ['scripts/project-runtime.ts'],
  platform: 'node',
  format: 'esm',
  target: 'node18',
  bundle: true,
  minify: true,
  write: false,
  banner: { js: 'import { createRequire as runtimeRequire } from "node:module"; const require = runtimeRequire(import.meta.url);' },
})
const bytes = result.outputFiles[0].contents
if (process.argv.includes('--stdout'))
  process.stdout.write(bytes)
else
  fs.writeFileSync(new URL('../dist/scripts/project-runtime.mjs', import.meta.url), bytes)
