import { it } from 'vitest'
import { regressionName, regressionTimeout, runRegression } from './role-regressions.js'

// Keep each durable-write suite under its original 60-second deadline.
// The lifecycle and archive cases together cover the original 110 scenarios.
// Run the Git-heavy feature scan away from the Windows Reader and Atlas suites.
it.sequential.each(['test_lifecycle.py', 'test_archive.py', 'test_lw_dispatch.py', 'test_solutions.py', 'test_feature_scan.py'])(regressionName, runRegression, regressionTimeout)
const projects = process.platform === 'win32' ? it.sequential : it.concurrent
projects.each(['test_project.py', 'test_recovery.py'])(regressionName, runRegression, regressionTimeout)
