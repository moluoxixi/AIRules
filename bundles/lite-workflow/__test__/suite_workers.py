"""Run independent temporary-project cases concurrently under the same outer deadline."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import ExitStack
from io import StringIO
import json
from multiprocessing import get_context
import os
import sys
import time
import unittest


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def partition(directory, filename, part):
    """Rediscover a disjoint half, retaining the module's load_tests and class fixtures."""
    if filename not in ("test_lifecycle.py", "test_atlas.py") or part not in (0, 1):
        raise ValueError("Unexpected regression partition")
    full = unittest.TestLoader().discover(directory, pattern=filename)
    names = sorted(test.id() for test in cases(full))
    if len(names) < 2 or len(names) != len(set(names)):
        raise ValueError("Missing or duplicate test identities")
    selected = names[part::2]
    loader = unittest.TestLoader()
    loader.testNamePatterns = selected
    result = loader.discover(directory, pattern=filename)
    if sorted(test.id() for test in cases(result)) != selected:
        raise ValueError("Regression partition changed test identities")
    return result


seeds = None


def init_worker(index, fixtures):
    global cursor, seeds
    cursor = index
    seeds = fixtures


class ClaimedCases(unittest.TestSuite):
    """A worker keeps its class fixtures alive while claiming the next free case."""
    _cleanup = False

    def __iter__(self):
        while True:
            with cursor.get_lock():
                index = cursor.value
                if index >= len(self._tests):
                    return
                cursor.value += 1
            yield self._tests[index]


class RecordedResult(unittest.TextTestResult):
    def startTest(self, test):
        self.started.append(test.id())
        self.begin = time.perf_counter()
        if test.id().startswith("test_reader."):
            self.stream.writeln("RF_TEST_START " + json.dumps(test.id()))
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        if test.id().startswith("test_reader."):
            seconds = round(time.perf_counter() - self.begin, 6)
            self.stream.writeln("RF_TEST_TIMING " + json.dumps({"id": test.id(), "seconds": seconds}))
            print(f"RF_READER_TEST {test.id()} seconds={seconds:.6f}", flush=True)

    def startTestRun(self):
        self.started = []
        super().startTestRun()


def run_batch(names):
    suite = ClaimedCases(cases(unittest.defaultTestLoader.loadTestsFromNames(names)))
    stream = StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=RecordedResult).run(suite)
    if result.testsRun != len(result.started):
        raise RuntimeError("Worker count mismatch:\n" + stream.getvalue())
    # Never return test instances, open files, mocks or exception frames across
    # processes. Keep the actual result, including failures of individual subtests.
    details = {field: [(getattr(test, "test_case", test).id(), reason)
                       for test, reason in getattr(result, field)]
               for field in ("failures", "errors", "skipped", "expectedFailures")}
    return stream.getvalue(), result.started, details, [t.id() for t in result.unexpectedSuccesses]


class ProjectSuite(unittest.TestSuite):
    def __init__(self, tests, workers, first=()):
        super().__init__(tests)
        self.workers = workers
        self.first = {method.__name__ for method in first}

    def run(self, result, debug=False):
        # IDE selection and single-case debugging keep the ordinary runner.
        if debug or result.failfast or not isinstance(result, unittest.TextTestResult):
            return super().run(result, debug)
        entries = list(cases(self))
        by_id = {test.id(): test for test in entries}
        if len(entries) != len(by_id):
            raise ValueError("Duplicate test identities")
        ids = list(by_id)
        # Start long scenarios while other workers can pick up small cases.
        # Only order changes. The same identities must all report back once.
        ids.sort(key=lambda name: name.rsplit(".", 1)[-1] not in self.first)
        remaining = set(ids)
        # Spawn even on POSIX: the wrapper may already have a watchdog thread.
        # Each process owns its own class fixtures and temporary directories.
        ctx = get_context("spawn")
        index = ctx.Value("i", 0)
        with ExitStack() as stack:
            fixtures = None
            if ids and all(name.startswith(("test_lifecycle.LifecycleTest.", "test_archive.ArchiveTest."))
                           for name in ids):
                # Share only serialized snapshots of the named, deterministic
                # prerequisites. All test commands still run in separate roots.
                manager = stack.enter_context(ctx.Manager())
                fixtures = manager.dict()
            pool = stack.enter_context(ProcessPoolExecutor(
                max_workers=self.workers, mp_context=ctx, initializer=init_worker, initargs=(index, fixtures)))
            for future in as_completed([pool.submit(run_batch, ids) for _ in range(self.workers)]):
                output, started, details, unexpected = future.result()
                for name in started:
                    if name not in remaining:
                        raise RuntimeError("Duplicate or unexpected test: " + name)
                    remaining.remove(name)
                result.stream.write(output)
                result.stream.flush()
                result.testsRun += len(started)
                for field, issues in details.items():
                    # Class/module fixtures have no individual case ID. Preserve
                    # the real diagnostic instead of masking it with a KeyError.
                    if any(name not in by_id for name, _ in issues):
                        raise RuntimeError("Worker fixture failed:\n" + output)
                    getattr(result, field).extend((by_id[name], reason) for name, reason in issues)
                result.unexpectedSuccesses.extend(by_id[name] for name in unexpected)
        if remaining:
            raise RuntimeError("Workers omitted tests: " + repr(sorted(remaining)))
        return result


def isolated(tests, module, *, first=()):
    if module == "__main__" or not sys.executable:
        return tests
    # On Windows durable replacements and per-file inspection dominate these
    # fixtures. Bound concurrency without omitting writes, fsync or assertions.
    limits = {"test_lifecycle": (4, 10), "test_archive": (3, 6), "test_atlas": (3, 6), "test_recovery": (2, 4),
              "test_project": (2, 3), "test_feature_scan": (2, 3), "test_reader": (2, 2),
              "browser_atlas": (2, 2)}
    posix, windows = limits[module.rsplit(".", 1)[-1]]
    workers = windows if os.name == "nt" else posix
    if workers <= 1 or tests.countTestCases() <= workers:
        return tests
    return ProjectSuite(tests, workers, first)


if __name__ == "__main__":
    suite = partition(os.path.dirname(os.path.abspath(__file__)), sys.argv[1], int(sys.argv[2]))
    sys.exit(0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1)
