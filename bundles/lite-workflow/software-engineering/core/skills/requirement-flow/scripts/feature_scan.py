"""Read-only inventory of source entry points. Findings are leads for business investigation."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading
import unicodedata

sys.dont_write_bytecode = True  # A read-only scan can run from the project's installed skill.
from reader import ATTACHMENTS, BLOCKED_PARTS, TEXT_TYPES, checked_path
from workflow_conflicts import console, read_candidate


SOURCE = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".vue", ".java", ".kt", ".py", ".go",
          ".json", ".yaml", ".yml"}
EXCLUDED = {"node_modules", "vendor", "target", "build", "dist", "out", "coverage", "generated",
            "__pycache__", "work", "artifacts", "docs", "__tests__", "tests", "test", "fixtures",
            "__mocks__", "mock", "mocks", "ui-delivery-mock", "cr-reports", "public"}
# Emit only route/identifier literals, never a whole line containing headers or credentials.
OUTSIDE = "〔引用超出所选范围或已失效〕"
LINE_PIN = re.compile(r"(?:#L|:)([0-9]+)(?::[0-9]+|-L?[0-9]+)?$")
LITERAL = r"""["'`]([\w./:{}*$/\-]{1,220}|""" + re.escape(OUTSIDE) + r""")["'`]"""
UI = re.compile(r"(?:\bpath\s*[:=]\s*|[\"']path[\"']\s*:\s*)" + LITERAL)
MENU = re.compile(r"""(?:\b(?:resCode|menuCode)|["'](?:resCode|menuCode)["'])\s*:\s*""" + LITERAL)
HTTP = re.compile(r"""(?:@(?:RequestMapping|GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping)\(\s*(?:(?:path|value)\s*=\s*)?|(?:\b(?:app|router|server)\.(?:get|post|put|patch|delete|route)|@(?:Get|Post|Put|Patch|Delete))\(\s*)""" + LITERAL, re.I)
CLIENT = re.compile(r"""(?:\burl\s*:\s*|\b(?:request|fetch|axios\.(?:get|post|put|delete|patch))\s*(?:<[^()\n]{1,100}>)?\(\s*)""" + LITERAL)
BACKGROUND = re.compile(r"@((?:Scheduled|XxlJob|KafkaListener|RabbitListener|RocketMQMessageListener|SqsListener))\b|\bclass\s+(\w+(?:JobHandler|Consumer))\b")
ROUTE_FILE = re.compile(r"router|route|menu|navigation|(?:^|/)pages\.json$|(?:^|/)app\.json$", re.I)
WEB = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".vue"}
CONFIG = {".json", ".yaml", ".yml"}


EXCLUDE = BLOCKED_PARTS | {"build", "target", "dist", "__pycache__", "vendor", "coverage", "out"}
FILE_TYPES = TEXT_TYPES | set(ATTACHMENTS) | {
    ".log", ".env", ".pem", ".key", ".p12", ".pfx", ".svg", ".gif", ".webp", ".doc", ".docx",
    ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".xml",
}
FILE_TOKEN = re.compile(
    r"(?<![\w./\\%-])(?:"
    r"(?:file://|[A-Za-z]:[\\/]|/(?:Users|private|home|Volumes|tmp|var)/|[.~][\\/])[\w./\\%-]+|"
    r"[\w./\\%-]*\.\.[\\/][\w./\\%-]+|"
    r"[\\/]?(?:[\w.%-]+[\\/])*(?:" + "|".join(map(re.escape, sorted(EXCLUDE | {".env"}))) +
    r")[\\/][\w./\\%-]+|"
    r"(?:[\w.%-]+[\\/])*\.env(?:\.[\w.-]+)?\b|"
    r"[\w./\\%-]+(?:\([\w.%-]+\))?\.(?:" + "|".join(sorted(s[1:] for s in FILE_TYPES)) +
    r")(?![A-Za-z0-9_(]))(?:#L\d+(?:-L?\d+)?|:\d+(?::\d+)?)?", re.I)


