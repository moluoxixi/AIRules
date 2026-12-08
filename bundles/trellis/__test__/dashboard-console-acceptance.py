#!/usr/bin/env python3
"""Test a projected dashboard with a real, isolated Windows CTRL_C_EVENT.

Python 3.9+; no pip packages. This does not emulate Ctrl+C with taskkill,
TerminateProcess, CTRL_BREAK_EVENT, or bytes written to stdin. It deliberately
retains the ordinary launcher -> npm.cmd -> dashboard process chain.

Example (after creating/projecting a disposable fixture):
  python bundles/trellis/__test__/dashboard-console-acceptance.py \
    --project "C:\\Temp\\project 中文" \
    --launcher "C:\\Temp\\project 中文\\.trellis\\scripts\\airules-dashboard.mjs" \
    --port 3780 --output "C:\\Temp\\evidence\\console.json"

The receipt is written BEFORE any emergency cleanup. A failure remains a
failure after cleanup. Linux/WSL returns BLOCKED (exit 2), never PASS.
Process polling proves exit for the root, observed descendants, and the
observed listener owner; it is not a Windows kernel process-creation audit.
"""

import argparse
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request


def write_receipt(path, receipt):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def exclusive_bind(port):
    """A successful connect refusal alone does not demonstrate port reuse."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind(("127.0.0.1", port))
            probe.listen(1)
        return {"passed": True, "address": "127.0.0.1", "port": port}
    except OSError as exc:
        return {"passed": False, "error": str(exc)}


def exit_checks(root_exited, living, listeners, bind):
    return {
        "launcherExited": bool(root_exited),
        "observedDescendantsExited": not living,
        "noIpv4OrIpv6Listener": not listeners,
        "exclusiveIpv4Rebind": bool(bind["passed"]),
    }


class Windows:
    """Small, explicitly typed Win32 surface; imported safely on other OSes."""

    def __init__(self):
        from ctypes import wintypes as w

        self.w = w
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.ip = ctypes.WinDLL("iphlpapi", use_last_error=True)

        class ProcessEntry(ctypes.Structure):
            _fields_ = [
                ("dwSize", w.DWORD), ("cntUsage", w.DWORD),
                ("pid", w.DWORD), ("heap", ctypes.c_size_t),
                ("module", w.DWORD), ("threads", w.DWORD),
                ("parent", w.DWORD), ("priority", w.LONG),
                ("flags", w.DWORD), ("name", w.WCHAR * 260),
            ]

        class Tcp4(ctypes.Structure):
            _fields_ = [(key, w.DWORD) for key in (
                "state", "address", "port", "remote", "remote_port", "pid")]

        class Tcp6(ctypes.Structure):
            _fields_ = [
                ("address", ctypes.c_ubyte * 16), ("scope", w.DWORD),
                ("port", w.DWORD), ("remote", ctypes.c_ubyte * 16),
                ("remote_scope", w.DWORD), ("remote_port", w.DWORD),
                ("state", w.DWORD), ("pid", w.DWORD),
            ]

        self.ProcessEntry, self.Tcp4, self.Tcp6 = ProcessEntry, Tcp4, Tcp6
        signatures = {
            "CreateToolhelp32Snapshot": ([w.DWORD, w.DWORD], w.HANDLE),
            "Process32FirstW": ([w.HANDLE, ctypes.POINTER(ProcessEntry)], w.BOOL),
            "Process32NextW": ([w.HANDLE, ctypes.POINTER(ProcessEntry)], w.BOOL),
            "OpenProcess": ([w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            "CloseHandle": ([w.HANDLE], w.BOOL),
            "WaitForSingleObject": ([w.HANDLE, w.DWORD], w.DWORD),
            "TerminateProcess": ([w.HANDLE, w.UINT], w.BOOL),
            "GetProcessTimes": ([w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4, w.BOOL),
            "GetExitCodeProcess": ([w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL),
            "FreeConsole": ([], w.BOOL),
            "AttachConsole": ([w.DWORD], w.BOOL),
            "SetConsoleCtrlHandler": ([ctypes.c_void_p, w.BOOL], w.BOOL),
            "GenerateConsoleCtrlEvent": ([w.DWORD, w.DWORD], w.BOOL),
        }
        for name, (arguments, result) in signatures.items():
            fn = getattr(self.k, name)
            fn.argtypes, fn.restype = arguments, result
        self.ip.GetExtendedTcpTable.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(w.DWORD), w.BOOL, w.ULONG,
            ctypes.c_int, w.ULONG,
        ]
        self.ip.GetExtendedTcpTable.restype = w.DWORD

    @staticmethod
    def check(ok):
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    def processes(self):
        handle = self.k.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        result = []
        try:
            entry = self.ProcessEntry()
            entry.dwSize = ctypes.sizeof(entry)
            ok = self.k.Process32FirstW(handle, ctypes.byref(entry))
            while ok:
                result.append({"pid": entry.pid, "parentPid": entry.parent, "name": entry.name})
                ok = self.k.Process32NextW(handle, ctypes.byref(entry))
            if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.k.CloseHandle(handle)
        return result

    def open(self, pid):
        # Keep the exact process handle through the test, including cleanup.
        # This protects against PID reuse and lets us observe exited orphans.
        # Observation must not request PROCESS_TERMINATE: Windows can deny
        # that privilege for a console host even when querying is allowed.
        handle = self.k.OpenProcess(0x100000 | 0x1000, False, pid)
        if not handle:
            if ctypes.get_last_error() == 87:  # Already exited before OpenProcess.
                return None
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def terminate_owned(self, item):
        # Elevate access only for emergency cleanup, after verifying identity
        # on a fresh handle; never terminate a reused PID.
        handle = self.k.OpenProcess(0x0001 | 0x1000 | 0x100000, False, item["pid"])
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if self.times(handle)[0] != item["createdFiletime"]:
                raise RuntimeError("PID identity changed before cleanup")
            self.check(self.k.TerminateProcess(handle, 1))
        finally:
            self.k.CloseHandle(handle)

    def times(self, handle):
        values = [self.w.FILETIME() for _ in range(4)]
        self.check(self.k.GetProcessTimes(handle, *(ctypes.byref(v) for v in values)))
        return tuple((v.dwHighDateTime << 32) | v.dwLowDateTime for v in values[:2])

    def alive(self, handle):
        result = self.k.WaitForSingleObject(handle, 0)
        if result not in (0, 258):  # WAIT_OBJECT_0 / WAIT_TIMEOUT
            raise ctypes.WinError(ctypes.get_last_error())
        return result == 258

    def listeners(self, port):
        result = []
        for family, Row in ((socket.AF_INET, self.Tcp4), (socket.AF_INET6, self.Tcp6)):
            size = self.w.DWORD()
            code = self.ip.GetExtendedTcpTable(None, ctypes.byref(size), False, family, 3, 0)
            if code not in (0, 122):  # TCP_TABLE_OWNER_PID_LISTENER; buffer sizing.
                raise ctypes.WinError(code)
            for _ in range(3):
                data = ctypes.create_string_buffer(max(size.value, 4))
                code = self.ip.GetExtendedTcpTable(data, ctypes.byref(size), False, family, 3, 0)
                if code != 122:
                    break
            if code:
                raise ctypes.WinError(code)
            count = self.w.DWORD.from_buffer(data).value
            for index in range(count):
                row = Row.from_buffer_copy(data, 4 + index * ctypes.sizeof(Row))
                if socket.ntohs(row.port & 0xffff) != port:
                    continue
                raw = struct.pack("<I", row.address) if family == socket.AF_INET else bytes(row.address)
                result.append({"family": "IPv4" if family == socket.AF_INET else "IPv6",
                               "address": socket.inet_ntop(family, raw), "port": port, "pid": row.pid})
        return result


class ProcessTree:
    def __init__(self, api, root_pid):
        self.api = api
        self.items = []
        handle = api.open(root_pid)
        if handle is None:
            raise RuntimeError("Launcher exited before its process identity could be captured")
        self.items.append({"pid": root_pid, "parentPid": None, "name": "launcher",
                           "createdFiletime": api.times(handle)[0], "handle": handle})

    def scan(self):
        candidates = self.api.processes()
        changed = True
        while changed:
            changed = False
            known = {(p["pid"], p["createdFiletime"]) for p in self.items}
            for child in candidates:
                parents = [p for p in self.items if p["pid"] == child["parentPid"]]
                if not parents:
                    continue
                handle = self.api.open(child["pid"])
                if handle is None:
                    continue
                created, _ = self.api.times(handle)
                if (child["pid"], created) in known:
                    self.api.k.CloseHandle(handle)
                    continue
                # A reused parent PID must not adopt unrelated new processes.
                belongs = False
                for parent in parents:
                    # GetProcessTimes leaves exit time undefined while alive.
                    # The retained handle's wait state is the authoritative
                    # liveness check; only an exited parent's time is a bound.
                    parent_alive = self.api.alive(parent["handle"])
                    parent_created, parent_exited = self.api.times(parent["handle"])
                    if created >= parent_created and (parent_alive or created <= parent_exited):
                        belongs = True
                        break
                if not belongs:
                    self.api.k.CloseHandle(handle)
                    continue
                self.items.append(dict(child, createdFiletime=created, handle=handle))
                known.add((child["pid"], created))
                changed = True

    def snapshot(self):
        result = []
        for item in self.items:
            value = {key: val for key, val in item.items() if key != "handle"}
            value["alive"] = self.api.alive(item["handle"])
            if not value["alive"]:
                code = self.api.w.DWORD()
                self.api.check(self.api.k.GetExitCodeProcess(item["handle"], ctypes.byref(code)))
                value["exitCode"] = code.value
            result.append(value)
        return result

    def cleanup(self):
        killed = []
        # The receipt has already been frozen as FAIL before this is called.
        # Never use taskkill /IM or kill a process only because it owns a port.
        self.scan()
        for item in self.items:
            if self.api.alive(item["handle"]):
                self.api.terminate_owned(item)
                killed.append({"pid": item["pid"], "createdFiletime": item["createdFiletime"]})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.scan()
            living = [p for p in self.items if self.api.alive(p["handle"])]
            if not living:
                return killed
            for item in living:
                self.api.terminate_owned(item)
                identity = {"pid": item["pid"], "createdFiletime": item["createdFiletime"]}
                if identity not in killed:
                    killed.append(identity)
            time.sleep(0.1)
        raise RuntimeError("Owned process cleanup did not finish within 5 seconds")

    def close(self):
        for item in self.items:
            self.api.k.CloseHandle(item["handle"])


def send_ctrl_c(pid):
    api = Windows()
    # A separate helper can detach without touching the test runner's console.
    api.k.FreeConsole()
    api.check(api.k.AttachConsole(pid))
    try:
        # AttachConsole resets the handler table, so ignore our own event AFTER
        # attachment. CTRL_C_EVENT cannot target a nonzero process-group ID.
        api.check(api.k.SetConsoleCtrlHandler(None, True))
        api.check(api.k.GenerateConsoleCtrlEvent(0, 0))
        time.sleep(0.3)
    finally:
        api.k.FreeConsole()


def run(args):
    output = args.output.resolve()
    receipt = {
        "schemaVersion": 1, "gate": "windows-console-ctrl-c", "result": "RUNNING", "platform": platform.platform(),
        "startedAt": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "testSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "nativeWindows": sys.platform == "win32", "requestedPort": args.port,
        "signal": "GenerateConsoleCtrlEvent(CTRL_C_EVENT=0, processGroupId=0)",
        "creationFlag": "CREATE_NEW_CONSOLE", "forcedCleanup": False,
        "scope": "Launcher, observed descendants, listener owner, listener absence and exclusive rebind",
        "notCovered": ["Physical keyboard/terminal integration", "Unobserved short-lived ancestry"],
        "checks": {},
    }
    write_receipt(output, receipt)
    if sys.platform != "win32":
        receipt.update(result="BLOCKED", reason="Native Windows is required; Linux/WSL is not equivalent")
        receipt["finishedAt"] = datetime.now(timezone.utc).isoformat()
        write_receipt(output, receipt)
        print(json.dumps(receipt, ensure_ascii=False))
        return 2

    api = None
    tree = child = None
    stdout = stderr = None
    try:
        api = Windows()
        project = args.project.resolve(strict=True)
        launcher = args.launcher.resolve(strict=True)
        if not (project / ".trellis").is_dir():
            raise RuntimeError("--project must be a disposable initialized Trellis fixture")
        node = shutil.which(args.node)
        if not node:
            raise RuntimeError("Node.js was not found")
        receipt["nodeVersion"] = subprocess.check_output([node, "--version"], text=True, timeout=10).strip()
        if args.port == 0:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                probe.bind(("127.0.0.1", 0))
                args.port = probe.getsockname()[1]
        receipt.update(project=str(project), launcher=str(launcher), node=node,
                       port=args.port, launcherSha256=hashlib.sha256(launcher.read_bytes()).hexdigest())
        before = api.listeners(args.port)
        if before or not exclusive_bind(args.port)["passed"]:
            raise RuntimeError("Requested port must be free before the test; no existing server is stopped")
        stdout_path = output.with_name(output.stem + ".stdout.log")
        stderr_path = output.with_name(output.stem + ".stderr.log")
        receipt["logs"] = {"stdout": stdout_path.name, "stderr": stderr_path.name}
        stdout, stderr = stdout_path.open("wb"), stderr_path.open("wb")
        command = [node, str(launcher), "--port", str(args.port), "--no-open"]
        receipt["command"] = command
        child = subprocess.Popen(command, cwd=project, stdin=subprocess.PIPE, stdout=stdout,
                                 stderr=stderr, creationflags=subprocess.CREATE_NEW_CONSOLE)
        # Keep stdin open and write nothing: EOF must not auto-answer a Windows
        # batch-file "Terminate batch job?" prompt and turn a hang into a pass.
        tree = ProcessTree(api, child.pid)
        deadline = time.monotonic() + args.startup_seconds
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        ready = False
        while time.monotonic() < deadline:
            tree.scan()
            if child.poll() is not None:
                raise RuntimeError("Launcher exited before dashboard readiness")
            try:
                with opener.open("http://127.0.0.1:%d/api/config" % args.port, timeout=1) as response:
                    config = json.load(response)
                actual = Path(config["project"]["root"]).resolve()
                if os.path.normcase(str(actual)) != os.path.normcase(str(project)):
                    raise RuntimeError("Server loaded the wrong project")
                ready = True
                break
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                time.sleep(0.1)
        if not ready:
            raise RuntimeError("Dashboard startup timed out; see stdout/stderr")
        tree.scan()
        receipt["beforeSignal"] = {"processes": tree.snapshot(), "listeners": api.listeners(args.port)}
        owners = {x["pid"] for x in receipt["beforeSignal"]["listeners"]}
        tracked = {x["pid"] for x in receipt["beforeSignal"]["processes"] if x["alive"]}
        if not owners or not owners.issubset(tracked) or len(tree.items) < 2:
            raise RuntimeError("Could not attribute the real listener to the observed launcher process tree")
        if any(x["address"] != "127.0.0.1" for x in receipt["beforeSignal"]["listeners"]):
            raise RuntimeError("Dashboard is listening beyond expected IPv4 loopback")
        started = time.monotonic()
        event = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--send-ctrl-c", str(child.pid)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
                               creationflags=subprocess.CREATE_NO_WINDOW)
        receipt["signalHelper"] = {"exitCode": event.returncode,
                                   "stderr": event.stderr.decode("utf-8", errors="replace")}
        if event.returncode:
            raise RuntimeError("CTRL_C_EVENT helper failed; no cleanup is counted as acceptance")
        deadline = time.monotonic() + args.shutdown_seconds
        while True:
            tree.scan()
            processes = tree.snapshot()
            living = [x for x in processes[1:] if x["alive"]]
            listeners = api.listeners(args.port)
            bind = exclusive_bind(args.port)
            checks = exit_checks(child.poll() is not None, living, listeners, bind)
            receipt["checks"] = checks
            receipt["beforeCleanup"] = {"processes": processes, "listeners": listeners,
                                        "rebind": bind, "elapsedSeconds": round(time.monotonic() - started, 3)}
            if all(checks.values()) or time.monotonic() >= deadline:
                break
            time.sleep(0.1)
        receipt["result"] = "PASS" if all(receipt["checks"].values()) else "FAIL"
        if receipt["result"] == "FAIL":
            receipt["reason"] = "Normal Ctrl+C shutdown did not satisfy all checks before the deadline"
    except Exception as exc:
        receipt.update(result="FAIL", reason="%s: %s" % (type(exc).__name__, exc))
    finally:
        # Snapshot and persist the verdict before emergency termination.
        write_receipt(output, receipt)
        if tree is not None:
            try:
                if any(x["alive"] for x in tree.snapshot()):
                    receipt["forcedCleanup"] = True
                    receipt["forcedCleanupProcesses"] = tree.cleanup()
                receipt["afterCleanupProcesses"] = tree.snapshot()
                receipt["afterCleanupListeners"] = api.listeners(args.port)
            except Exception as exc:
                receipt["cleanupError"] = "%s: %s" % (type(exc).__name__, exc)
            finally:
                tree.close()
        elif child is not None and child.poll() is None:
            # Failure while capturing the root handle: terminate only our Popen
            # object. Do not guess identities for unobserved processes.
            receipt["forcedCleanup"] = True
            child.terminate()
            receipt["cleanupError"] = "Tree tracking was unavailable; only the launched root could be cleaned"
        if child is not None:
            if child.stdin is not None:
                child.stdin.close()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                receipt["cleanupError"] = "Launcher still alive after cleanup timeout"
        if stdout:
            stdout.close()
        if stderr:
            stderr.close()
        # Forced cleanup must never promote or preserve a PASS.
        if receipt["forcedCleanup"] or receipt.get("cleanupError"):
            receipt["result"] = "FAIL"
        receipt["finishedAt"] = datetime.now(timezone.utc).isoformat()
        write_receipt(output, receipt)
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if receipt["result"] == "PASS" else 1


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--send-ctrl-c":
        send_ctrl_c(int(sys.argv[2]))
        return 0
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--launcher", type=Path, required=True)
    parser.add_argument("--node", default="node")
    parser.add_argument("--port", type=int, default=0, help="0 selects an unused ephemeral port")
    parser.add_argument("--output", type=Path, required=True, help="JSON receipt path; logs are placed beside it")
    parser.add_argument("--startup-seconds", type=float, default=120)
    parser.add_argument("--shutdown-seconds", type=float, default=15)
    args = parser.parse_args()
    if args.port != 0 and not 1024 <= args.port <= 65535:
        parser.error("--port must be 0 (automatic) or between 1024 and 65535")
    if not 1 <= args.startup_seconds <= 600 or not 1 <= args.shutdown_seconds <= 120:
        parser.error("Timeouts must be positive and bounded (startup <= 600, shutdown <= 120)")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
