"""Portable safeguards for the Windows-only acceptance harness.

These tests do NOT prove Windows shutdown. They prevent false acceptance on
other OSes and verify the process identity/exit decision logic independently.
Run: python bundles/trellis/__test__/dashboard-console-acceptance.test.py
"""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("dashboard-console-acceptance.py")
SPEC = importlib.util.spec_from_file_location("console_acceptance", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FakeWindows:
    """Process ids can be reused; process handles refer to one lifetime."""

    def __init__(self):
        self.entries = []
        self.identities = {10: "root"}
        self.lifetimes = {"root": (100, 200)}
        self.running = set()
        self.closed = []
        self.k = self

    def open(self, pid):
        return self.identities.get(pid)

    def times(self, handle):
        return self.lifetimes[handle]

    def alive(self, handle):
        return handle in self.running

    def processes(self):
        return list(self.entries)

    def CloseHandle(self, handle):
        self.closed.append(handle)

    def add(self, pid, parent, created, exited=0):
        handle = "%d:%d" % (pid, created)
        self.identities[pid] = handle
        self.lifetimes[handle] = (created, exited)
        if not exited:
            self.running.add(handle)
        self.entries.append({"pid": pid, "parentPid": parent, "name": "fixture"})


class ConsoleAcceptanceSafeguards(unittest.TestCase):
    def test_all_four_conditions_are_required(self):
        good = MODULE.exit_checks(True, [], [], {"passed": True})
        self.assertTrue(all(good.values()))
        for state in (
            (False, [], [], {"passed": True}),
            (True, [{"pid": 2}], [], {"passed": True}),
            (True, [], [{"pid": 2, "port": 3780}], {"passed": True}),
            (True, [], [], {"passed": False}),
        ):
            with self.subTest(state=state):
                self.assertFalse(all(MODULE.exit_checks(*state).values()))

    def test_parent_exit_does_not_hide_a_known_lifetime_descendant(self):
        api = FakeWindows()
        api.add(20, 10, 150, 180)
        api.add(30, 20, 170)
        tree = MODULE.ProcessTree(api, 10)
        tree.scan()
        self.assertEqual({entry["pid"] for entry in tree.items}, {10, 20, 30})

    def test_reused_parent_pid_does_not_adopt_an_unrelated_process(self):
        api = FakeWindows()
        api.add(20, 10, 201)  # Original pid 10 had already exited at 200.
        tree = MODULE.ProcessTree(api, 10)
        tree.scan()
        self.assertEqual([entry["pid"] for entry in tree.items], [10])
        self.assertIn("20:201", api.closed)

    def test_process_from_before_root_creation_is_not_a_descendant(self):
        api = FakeWindows()
        api.add(20, 10, 99)
        tree = MODULE.ProcessTree(api, 10)
        tree.scan()
        self.assertEqual([entry["pid"] for entry in tree.items], [10])

    def test_live_parent_undefined_exit_time_is_not_used_as_a_bound(self):
        api = FakeWindows()
        api.lifetimes["root"] = (100, 123)  # lpExitTime is undefined while alive.
        api.running.add("root")
        api.add(20, 10, 150)
        tree = MODULE.ProcessTree(api, 10)
        tree.scan()
        self.assertEqual({entry["pid"] for entry in tree.items}, {10, 20})

    @unittest.skipIf(sys.platform == "win32", "This guard specifically checks unsupported hosts")
    def test_unsupported_platform_overwrites_stale_pass_and_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "receipt.json"
            output.write_text('{"result":"PASS"}', encoding="utf-8")
            result = subprocess.run([
                sys.executable, str(SCRIPT), "--project", directory,
                "--launcher", str(Path(directory) / "does-not-exist.mjs"),
                "--output", str(output),
            ], capture_output=True, text=True, timeout=10)
            receipt = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result.returncode, 2)
            self.assertEqual(receipt["result"], "BLOCKED")
            self.assertFalse(receipt["nativeWindows"])
            self.assertFalse(receipt["forcedCleanup"])
            self.assertEqual(receipt["checks"], {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