def resolve_local(base, target):
    """Resolve a local reference lexically and only within its named source."""
    from urllib.parse import unquote, urlsplit
    try:
        uri = urlsplit(re.sub(r":\d+(?::\d+)?$", "", target))
        path = unquote(uri.path, errors="strict")
        if uri.scheme or uri.netloc or path.startswith("/") or "\\" in path:
            return None
        parts = base.split("/")[:-1]
        for part in path.split("/"):
            if part == "..":
                if len(parts) <= 1:
                    return None
                parts.pop()
            elif part not in ("", "."):
                parts.append(part)
        return "/".join(parts)
    except ValueError:
        return None


def outside_reference(ref, value, allowed):
    return FILE_TOKEN.search(value) and not allowed(resolve_local(ref, value))


def json_source_path(root, ref):
    """Inventory JSON uses literal project paths, never map source aliases."""
    if not isinstance(ref, str):
        return None
    name = Path(LINE_PIN.sub("", ref))
    if name.anchor or ".." in name.parts:
        return None
    return root / name


def selected_json(text, allowed, project_fields=None):
    """Mask unavailable records before discovering routes or displaying a JSON source."""
    from panorama import parse_json

    def literals(value, safe):
        if isinstance(value, dict):
            ref = value.get("source")
            if allowed and ref is not None:
                source = ref.get("source") if isinstance(ref, dict) else ref
                if not isinstance(source, str) or not allowed(source):
                    # No entry or caption can be attributed to an unselected
                    # parent, even under a nested list or a relationship key.
                    safe = None
            for i, (key, item) in enumerate(value.items()):
                keep = isinstance(safe, dict) and key in safe
                if keep and allowed and FILE_TOKEN.search(key) and not allowed(key):
                    keep = False
                # Leave only field names needed to report the broken link.
                yield key, key if keep or key in ("source", "path", "menuCode", "resCode") else OUTSIDE + str(i)
                yield from literals(item, safe[key] if keep else OUTSIDE)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                yield from literals(item, safe[i] if isinstance(safe, list) and i < len(safe) else OUTSIDE)
        else:
            yield value, safe

    def replace(match):
        before, after = next(pairs)
        return match[0] if before == after else json.dumps(after, ensure_ascii=False)

    try:
        # parse_json rejects duplicate fields. Its dict order matches the
        # original JSON tokens, so surviving routes retain their line pins.
        value = parse_json(text)
        visible = project_fields(value) if project_fields else value
        pairs = literals(value, visible)
        return re.sub(r'"[^"\\]*(?:\\.[^"\\]*)*"|[^\s\[\]{},:"]+', replace, text)
    except (ValueError, RecursionError):
        # Invalid or ambiguous JSON cannot be trusted as an unrestricted text source.
        return OUTSIDE + "\n" * max(0, len(text.splitlines()) - 1)


def matches(path, content, *, selected=None, project_fields=None):
    patterns = []
    suffix = path.suffix.lower()
    if suffix == ".json":
        content = selected_json(content, selected or (lambda ref: False), project_fields)
    if suffix in WEB | CONFIG:
        if ROUTE_FILE.search(path.as_posix()) or "<Route " in content:
            patterns.append(("route", UI))
        patterns.append(("menu", MENU))
    if suffix not in CONFIG:
        patterns.extend((("http", HTTP), ("background", BACKGROUND)))
    if suffix in WEB:
        patterns.append(("api-call", CLIENT))
    previous = ""
    for n, line in enumerate(content.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith(("//", "#", "*", "/*", "<!--")):
            previous = ""
            continue
        if stripped.startswith(("'", '"', "`")) and previous.endswith(("(", ":", "=")):
            line = previous + stripped
        for kind, pattern in patterns:
            for match in pattern.finditer(line):
                entry = next(value for value in match.groups() if value)
                yield "outside" if entry == OUTSIDE else kind, n, entry
        previous = stripped.rstrip()


def git_command(directory, *args):
    return ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull,
            "-C", str(directory), *args]


