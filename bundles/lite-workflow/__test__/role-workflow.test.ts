import { it } from 'vitest'
import { regressionName, regressionTimeout, runRegression } from './role-regressions.js'

it.concurrent.each(['test_archive.py', 'test_lw_dispatch.py', 'test_solutions.py', 'test_verification.py'])(regressionName, runRegression, regressionTimeout)
// Keep the Git-heavy feature scan apart from the multi-process archive suite.
it.sequential.each(['test_feature_scan.py'])(regressionName, runRegression, regressionTimeout)
it.concurrent.each(['test_project.py', 'test_recovery.py'])(regressionName, runRegression, regressionTimeout)
