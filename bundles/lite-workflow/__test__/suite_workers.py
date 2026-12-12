"""Run independent temporary-project cases concurrently under the same outer deadline."""
from concurrent.futures import ProcessPoolExecutor
from io import StringIO
from multiprocessing import get_context
import os
import sys
import unittest


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


class RecordedResult(unittest.TextTestResult):
    def startTest(self, test):
        self.started.append(test.id())
        super().startTest(test)

    def startTestRun(self):
        self.started = []
        super().startTestRun()


def run_batch(names):
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    stream = StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=RecordedResult).run(suite)
    if result.started != names or result.testsRun != len(names):
        raise RuntimeError("Worker did not execute the requested cases exactly once:\n" + stream.getvalue())
    # Never return test instances, open files, mocks or exception frames across
    # processes. Keep the actual result, including failures of individual subtests.
    details = {field: [(getattr(test, "test_case", test).id(), reason)
                       for test, reason in getattr(result, field)]
               for field in ("failures", "errors", "skipped", "expectedFailures")}
    return stream.getvalue(), result.started, details, [t.id() for t in result.unexpectedSuccesses]


class ProjectSuite(unittest.TestSuite):
    def __init__(self, tests, workers):
        super().__init__(tests)
        self.workers = workers

    def run(self, result, debug=False):
        # IDE selection and single-case debugging keep the ordinary runner.
        if debug or result.failfast or not isinstance(result, unittest.TextTestResult):
            return super().run(result, debug)
        entries = list(cases(self))
        by_id = {test.id(): test for test in entries}
        if len(entries) != len(by_id):
            raise ValueError("Duplicate test identities")
        ids = list(by_id)
        groups = [ids[i::self.workers] for i in range(self.workers)]
        # Spawn even on POSIX: the wrapper may already have a watchdog thread.
        # Each process owns its own class fixtures and temporary directories.
        with ProcessPoolExecutor(max_workers=self.workers, mp_context=get_context("spawn")) as pool:
            for group, (output, started, details, unexpected) in zip(groups, pool.map(run_batch, groups)):
                if group != started:
                    raise RuntimeError("Worker reported different tests")
                result.stream.write(output)
                result.stream.flush()
                result.testsRun += len(started)
                for field, issues in details.items():
                    getattr(result, field).extend((by_id[name], reason) for name, reason in issues)
                result.unexpectedSuccesses.extend(by_id[name] for name in unexpected)
        return result


def isolated(tests, module):
    if module == "__main__" or not sys.executable:
        return tests
    # On Windows durable replacements and per-file inspection dominate these
    # fixtures. Bound concurrency without omitting writes, fsync or assertions.
    limits = {"test_lifecycle": (4, 10), "test_atlas": (3, 6), "test_recovery": (1, 4),
              "test_project": (2, 3), "test_feature_scan": (2, 3)}
    posix, windows = limits[module.rsplit(".", 1)[-1]]
    workers = windows if os.name == "nt" else posix
    if workers <= 1 or tests.countTestCases() <= workers:
        return tests
    return ProjectSuite(tests, workers)