def git_env():
    # Inherited GIT_DIR, GIT_WORK_TREE, pathspec and trace variables can redirect
    # a read or create a log in a different project. Both readers must see the
    # same user excludes and the filter configuration governing status.
    return {**{k: v for k, v in os.environ.items()
               if not k.startswith("GIT_") or k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")},
            "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": ""}


def git(directory, *args, literal=True):
    try:
        options = ["--literal-pathspecs"] if literal else []
        out = subprocess.run(git_command(directory, *options, *args), env=git_env(),
                             capture_output=True, timeout=8, check=True)
        return os.fsdecode(out.stdout).rstrip("\n")
    except (OSError, subprocess.SubprocessError):
        return None


def path_key(name):
    return unicodedata.normalize("NFC", name.casefold())


def same_entry(actual, indexed):
    try:
        info = actual.lstat()
        if not os.path.samestat(info, indexed.lstat()) or not actual.parent.samefile(indexed.parent):
            return False
        if stat.S_ISREG(info.st_mode) and info.st_nlink > 1 and actual.name != indexed.name:
            # Never list an unselected parent to disambiguate hard links.
            return False
        return True
    except FileNotFoundError:
        return False


def source_name(path):
    return (path.suffix.lower() in SOURCE
            and not re.search(r"\.(?:test|spec|min)\.|(?:Test|IT)\.java$", path.name))


def in_scan(path, start):
    if len(path.parts) < len(start.parts):
        return False
    base = Path(*path.parts[:len(start.parts)])
    if str(base) != str(start) and not same_entry(start, base):
        return False
    tail = path.parts[len(start.parts):]
    return not any(part.startswith(".") for part in tail) and not any(
        part.casefold() in EXCLUDED for part in tail[:-1])


SIDES = ("MERGE_HEAD", "REBASE_HEAD", "CHERRY_PICK_HEAD")


def conflict_directories(top, unmerged, starts):
    """Find the file side's blob at a sibling name that is a tree on the other side."""
    @lru_cache(maxsize=None)
    def siblings(stage, directory):
        for ref in (("HEAD",) if stage == 2 else SIDES):
            scope = "." if directory == Path(".") else directory.as_posix() + "/"
            rows = git(top, "ls-tree", "-z", ref, "--", scope)
            if rows is not None:
                entries = {}
                for row in rows.split("\0"):
                    if row:
                        metadata, name = row.split("\t", 1)
                        _, kind, oid = metadata.split()
                        entries[Path(name).name] = (kind, oid)
                return entries
        return None

    origins = {}
    uncertain = {}
    for name, stages in unmerged.items():
        sides = stages.keys() & {2, 3}
        parent = Path(name).parent
        if len(sides) != 1:
            continue
        if not any((top / parent).is_relative_to(start) for start in starts):
            # A relocated file can only be attributed by inspecting its siblings.
            # A grant for that file alone does not include those siblings.
            uncertain[name] = "scope-boundary"
            continue
        stage = next(iter(sides))
        files = siblings(stage, parent)
        leaf = Path(name).name
        blob = ("blob", stages[stage])
        if files is not None and files.get(leaf) == blob:
            continue
        matches = [key for key, entry in (files or {}).items() if entry == blob]
        other = siblings(3 if stage == 2 else 2, parent)
        directories = {key for key, entry in (other or {}).items() if entry[0] == "tree"}
        if not matches or other is None:
            # stash apply, for example, need not leave a ref for the stashed side.
            uncertain[name] = "unavailable-side"
            if not matches:
                matches = [key for key in directories if leaf.startswith(key + "~")]
        if other is not None:
            matches = [key for key in matches if key in directories]
        if len(matches) > 1:
            prefixed = [key for key in matches if leaf.startswith(key + "~")]
            matches = prefixed or matches
            if len(matches) > 1:
                uncertain.setdefault(name, "duplicate-blob")
        origins[name] = sorted((parent / key).as_posix() for key in matches)
    return origins, uncertain


def index_rows(top, *args):
    cmd = git_command(top, *args)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=git_env()) as proc:
        timer = threading.Timer(8, proc.kill)
        timer.start()
        try:
            tail = b""
            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                *rows, tail = (tail + chunk).split(b"\0")
                yield from rows
            proc.wait()
            if proc.returncode or tail:
                raise OSError("Git 文件清单读取不完整")
        finally:
            timer.cancel()


