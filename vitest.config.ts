import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    exclude: [
      '**/node_modules/**',
      '**/.pnpm-store/**',
      '**/.qoder/**',
      '**/.airules/**',
      '**/dist/**',
      'bundles/*/packages/**',
      '.skill-references/**',
      'bundles/*/.sync/**',
      'vendor/**',
      '.cache-git/**',
    ],
    coverage: {
      provider: 'v8',
      reporter: ['text', 'lcov'],
      include: [
        'bundles/*/runtime/**/*.ts',
        'scripts/lib/**/*.ts',
      ],
      exclude: [
        '**/__test__/**',
        // This entrypoint executes in a supervised child process, outside the parent V8 coverage isolate.
        '**/host-process-worker.ts',
        'vitest.config.ts',
        'eslint.config.ts',
      ],
      thresholds: {
        statements: 80,
        branches: 80,
        functions: 80,
        lines: 80,
      },
    },
  },
})
