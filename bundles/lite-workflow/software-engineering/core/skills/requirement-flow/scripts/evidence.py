#!/usr/bin/env python3
"""Record command execution facts and check their declared inputs; never judge business acceptance."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from runpy import run_path
import signal
import stat
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
console = run_path(str(Path(__file__).with_name("cli_output.py")))

OUTPUT_SUFFIX = ".output.txt"
# POSIX signal exits and Windows STATUS_CONTROL_C_EXIT (unsigned or signed).
CHILD_INTERRUPTS = {-2: "SIGINT", -9: "SIGKILL", -15: "SIGTERM", 0xC000013A: "SIGINT", -1073741510: "SIGINT"}


def interrupt_run(signum, _frame):
    raise KeyboardInterrupt(signal.Signals(signum).name)


def wait_command(process):
    if os.name != "nt":
        return process.wait()
    # A Windows wait without a timeout can defer Python's Ctrl+C handler indefinitely.
    while True:
        try:
            return process.wait(timeout=0.25)
        except subprocess.TimeoutExpired:
            pass


def stop_command(process, interruption):
    if process.poll() is None:
        if os.name == "posix":
            try:
                os.killpg(process.pid, getattr(signal, interruption))
            except ProcessLookupError:
                pass
        # Ctrl+C is delivered to children of the foreground Windows console as well.
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def open_spool(project, roots, output_dir):
    if os.name != "nt":
        return tempfile.NamedTemporaryFile(prefix="rf-command-output-", delete=False)
    # Windows retains the name until the last inherited writer closes, possibly after check().
    inputs = [project / name for name in roots]
    candidates = [tempfile.gettempdir(), *(os.environ.get(key) for key in ("TMPDIR", "TEMP", "TMP")),
                  output_dir, project, project.parent]
    for value in candidates:
        if not value:
            continue
        try:
            directory = Path(value).resolve()
            if any(directory.is_relative_to(root) for root in inputs):
                continue
            return tempfile.NamedTemporaryFile(prefix="rf-command-output-", dir=directory)
        except (OSError, RuntimeError):
            continue
    raise ValueError("Set TMPDIR, TEMP or TMP to a writable directory outside the declared inputs")


@contextmanager
def capture_log(destination, project, roots, output_dir):
    # Children inherit only the spool. The independent reader never moves their write cursor.
    with open_spool(project, roots, output_dir) as writer:
        try:
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_TEMPORARY", 0)
            fd = os.open(writer.name, flags)
        finally:
            if os.name != "nt":
                os.unlink(writer.name)
        with os.fdopen(fd, "rb") as reader:
            try:
                yield writer
            finally:
                remaining = os.fstat(fd).st_size
                while remaining:
                    chunk = reader.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("Command output was truncated during publication; the capture is incomplete")
                    destination.write(chunk)
                    remaining -= len(chunk)


def execute(command, project, output, problems):
    process = None
    launch_error = None
    pending = []

    def defer(signum, _frame):
        pending.append(signal.Signals(signum).name)

    handlers = {signum: signal.signal(signum, defer)
                for signum in (signal.SIGINT, signal.SIGTERM)}
    try:
        try:
            process = subprocess.Popen(command, cwd=project, stdin=subprocess.DEVNULL, stdout=output,
                                       stderr=subprocess.STDOUT, start_new_session=os.name == "posix")
        except OSError as error:
            launch_error = str(error)
    finally:
        for signum, handler in handlers.items():
            try:
                signal.signal(signum, handler)
            except KeyboardInterrupt as error:
                pending.append(str(error) or signal.Signals(signum).name)
    if process is None:
        return None, pending[0] if pending else None, launch_error
    with process:
        try:
            if pending:
                code, interruption = None, pending[0]
            else:
                code = wait_command(process)
                interruption = CHILD_INTERRUPTS.get(code)
        except KeyboardInterrupt as error:
            code, interruption = None, str(error) or "SIGINT"
        if interruption:
            try:
                stop_command(process, interruption)
            except OSError as error:
                problems.append("Command cleanup: " + str(error))
    return code, interruption, None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def relative(project, value, alias=None):
    path = Path(value)
    require(".." not in path.parts and "\0" not in str(path), "Paths cannot contain '..' or NUL")
    if path.is_absolute():
        for prefix in (project, alias):
            if prefix is None:
                continue
            try:
                path = path.relative_to(prefix)
                break
            except ValueError:
                continue
        else:
            raise ValueError("Path must stay inside the project: " + str(value)) from None
    # An embedded drive-relative component can also reset the path during a Windows walk.
    require(not any(Path(part).anchor for part in path.parts), "Path must be project-relative: " + str(value))
    return path.as_posix()


def local(project, name):
    path = project
    for part in Path(name).parts:
        path /= part
        require(not path.is_symlink(), "Symbolic links are not supported: " + name)
        if path.exists():
            info = path.lstat()
            require(not bool(getattr(info, "st_file_attributes", 0) & 0x400), "Linked paths are not supported: " + name)
    return path


def fingerprint(path):
    checksum = hashlib.sha256()
    require(stat.S_ISREG(path.lstat().st_mode), "Input must be a regular file: " + str(path))
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        before = os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode), "Input must be a regular file: " + str(path))
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
        after = os.fstat(stream.fileno())
    require(mark(before) == mark(after), "File changed while reading: " + str(path))
    return {"size": before.st_size, "sha256": checksum.hexdigest()}, mark(after)


def mark(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def snapshot(project, roots, excluded, *, initial=False):
    entries, marks = {}, {}

    def walk(name):
        if name in excluded or ".git" in Path(name).parts:
            return 0
        path = local(project, name)
        try:
            info = path.lstat()
        except FileNotFoundError:
            entries[name] = {"path": name, "kind": "missing"}
            return 0
        require(not path.is_symlink(), "Symbolic links are not supported: " + name)
        marks[name] = mark(info)
        if stat.S_ISDIR(info.st_mode):
            entries[name] = {"path": name, "kind": "directory"}
            return sum(walk(child.relative_to(project).as_posix()) for child in sorted(path.iterdir()))
        require(stat.S_ISREG(info.st_mode), "Input must be a regular file or directory: " + name)
        content, marks[name] = fingerprint(path)
        entries[name] = {"path": name, "kind": "file", "executable": bool(info.st_mode & 0o111), **content}
        return 1

    for name in roots:
        count = walk(name)
        require(not initial or count > 0, "Each input must contain at least one file: " + name)
    files = [entries[name] for name in sorted(entries)]
    return {"roots": roots, "files": files, "sha256": hashlib.sha256(encoded(files)).hexdigest()}, marks


def exclusive(path):
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    return os.fdopen(os.open(path, flags, 0o600), "wb")


def prepare_parent(project, name):
    created = []
    path = project
    for part in Path(name).parent.parts:
        path /= part
        local(project, path.relative_to(project).as_posix())
        if not path.exists():
            path.mkdir()
            created.append(path)
        require(path.is_dir(), "Output parent is not a directory")
    return created


def result(receipt, execution, freshness, problems):
    return {"receipt": receipt, "execution": execution, "freshness": freshness, "problems": problems}


def run(args, project):
    alias = Path(args.project).expanduser().absolute()
    output = relative(project, args.output, alias)
    log_name = output + OUTPUT_SUFFIX
    roots = sorted(set(relative(project, value, alias) for value in args.input))
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    require(command and all("\0" not in item for item in command), "Provide a command after '--'")
    require(output != "." and output not in roots and log_name not in roots, "Evidence output cannot be an input file")
    target, log = local(project, output), local(project, log_name)
    require(not target.exists() and not log.exists(), "Receipt and log must be new files; existing evidence is preserved")
    created_dirs, owned = [], []
    started = None
    try:
        created_dirs = prepare_parent(project, output)
        with exclusive(target) as record:
            owned.append(target)
            with exclusive(log) as stream:
                owned.append(log)
                with capture_log(stream, project, roots, log.parent) as spool:
                    before, before_marks = snapshot(project, roots, {output, log_name}, initial=True)
                    started = utc_now()
                    problems = []
                    prior_term = signal.signal(signal.SIGTERM, interrupt_run)
                    try:
                        code, interruption, launch_error = execute(command, project, spool, problems)
                    finally:
                        signal.signal(signal.SIGTERM, prior_term)
                finished = utc_now()
            try:
                after, after_marks = snapshot(project, roots, {output, log_name})
                changed = before != after or before_marks != after_marks
            except (OSError, ValueError) as error:
                after, changed = None, True
                problems.append(str(error))
            if changed:
                problems.append("Declared inputs changed during execution; rerun verification")
            if launch_error:
                problems.append(launch_error)
            execution = "succeeded" if code == 0 else "failed"
            if interruption:
                execution = "interrupted"
            freshness = "changed_during_run" if changed else "current"
            log_content, _ = fingerprint(log)
            receipt = {"format": 1, "command": command, "cwd": ".", "started_at": started,
                       "finished_at": finished, "exit_code": code, "execution": execution,
                       "freshness": freshness, "inputs_before": before, "inputs_after": after,
                       "log": {"path": log_name, **log_content}, "problems": problems}
            if launch_error:
                receipt["launch_error"] = launch_error
            if interruption:
                receipt["interruption"] = interruption
            record.write(encoded(receipt) + b"\n")
            record.flush()
            os.fsync(record.fileno())
    except BaseException:
        for path in reversed(owned):
            if path == log and started is not None:
                continue  # Keep partial output if finalizing the receipt also fails.
            path.unlink(missing_ok=True)
        for path in reversed(created_dirs):
            try:
                path.rmdir()
            except OSError:
                pass
        raise
    return result(output, execution, freshness, problems)


def valid_snapshot(project, value):
    require(isinstance(value, dict) and set(value) == {"roots", "files", "sha256"}, "Invalid input snapshot")
    roots = value["roots"]
    require(isinstance(roots, list) and roots and all(isinstance(root, str) for root in roots), "Missing declared input roots")
    require(roots == sorted(set(relative(project, root) for root in roots)), "Invalid input roots")
    require(isinstance(value["files"], list) and value["files"], "Missing input files")
    require(hashlib.sha256(encoded(value["files"])).hexdigest() == value["sha256"], "Input snapshot digest does not match")
    return roots


def check(args, project):
    output = relative(project, args.receipt, Path(args.project).expanduser().absolute())
    path = local(project, output)
    require(path.is_file(), "Receipt must be a regular file")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(receipt, dict) and receipt.get("format") == 1, "Unsupported receipt format")
    command = receipt.get("command")
    require(isinstance(command, list) and command and all(isinstance(item, str) for item in command), "Missing command")
    require(receipt.get("cwd") == ".", "Invalid working directory")
    times = [datetime.fromisoformat(receipt[key]) for key in ("started_at", "finished_at")]
    require(all(value.utcoffset() is not None for value in times) and times[1] >= times[0], "Invalid execution timestamps")
    require(receipt.get("freshness") in ("current", "changed_during_run"), "Invalid recorded freshness")
    code = receipt.get("exit_code")
    if "interruption" in receipt:
        name = receipt["interruption"]
        require("launch_error" not in receipt and
                (code is None and name in ("SIGINT", "SIGTERM") or
                 type(code) is int and code in CHILD_INTERRUPTS and CHILD_INTERRUPTS[code] == name),
                "Invalid interrupted execution")
        execution = "interrupted"
    else:
        require(type(code) is int or code is None and isinstance(receipt.get("launch_error"), str), "Invalid execution result")
        execution = "succeeded" if code == 0 else "failed"
    require(receipt.get("execution") == execution, "Execution result is inconsistent")
    roots = valid_snapshot(project, receipt.get("inputs_before"))
    after = receipt.get("inputs_after")
    if after is not None:
        require(valid_snapshot(project, after) == roots, "Input scope changed inside receipt")
    require(receipt["freshness"] != "current" or after == receipt["inputs_before"], "Input history is inconsistent")
    log_spec = receipt.get("log")
    log_name = output + OUTPUT_SUFFIX
    require(isinstance(log_spec, dict) and log_spec.get("path") == log_name, "Log must be the receipt's companion file")
    problems = []
    if receipt["freshness"] == "changed_during_run":
        problems.append("Declared inputs changed during execution; historical execution cannot verify current inputs")
    try:
        content, _ = fingerprint(local(project, log_name))
        if content != {key: log_spec.get(key) for key in ("size", "sha256")}:
            problems.append("Recorded log content has changed")
    except (OSError, ValueError) as error:
        problems.append("Recorded log cannot be checked: " + str(error))
    try:
        current, _ = snapshot(project, roots, {output, log_name})
        if current != receipt["inputs_before"]:
            problems.append("Declared input contents or paths have changed")
    except (OSError, ValueError) as error:
        problems.append("Declared inputs cannot be checked: " + str(error))
    freshness = "changed_during_run" if receipt["freshness"] == "changed_during_run" else "stale" if problems else "current"
    return result(output, execution, freshness, problems)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    capture = sub.add_parser("run", help="Record command execution against explicit inputs")
    capture.add_argument("--project", required=True)
    capture.add_argument("--output", required=True)
    capture.add_argument("--input", action="append", required=True)
    capture.add_argument("command", nargs=argparse.REMAINDER)
    inspect = sub.add_parser("check", help="Check recorded inputs and log without running a command")
    inspect.add_argument("--project", required=True)
    inspect.add_argument("receipt")
    args = parser.parse_args()
    try:
        project = Path(args.project).expanduser().resolve(strict=True)
        require(project.is_dir(), "Project must be a directory")
        answer = run(args, project) if args.operation == "run" else check(args, project)
        console["print_json"](answer)
        return 0 if answer["execution"] == "succeeded" and answer["freshness"] == "current" else 1
    except (OSError, ValueError, KeyError, TypeError) as error:
        console["print_json"]({"error": str(error)}, stream=sys.stderr, indent=None)
        return 2


if __name__ == "__main__":
    sys.exit(main())