def ignored_paths(top, names):
    # ls-files --others on a single file can walk its parent. check-ignore
    # accepts a pathname directly (and does not support Git's literal magic).
    if not names:
        return set()
    if len(names) == 1:
        args, data = ["-q", "--", "./" + names[0]], None
    else:
        args = ["--stdin", "-z"]
        data = b"".join(b"./" + os.fsencode(n) + b"\0" for n in names)
    try:
        result = subprocess.run(git_command(top, "check-ignore", *args), input=data,
                                capture_output=True, timeout=8, env=git_env())
    except subprocess.SubprocessError:
        raise OSError("Git 忽略规则读取不完整") from None
    if result.returncode not in (0, 1):
        raise OSError("Git 忽略规则读取不完整")
    if len(names) == 1:
        return set(names) if result.returncode == 0 else set()
    ignored = {os.fsdecode(p).removeprefix("./") for p in result.stdout.split(b"\0") if p}
    if not ignored.issubset(names) or bool(ignored) != (result.returncode == 0):
        raise OSError("Git 忽略规则读取不完整")
    return ignored


def folding_index(top):
    return (sys.platform in ("darwin", "win32")
            and git(top, "config", "--bool", "core.ignorecase") == "true")


def index_specs(names, folding):
    # Preserve case-only renames and distinct index spellings on folding disks.
    if sys.platform == "darwin":
        names = sorted({unicodedata.normalize(form, n) for n in names for form in ("NFC", "NFD")} | set(names))
    if folding and names != ["."]:
        return [":(icase,literal)" + n for n in names], False
    return names, True


def batched_index_rows(top, options, specs):
    """Keep each exact Git query within the Windows command-line limit."""
    def units(args):
        command = subprocess.list2cmdline(args)
        return len(command.encode("utf-16-le", errors="surrogatepass")) // 2

    # CreateProcessW includes the terminating NUL in its 32767-unit limit.
    base = units(git_command(top, *options)) + 1
    used = base
    batch = []
    for spec in specs:
        cost = 1 + units([spec])
        if base + cost > 32767:
            raise OSError("Git 单个路径超过命令行长度限制")
        if used + cost > 32767:
            yield from index_rows(top, *options, *batch)
            batch = []
            used = base
        batch.append(spec)
        used += cost
    if batch:
        yield from index_rows(top, *options, *batch)


def unmerged_paths(top, names):
    """Check only selected paths, including conflicts with unchanged worktree bytes."""
    if not names:
        return set()
    if names == ["."]:
        rows = index_rows(top, "--literal-pathspecs", "ls-files", "-zu", "--", ".")
        return {os.fsdecode(row.split(b"\t", 1)[-1]) for row in rows}
    specs, literal = index_specs(names, folding_index(top))
    options = ["--literal-pathspecs"] if literal else []
    command = ["-c", "core.precomposeunicode=false", *options, "ls-files", "-zu", "--"]
    rows = batched_index_rows(top, command, specs)
    conflicts = defaultdict(set)
    for row in rows:
        name = os.fsdecode(row.split(b"\t", 1)[-1])
        conflicts[path_key(name)].add(name)
    return {actual for actual in names for indexed in conflicts.get(path_key(actual), ())
            if actual == indexed or same_entry(top / actual, top / indexed)}


def git_sources(top, paths, starts):
    """Query one authorized subtree at a time. Never widen to a common parent."""
    wanted = defaultdict(list)
    for path in paths:
        name = path.relative_to(top).as_posix()
        wanted[path_key(name)].append(name)
    found = defaultdict(dict)
    unmerged = defaultdict(dict)
    folding = folding_index(top)
    config = git(top, "config", "--null", "--name-only", "--list")
    # status can run an arbitrary clean filter. Keep worktree evidence but
    # report the dirty state as unknown when that check is unsafe.
    safe_status = (config is not None and not any(key.startswith("filter.") and key.endswith((".clean", ".process"))
                                                  for key in config.split("\0"))
                   and not any(path.lstat().st_nlink > 1 for path in paths))
    dirty = False if safe_status else None
    for start in starts:
        scope = start.relative_to(top).as_posix()
        specs, literal = index_specs([scope], folding)
        options = ["--literal-pathspecs"] if literal else []
        if safe_status and dirty is False:
            status = git(top, "-c", "core.precomposeunicode=false", "status", "-z", "--porcelain",
                         "--no-renames", "--ignore-submodules=all", "--untracked-files=no", "--", *specs,
                         literal=literal)
            dirty = bool(status) if status is not None else None
        indexed = False
        for row in index_rows(top, "-c", "core.precomposeunicode=false", *options, "ls-files",
                              "-tz", "--stage", "--cached", "--", *specs):
            metadata, raw = row[2:].split(b"\t", 1)
            name = os.fsdecode(raw)
            indexed = indexed or name == scope
            state = "tracked"
            if row[:1] == b"M":
                state = "unmerged"
                _, oid, stage = metadata.split()
                unmerged[name][int(stage)] = oid.decode("ascii")
            for actual in wanted.get(path_key(name), ()):
                if actual == name or same_entry(top / actual, top / name):
                    found[actual][name] = state
        if start.is_dir():
            # The final slash makes the whole granted directory Git's traversal prefix.
            directory = scope + "/" if scope != "." else "."
            for raw in index_rows(top, "--literal-pathspecs", "ls-files", "-z", "--others",
                                  "--exclude-standard", "--", directory):
                dirty = True
                name = os.fsdecode(raw)
                for actual in wanted.get(path_key(name), ()):
                    if actual == name or same_entry(top / actual, top / name):
                        found[actual].setdefault(name, "untracked")
        elif start.is_file() and not indexed and not found.get(scope) and not ignored_paths(top, [scope]):
            found[scope][scope] = "untracked"
            dirty = True
    return found, unmerged, dirty


