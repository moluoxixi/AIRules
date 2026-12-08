"""Real-reader fixtures shared by HTTP and browser compatibility checks.

No third-party Python modules. A copied, self-contained skill is served from a
Unicode path below a type:module package with no project node_modules. All
subprocesses are reaped. RF_COMPAT_REPO_ROOT permits read-only source snapshots.
"""
from contextlib import contextmanager
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.parse import quote, urljoin
from urllib.request import ProxyHandler, build_opener


TEST_DIR = Path(__file__).resolve().parent
REPO_ROOT = Path(os.environ.get('RF_COMPAT_REPO_ROOT', str(TEST_DIR.parents[2]))).resolve()
SKILL_SOURCE = REPO_ROOT / 'bundles/requirement-flow/skills/requirement-flow'
STARTUP_TIMEOUT = 10
HTTP_TIMEOUT = 5
CHILD_TIMEOUT = 5


def _record(path, event):
    with open(path, 'a', encoding='utf-8') as handle:
        handle.write(json.dumps({'pid': os.getpid(), 'runtime': 'python', **event}) + '\n')


def audit_process_arguments(executable, argv):
    """Normalize Popen audit data without trusting an unknown executable."""
    import os

    if os.name == 'nt' and isinstance(argv, str):
        # Windows audits the serialized CreateProcess command line and may
        # leave executable=None. Use its native Unicode parser, not shlex.
        if not argv.strip() or '\0' in argv:
            raise ValueError('Empty or invalid Windows command line')
        import ctypes
        from ctypes import wintypes
        shell = ctypes.WinDLL('shell32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        shell.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
        shell.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
        kernel.LocalFree.argtypes = [wintypes.HLOCAL]
        kernel.LocalFree.restype = wintypes.HLOCAL
        count = ctypes.c_int()
        parsed = shell.CommandLineToArgvW(argv, ctypes.byref(count))
        if not parsed:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            arguments = [parsed[index] for index in range(count.value)]
        finally:
            if kernel.LocalFree(ctypes.cast(parsed, wintypes.HLOCAL)):
                raise ctypes.WinError(ctypes.get_last_error())
    elif isinstance(argv, (tuple, list)):
        arguments = [os.fsdecode(value) for value in argv]
    else:
        raise ValueError('Unrecognized process audit arguments')
    if not arguments or not arguments[0]:
        raise ValueError('Missing process command')
    if executable is None:
        if os.name != 'nt':
            raise ValueError('Missing explicit POSIX executable')
        executable = arguments[0]
    executable = os.fsdecode(executable)
    if not executable or '\0' in executable:
        raise ValueError('Missing or invalid process executable')
    return executable, arguments


def install_python_network_guard(log):
    """Keep IPv4/IPv6 loopback HTTP possible; reject outbound socket operations."""
    def loopback(host):
        if isinstance(host, bytes):
            host = host.decode('ascii', 'strict')
        if host == 'localhost':
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False

    def audit(event, args):
        if event in {'subprocess.Popen', 'os.posix_spawn', 'os.exec'}:
            try:
                executable, _ = audit_process_arguments(args[0], args[1])
            except (OSError, TypeError, ValueError) as error:
                _record(log, {'event': 'network-denied', 'api': 'invalid-child-command'})
                raise OSError('RF_COMPAT_NETWORK_DENIED: invalid child command') from error
            if Path(executable).name.casefold() not in {'node', 'node.exe'}:
                _record(log, {'event': 'network-denied', 'api': 'unexpected-child:' + executable})
                raise OSError('RF_COMPAT_NETWORK_DENIED: only the bundled Node parser may be spawned')
            if event == 'subprocess.Popen':
                environment = args[3] if args[3] is not None else os.environ
                if ('reader_compat_node_guard.cjs' not in environment.get('NODE_OPTIONS', '')
                        or environment.get('RF_COMPAT_NETWORK_LOG') != str(log)):
                    _record(log, {'event': 'network-denied', 'api': 'unguarded-node-child'})
                    raise OSError('RF_COMPAT_NETWORK_DENIED: Node guard is required')
                _record(log, {'event': 'parser-spawned'})
        elif event == 'os.system':
            _record(log, {'event': 'network-denied', 'api': event})
            raise OSError('RF_COMPAT_NETWORK_DENIED: unexpected child process')
        host = None
        if event in {'socket.connect', 'socket.bind', 'socket.sendto', 'socket.sendmsg'}:
            address = args[-1]
            host = address[0] if isinstance(address, tuple) else ''
        elif event in {'socket.getaddrinfo', 'socket.gethostbyname', 'socket.gethostbyaddr'}:
            host = args[0]
        elif event == 'socket.getnameinfo':
            host = args[0][0]
        if host is not None and not loopback(host):
            _record(log, {'event': 'network-denied', 'api': event})
            raise OSError('RF_COMPAT_NETWORK_DENIED: ' + event)

    sys.addaudithook(audit)
    _record(log, {'event': 'guard-loaded', 'version': sys.version.split()[0]})


def read_events(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines()] if Path(path).exists() else []


def tree_snapshot(root):
    """Files, byte digests, entry names and modes, without host-specific atime."""
    result = {}
    for path in sorted(root.rglob('*')):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[name] = ('link', os.readlink(path))
        elif path.is_dir():
            result[name] = ('directory', path.stat().st_mode)
        else:
            result[name] = ('file', path.stat().st_mode, hashlib.sha256(path.read_bytes()).hexdigest())
    return result


class _WindowsProcessJob:
    """Reap descendants even when their Python parent exits before cleanup."""
    def __init__(self, process):
        import ctypes
        from ctypes import wintypes

        class BasicLimits(ctypes.Structure):
            _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
                        ('flags', wintypes.DWORD), ('minimum_working_set', ctypes.c_size_t),
                        ('maximum_working_set', ctypes.c_size_t), ('active_processes', wintypes.DWORD),
                        ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD),
                        ('scheduling', wintypes.DWORD)]

        class IoCounters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in
                        ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [('basic', BasicLimits), ('io', IoCounters),
                        ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t),
                        ('peak_process_memory', ctypes.c_size_t), ('peak_job_memory', ctypes.c_size_t)]

        class BasicAccounting(ctypes.Structure):
            # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION: four LARGE_INTEGERs,
            # followed by four DWORD counters (48 bytes on Windows x86/x64).
            _fields_ = [('TotalUserTime', ctypes.c_int64),
                        ('TotalKernelTime', ctypes.c_int64),
                        ('ThisPeriodTotalUserTime', ctypes.c_int64),
                        ('ThisPeriodTotalKernelTime', ctypes.c_int64),
                        ('TotalPageFaultCount', wintypes.DWORD),
                        ('TotalProcesses', wintypes.DWORD),
                        ('ActiveProcesses', wintypes.DWORD),
                        ('TotalTerminatedProcesses', wintypes.DWORD)]

        self.accounting_type = BasicAccounting
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        self.kernel.CreateJobObjectW.restype = wintypes.HANDLE
        self.kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        self.kernel.SetInformationJobObject.restype = wintypes.BOOL
        self.kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self.kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        self.kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self.kernel.TerminateJobObject.restype = wintypes.BOOL
        self.kernel.QueryInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD)]
        self.kernel.QueryInformationJobObject.restype = wintypes.BOOL
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        child_handle = None
        try:
            if not self.kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
            # PROCESS_SET_QUOTA | PROCESS_TERMINATE, sufficient for job assignment.
            child_handle = self.kernel.OpenProcess(0x0100 | 0x0001, False, process.pid)
            if not child_handle or not self.kernel.AssignProcessToJobObject(self.handle, child_handle):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            self.close()
            raise
        finally:
            if child_handle:
                self.kernel.CloseHandle(child_handle)

    def close(self):
        if not self.handle:
            return
        import ctypes
        handle = self.handle
        deadline = time.monotonic() + CHILD_TIMEOUT
        try:
            # KILL_ON_JOB_CLOSE alone initiates asynchronous termination. Keep
            # the handle until the job reports no active processes, so Node
            # cannot retain open fixture files when TemporaryDirectory cleans up.
            if not self.kernel.TerminateJobObject(handle, 1):
                raise ctypes.WinError(ctypes.get_last_error())
            accounting = self.accounting_type()
            while True:
                # JobObjectBasicAccountingInformation = 1.
                if not self.kernel.QueryInformationJobObject(
                        handle, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
                    raise ctypes.WinError(ctypes.get_last_error())
                if accounting.ActiveProcesses == 0:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError('Windows reader job retained '
                                         f'{accounting.ActiveProcesses} active processes after '
                                         f'the original {CHILD_TIMEOUT}s cleanup deadline')
                time.sleep(min(0.01, remaining))
        finally:
            # Kill-on-close remains the final safeguard on query errors/timeouts.
            self.handle = None
            if not self.kernel.CloseHandle(handle):
                raise ctypes.WinError(ctypes.get_last_error())


class ReaderSession:
    """Mutable *test fixture* plus a read-only reader process, never real projects."""
    def __init__(self, entry='docs/business/index.md', tasks=None):
        self.temporary = tempfile.TemporaryDirectory(prefix='rf-compat-')
        self.base = Path(self.temporary.name) / '阅读兼容 空格 #50%'
        self.base.mkdir()
        self.project = self.base / '旧项目 中文 #25%'
        self.project.mkdir()
        self.skill = self.base / '安装 技能 #75%'
        shutil.copytree(SKILL_SOURCE, self.skill, ignore=shutil.ignore_patterns('__pycache__', 'node_modules'))
        (self.base / 'package.json').write_text('{"type":"module"}\n', encoding='utf-8')
        self.write('package.json', '{"type":"module","scripts":{"prepare":"exit 91"}}\n')
        self.entry, self.tasks = entry, tasks
        self.process = None
        self.process_job = None
        self.thread = None
        self.output = []
        self.network_log = self.base / 'network.jsonl'
        self.opener = build_opener(ProxyHandler({}))
        self.environment = os.environ.copy()
        self.environment.update({
            'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUTF8': '1',
            'PYTHONPATH': str(TEST_DIR),
            'NODE_OPTIONS': '--require="' + (TEST_DIR / 'reader_compat_node_guard.cjs').as_posix() + '"',
            'RF_COMPAT_NETWORK_LOG': str(self.network_log),
        })
        self.environment.pop('NODE_PATH', None)
        self.environment.pop('PYTHONSTARTUP', None)

    def write(self, name, data):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode('utf-8') if isinstance(data, str) else data)
        return path

    def fixture(self):
        """A small legacy-compatible corpus used by the browser and HTTP suite."""
        self.document_path = 'docs/business/门店 #50% 规则.md'
        self.source_path = 'src/回读 #25%.txt'
        self.write(self.document_path, '\ufeff# [现状] 库存 `回读`\r\n\r\n七天内重新读取库存。\r\n\r\n'
                   '[回读证据](../../' + quote(self.source_path, safe='/') + ')\r\n\r\n'
                   '```mermaid\r\nflowchart TD\r\n  A[提交] --> B[回读]\r\n```\r\n')
        self.write(self.source_path, b'\xef\xbb\xbf' + '回读证据：库存为七。\r\n'.encode('utf-8'))
        self.write(self.entry, '# 门店业务入口\n\n[库存规则](' +
                   quote(self.document_path.rsplit('/', 1)[1], safe='') + ')\n\n'
                   '[旧记录](../changes/历史 交接.md)\n')
        # Spaces in Markdown destinations are encoded, as required by CommonMark.
        entry = self.project / self.entry
        entry.write_bytes(entry.read_bytes().replace('历史 交接'.encode(), '历史%20交接'.encode()))
        self.write('docs/changes/历史 交接.md', '# [实测结果] 历史交接\n\n仍需当前环境复验。\n')
        self.write('.env', 'TEST_SECRET_MUST_NOT_BE_EXPOSED=1\n')
        self.write('unlinked.txt', 'UNLINKED_MUST_NOT_BE_EXPOSED\n')
        return self

    def task_pair(self, directory='.requirements/active/旧任务 #25%', revision=7):
        model = {'protocol': {'name': 'retained snapshot'},
                 'work': {'id': 'legacy-stock', 'title': '旧库存任务', 'revision': revision}}
        canonical = json.dumps(model, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
        raw_model = b'\xef\xbb\xbf' + (json.dumps(model, ensure_ascii=False, indent=2) + '\n').replace('\n', '\r\n').encode('utf-8')
        model_path = self.write(directory + '/model.json', raw_model)
        html = ('<!doctype html><meta charset="utf-8"><meta name="model-sha256" content="' +
                hashlib.sha256(canonical).hexdigest() + '"><h1>旧库存任务</h1>'
                '<a href="model.json">完整 AI 记录</a>')
        html_path = self.write(directory + '/handbook.html', html)
        return html_path, model_path

    def start(self):
        if self.process is not None:
            raise RuntimeError('ReaderSession cannot be started twice')
        bootstrap = ("import os, runpy, sys; from reader_compat_support import install_python_network_guard; "
                     "install_python_network_guard(os.environ['RF_COMPAT_NETWORK_LOG']); "
                     "script=sys.argv.pop(1); runpy.run_path(script, run_name='__main__')")
        command = [sys.executable, '-u', '-B', '-c', bootstrap,
                   str(self.skill / 'scripts/reader.py'), '--project', str(self.project),
                   '--entry', self.entry, '--port', '0']
        for task in self.tasks or []:
            command += ['--tasks', task]
        kwargs = {'start_new_session': True} if os.name != 'nt' else {
            'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP}
        self.process = subprocess.Popen(command, cwd=self.project, env=self.environment,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding='utf-8', **kwargs)
        if os.name == 'nt':
            # No Node child starts until the first catalog request, after this
            # assignment. A job remains responsible for children after parent exit.
            self.process_job = _WindowsProcessJob(self.process)
        lines = queue.Queue()
        def read_output():
            for line in self.process.stdout:
                self.output.append(line)
                lines.put(line)
        self.thread = threading.Thread(target=read_output, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + STARTUP_TIMEOUT
        while time.monotonic() < deadline:
            try:
                line = lines.get(timeout=min(0.1, max(0.001, deadline - time.monotonic())))
            except queue.Empty:
                if self.process.poll() is not None:
                    break
                continue
            match = re.search(r'http://127\.0\.0\.1:\d+', line)
            if match:
                self.url = match.group()
                return self
        raise AssertionError('Reader startup failed within original 10s deadline:\n' + ''.join(self.output))

    def get(self, route):
        try:
            response = self.opener.open(self.url + route, timeout=HTTP_TIMEOUT)
        except HTTPError as error:
            response = error
        except Exception as error:
            raise AssertionError(f'{route} could not complete: {error}\n' + ''.join(self.output)) from error
        with response:
            return response.status, response.read(), response.headers

    def json(self, route='/api/catalog'):
        status, body, _ = self.get(route)
        if status != 200:
            raise AssertionError(f'{route} returned {status}: {body!r}\n' + ''.join(self.output))
        return json.loads(body)

    @staticmethod
    def task_url(page, model=False):
        path = page['model_path'] if model else page['path']
        return '/task-page/' + page['sha256'] + '/' + page['model_sha256'] + '/' + quote(path, safe='/')

    @staticmethod
    def content_url(path, digest=None):
        return '/content/' + quote(path, safe='/') + ('?sha256=' + digest if digest else '')

    def stop(self):
        if self.process is None:
            return
        if os.name == 'nt':
            if self.process_job is not None:
                self.process_job.close()
            elif self.process.poll() is None:
                # Fallback for failure before assigning the Windows job itself.
                # terminate() alone does not reap a Node child on Windows.
                result = subprocess.run(['taskkill', '/PID', str(self.process.pid), '/T', '/F'],
                                        capture_output=True, timeout=CHILD_TIMEOUT)
                if result.returncode and self.process.poll() is None:
                    raise AssertionError('taskkill could not reap reader process tree: ' + repr(result.stderr))
        else:
            # A parent can exit first. Its isolated process group must still be
            # terminated; poll() on the parent cannot prove its children exited.
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            self.process.wait(timeout=CHILD_TIMEOUT)
        except subprocess.TimeoutExpired:
            if os.name != 'nt':
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                self.process.kill()
            self.process.wait(timeout=CHILD_TIMEOUT)
        finally:
            # Reap any remaining POSIX descendants even if the parent exited
            # immediately after TERM and a child ignored it.
            if os.name != 'nt':
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        if self.thread:
            self.thread.join(timeout=2)
            if self.thread.is_alive():
                raise AssertionError('Reader output pipe remained open after process-tree cleanup')
        self.process.stdout.close()

    def assert_offline(self):
        events = read_events(self.network_log)
        denied = [event for event in events if event['event'] == 'network-denied']
        if denied:
            raise AssertionError('Unexpected network attempt during offline reader run: ' + repr(denied))
        runtimes = {event['runtime'] for event in events if event['event'] == 'guard-loaded'}
        if runtimes != {'python', 'node'}:
            raise AssertionError('Both real runtime guards must have loaded: ' + repr(events))
        spawned = sum(event['event'] == 'parser-spawned' for event in events)
        loaded = sum(event['event'] == 'guard-loaded' and event['runtime'] == 'node' for event in events)
        if not spawned or spawned != loaded:
            raise AssertionError(f'Every Node parser must load the guard: spawned={spawned}, loaded={loaded}')

    def close(self):
        try:
            self.stop()
        finally:
            try:
                # Also inspect shutdown-time attempts, after every child stopped.
                denied = [event for event in read_events(self.network_log)
                          if event['event'] == 'network-denied']
                if denied:
                    raise AssertionError('Network attempts including shutdown: ' + repr(denied))
            finally:
                self.temporary.cleanup()


@contextmanager
def reader_session():
    session = ReaderSession().fixture()
    try:
        session.start()
        yield session
        session.assert_offline()
    finally:
        session.close()


if __name__ == '__main__':
    if sys.argv[1:] != ['--serve']:
        raise SystemExit('Use --serve: emits one JSON line and stops on stdin newline/EOF')
    with reader_session() as current:
        print(json.dumps({'url': current.url, 'project': str(current.project),
                          'document': current.document_path, 'source': current.source_path,
                          'entry': current.entry}, ensure_ascii=False), flush=True)
        sys.stdin.readline()
