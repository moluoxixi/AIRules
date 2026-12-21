import { it } from 'vitest'
import { registerProjectRegression, regressionName, regressionTimeout, runRegression } from './role-regressions.js'

// Keep each durable-write suite under its original 60-second deadline.
registerProjectRegression('test_lifecycle.py')
it.concurrent.each(['test_archive.py', 'test_lw_dispatch.py', 'test_solutions.py'])(regressionName, runRegression, regressionTimeout)
// Keep the Git-heavy feature scan apart from the multi-process archive suite.
it.sequential.each(['test_feature_scan.py'])(regressionName, runRegression, regressionTimeout)
it.concurrent.each(['test_project.py', 'test_recovery.py'])(regressionName, runRegression, regressionTimeout)