def boundary_gaps(top, starts, unmerged):
    """Look for a file/directory change without asking for relocated siblings."""
    if top in starts:
        return
    side = next((ref for ref in SIDES if git(top, "rev-parse", "--verify", ref)), None)
    if not side and not git(top, "rev-parse", "--verify", "AUTO_MERGE"):
        return

    def tree_path(ref, scope):
        # -t includes only ancestors of the selected path and its own entry.
        rows = git(top, "ls-tree", "-zt", ref, "--", scope)
        if rows is None:
            return None
        return {name: metadata.split()[1] for row in rows.split("\0") if row
                for metadata, name in [row.split("\t", 1)]}

    for start in starts:
        if any((top / name).is_relative_to(start) for name in unmerged):
            continue
        scope = start.relative_to(top).as_posix()
        # A stash apply can leave only AUTO_MERGE. No ref identifies the
        # applied stash, and looking outside this scope is not an option.
        if not side:
            yield start, "unavailable-side"
            continue
        left, right = tree_path("HEAD", scope), tree_path(side, scope)
        if left is None or right is None:
            yield start, "unavailable-side"
        elif any({left.get(key), right.get(key)} == {"tree", "blob"}
                 or (key != scope and left.get(key) != right.get(key)) for key in left.keys() | right.keys()):
            yield start, "scope-boundary"


def linked(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def index_hint(project):
    directory = project / ".codegraph"
    try:
        if linked(directory) or not directory.is_dir():
            return "uninspected"
    except FileNotFoundError:
        return "absent"
    except OSError:
        return "uninspected"
    db = directory / "codegraph.db"
    try:
        if linked(db) or not db.is_file():
            return "uninspected"
        return "database-present" if db.stat().st_size else "directory-only"
    except FileNotFoundError:
        return "directory-only"
    except OSError:
        return "uninspected"


def scan(project, scopes, term, limit, max_files, summary=False):
    root = Path(project).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("项目路径必须是目录")
    starts = []
    missing = set()
    for scope in scopes or ["."]:
        part = Path(scope)
        if part.is_absolute() or ".." in part.parts:
            raise ValueError("范围必须是项目内的相对路径")
        target = root / part
        parent = root
        for component in part.parts:
            parent = parent / component
            try:
                if linked(parent):
                    raise ValueError("扫描范围不能经过符号链接")
            except FileNotFoundError:
                break
        if not target.exists():
            missing.add(target)
        elif not (target.is_file() or target.is_dir()):
            raise ValueError("扫描范围必须是文件或目录")
        starts.append(target)
    # Scan nested/overlapping requested ranges only once.
    starts = [p for p in sorted(set(starts)) if not set(p.parents).intersection(starts)]
    hidden_scopes = set()
    report = {"match": term,
              "limit": limit, "maxFiles": max_files, "scannedFiles": 0, "matchedCandidates": 0,
              "fileBudgetReached": False, "repositories": {}, "candidates": [],
              "warnings": [], "incomplete": False, "excludedDirectories": sorted(EXCLUDED),
              "limitations": "Git 仓扫描索引跟踪和非忽略的未跟踪源码（均读取工作树内容）；非 Git 项目扫描本地源码。动态注册、隐藏目录、依赖、生成物和测试未覆盖。权限、部署、用户结果需另行核对。",
              "indexLimitations": "仅整仓获准时检查本地索引是否存在。dirty 只反映所选范围。选区外移位的冲突路径无法核实。查询结果须与当前工作树核对。"}
    owners = {}
    samples = {}
    grants = defaultdict(set)

    def repo(path):
        if path not in owners:
            if path == root or (path / ".git").exists():
                key = path.relative_to(root).as_posix()
                top = git(path, "rev-parse", "--show-toplevel")
                project_path = Path(top) if top else path
                scope = "tracked-and-unignored" if top else "filesystem"
                if not top and any((folder / ".git").exists() for folder in (path, *path.parents)):
                    scope = "git-unavailable"
                    report["warnings"].append({"path": key, "message": "无法核对 Git 忽略范围，已跳过该仓"})
                    report["incomplete"] = True
                report["repositories"][key] = {
                    "head": git(path, "rev-parse", "--verify", "HEAD") if top else None,
                    "dirty": None, "scannedFiles": 0,
                    "sourceScope": scope, "scannedBySource": Counter(), "excludedByGit": 0,
                    "ambiguousGitPaths": 0, "unmergedGitPaths": 0,
                    "countsByKind": Counter(), "codegraph": {"projectPath": str(project_path),
                        "indexHint": "uninspected", "queries": []}}
                samples[key] = {}
                owners[path] = key
            else:
                owners[path] = repo(path.parent)
        return owners[path]

    def walk_error(error):
        report["warnings"].append({"path": str(error.filename), "message": "目录无法读取"})
        report["incomplete"] = True

    def files(start):
        if start.is_file():
            yield start
            return
        for current, dirs, names in os.walk(start, onerror=walk_error):
            base = Path(current)
            if ".git" in dirs or ".git" in names:
                owner = repo(base)
                per_repo.setdefault(owner, [])
                grants[owner].add(base)
            dirs[:] = [name for name in sorted(dirs) if not name.startswith(".")
                       and name.casefold() not in EXCLUDED and not linked(base / name)]
            for name in sorted(names):
                if not name.startswith("."):
                    yield base / name

    attempted = 0

    def source_paths(start):
        nonlocal attempted
        for path in files(start):
            if not source_name(path):
                # Retain names of explicitly covered documents for references.
                # They never consume a source scan, read or candidate.
                suffix = path.suffix.lower()
                if suffix not in SOURCE and (suffix in TEXT_TYPES or suffix in ATTACHMENTS):
                    yield path
                continue
            if attempted >= max_files:
                report["fileBudgetReached"] = report["incomplete"] = True
                return
            attempted += 1
            yield path

    per_repo = defaultdict(list)
    for start in sorted(set(starts) | missing):
        owner = repo(start if start.is_dir() else start.parent)
        per_repo.setdefault(owner, [])
        grants[owner].add(start)
    for start in starts:
        if start in missing:
            continue
        for path in source_paths(start):
            per_repo[repo(path.parent)].append(path)
        if report["fileBudgetReached"]:
            break

    counts = Counter()
    granted, ready = set(), []
    needle = term.casefold()
    for owner, paths in per_repo.items():
        repository = report["repositories"][owner]
        top = Path(repository["codegraph"]["projectPath"])
        selected = sorted(grants[owner])
        if top in selected:
            repository["codegraph"]["indexHint"] = index_hint(top)
        if repository["sourceScope"] == "git-unavailable":
            continue
        membership = None
        if repository["sourceScope"] == "tracked-and-unignored":
            try:
                membership, unmerged, repository["dirty"] = git_sources(top, paths, selected)
                origins, uncertain = conflict_directories(top, unmerged, selected)
                conflicts = {key for origins in membership.values() for key, state in origins.items()
                             if state == "unmerged"}
                directory_conflicts = []
                unresolved_origins = []
                for name in sorted(unmerged):
                    path = top / name
                    raw_in_scope = any(in_scan(path, start) for start in starts)
                    candidates = origins.get(name, [])
                    for original in candidates:
                        logical = top / original
                        if raw_in_scope or any(in_scan(logical, s) or in_scan(s, logical) for s in starts):
                            if name not in uncertain:
                                directory_conflicts.append({"gitPath": name, "possibleDirectory": original})
                            conflicts.add(name)
                            missing.difference_update([s for s in missing if in_scan(logical, s) or in_scan(s, logical)])
                    if (raw_in_scope and (source_name(path) or name in uncertain)) or path in starts:
                        conflicts.add(name)
                    if uncertain.get(name) == "unavailable-side" or (name in uncertain and name in conflicts):
                        conflicts.add(name)
                        detail = {"gitPath": name, "scope": Path(name).parent.as_posix(), "reason": uncertain[name],
                                  "possibleDirectories": candidates[:8], "possibleDirectoryCount": len(candidates)}
                        if uncertain[name] == "unavailable-side":
                            absent = [s for s in missing if in_scan(s, path.parent) or in_scan(path.parent, s)]
                            if absent:
                                detail["unverifiedMissingScopes"] = sorted(s.relative_to(root).as_posix() for s in absent)
                                missing.difference_update(absent)
                        unresolved_origins.append(detail)
                    if name in conflicts:
                        missing.difference_update([start for start in missing if in_scan(path, start)])
                if conflicts:
                    report["incomplete"] = True
                    repository["unmergedGitPaths"] = len(conflicts)
                    report["warnings"].append({"path": owner, "gitPaths": sorted(conflicts)[:8],
                                               "gitPathCount": len(conflicts),
                                               "message": "扫描范围内的 Git 合并冲突尚未解决，相关路径已跳过"})
                    if directory_conflicts:
                        report["warnings"][-1]["fileDirectoryConflicts"] = directory_conflicts[:8]
                        report["warnings"][-1]["message"] += "。关联目录依据文件侧索引对象和另一侧提交树，目录内的入口需在解决冲突后复核"
                    if unresolved_origins:
                        report["warnings"][-1]["uncertainAttributions"] = unresolved_origins[:8]
                        report["warnings"][-1]["message"] += "。冲突的原路径未能唯一核实，请按所列目录范围和索引路径复核"
                for start, reason in boundary_gaps(top, selected, unmerged):
                    report["incomplete"] = True
                    scope = start.relative_to(root).as_posix()
                    detail = {"scope": scope, "reason": reason}
                    if start in missing:
                        detail["unverifiedMissingScopes"] = [scope]
                        missing.remove(start)
                    report["warnings"].append({"path": scope, "uncertainAttributions": [detail],
                                               "message": "合并期间无法在所选范围内核实文件与目录冲突的归属，解决后请复扫"})
                if repository["dirty"] is None:
                    report["incomplete"] = True
                    report["warnings"].append({"path": owner, "message": "无法安全核对所选范围的 Git 修改状态"})
            except OSError:
                report["incomplete"] = True
                report["warnings"].append({"path": owner, "message": "无法核对 Git 文件范围，已跳过该仓"})
                repository["sourceScope"] = "git-unavailable"
                continue
        if membership is not None:
            hidden_scopes.update(p for p in set(paths).intersection(selected)
                                 if not membership.get(p.relative_to(top).as_posix()))
        for path in paths:
            if membership is not None:
                origins = membership.get(path.relative_to(top).as_posix(), {})
                if len(origins) != 1 or "unmerged" in origins.values():
                    continue
            granted.add(path)
        ready.append((owner, paths, top, membership))

    @lru_cache(maxsize=None)
    def allowed_path(path):
        if path not in granted:
            return False
        try:
            _, info = checked_path(root, path.relative_to(root).as_posix())
            return bool(info and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                        and info.st_mode & 0o444)
        except (OSError, ValueError):
            return False

    def selected_source(ref):
        return allowed_path(json_source_path(root, ref))

    # Resolve project-relative JSON sources only after all selected checkouts
    # have passed their own index, conflict and ignore checks.
    for owner, paths, top, membership in ready:
        repository = report["repositories"][owner]

        def allowed(ref):
            return bool(ref and allowed_path(top / ref.partition("/")[2]))

        for path in paths:
            if not source_name(path):
                continue
            relative = path.relative_to(root).as_posix()
            name = path.relative_to(top).as_posix()
            source, git_name = "filesystem", name
            if membership is not None:
                origins = membership.get(name)
                if not origins:
                    repository["excludedByGit"] += 1
                    continue
                if "unmerged" in origins.values():
                    continue
                tracked = [key for key, state in origins.items() if state == "tracked"]
                # Exact spelling alone cannot select a blob when multiple index entries share a disk file.
                choices = tracked or ([name] if name in origins else list(origins))
                if len(choices) != 1:
                    report["incomplete"] = True
                    repository["ambiguousGitPaths"] += 1
                    report["warnings"].append({"path": relative, "gitPaths": sorted(choices)[:8],
                                               "gitPathCount": len(choices),
                                               "message": "工作树文件对应多个 Git 原件，已跳过该文件"})
                    continue
                git_name = choices[0]
                source = origins[git_name]
            spelling = {"gitPath": git_name} if git_name != name else {}
            info = path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
                report["incomplete"] = True
                report["warnings"].append({"path": relative, "message": "硬链接文件未读取"})
                continue
            text = read_candidate(root, relative, report)
            if text is None:
                continue
            repository["scannedFiles"] += 1
            repository["scannedBySource"][source] += 1
            report["scannedFiles"] += 1
            digest = None
            path_matches = needle in relative.casefold()
            for kind, line, entry in matches(Path(relative), text, selected=selected_source):
                if outside_reference("repo/" + name, entry, allowed):
                    kind, entry = "outside", OUTSIDE
                if not path_matches and needle not in entry.casefold():
                    continue
                counts[kind] += 1
                repository["countsByKind"][kind] += 1
                report["matchedCandidates"] += 1
                if kind not in samples[owner]:
                    samples[owner][kind] = {"kind": kind, "entry": entry, "path": relative,
                                             "line": line, "repository": owner, "sourceState": source, **spelling}
                if not summary and len(report["candidates"]) < limit:
                    if digest is None:
                        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
                    report["candidates"].append({"kind": kind, "entry": entry, "path": relative,
                                                 "line": line, "repository": owner, "sourceState": source,
                                                 "utf8TextSha256": digest, **spelling})
    if missing:
        raise ValueError("扫描范围不存在，且未核实到该路径的 Git 合并冲突：" +
                         "、".join(str(path.relative_to(root)) for path in sorted(missing)))
    report["scopes"] = [OUTSIDE if p in hidden_scopes else p.relative_to(root).as_posix() for p in starts]
    report["countsByKind"] = dict(sorted(counts.items()))
    # Give each checkout its own prompts even when the global detail limit is small.
    groups = list(samples.values())
    for owner, findings in samples.items():
        graph = report["repositories"][owner]["codegraph"]
        if graph["indexHint"] == "database-present":
            for sample in findings.values():
                file = root / sample["path"]
                query = file.relative_to(graph["projectPath"]).as_posix()
                if query not in graph["queries"] and len(graph["queries"]) < 3:
                    graph["queries"].append(query)
    if summary:
        for i in range(max((len(group) for group in groups), default=0)):
            for group in groups:
                if i < len(group) and len(report["candidates"]) < limit:
                    report["candidates"].append(list(group.values())[i])
        report["warningCount"] = len(report["warnings"])
        report["warnings"] = report["warnings"][:3]
        del report["excludedDirectories"]
    report["omittedCandidates"] = report["matchedCandidates"] - len(report["candidates"])
    return report


def positive(value):
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("需填写正整数")
    return parsed


def main():
    parser = console["ConsoleParser"](description=__doc__)
    parser.add_argument("--project", default=".", help="项目或多仓工作区")
    parser.add_argument("--scope", action="append", help="项目内源码目录或文件，可重复")
    parser.add_argument("--match", default="", help="按候选入口或源文件路径过滤（不区分大小写）")
    parser.add_argument("--limit", type=positive, help="最多展示的候选条数（默认明细 200、摘要 12）")
    parser.add_argument("--max-files", type=positive, default=4000, help="最多检查的源码路径数，含 Git 范围过滤")
    parser.add_argument("--summary", action="store_true", help="按仓与入口类型各取代表来源，输出精简 JSON")
    args = parser.parse_args()
    try:
        result = scan(args.project, args.scope, args.match, args.limit or (12 if args.summary else 200),
                      args.max_files, args.summary)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
    console["print_json"](result)


if __name__ == "__main__":
    main()
