"""Read-only inventory of source entry points. Findings are leads for business investigation."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading
import unicodedata

sys.dont_write_bytecode = True  # A read-only scan can run from the project's installed skill.
from workflow_conflicts import console, read_candidate


SOURCE = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".vue", ".java", ".kt", ".py", ".go",
          ".json", ".yaml", ".yml"}
EXCLUDED = {"node_modules", "vendor", "target", "build", "dist", "out", "coverage", "generated",
            "__pycache__", "work", "artifacts", "docs", "__tests__", "tests", "test", "fixtures",
            "__mocks__", "mock", "mocks", "ui-delivery-mock", "cr-reports", "public"}
# Emit only route/identifier literals, never a whole line containing headers or credentials.
LITERAL = r"""["'`]([\w./:{}*$/\-]{1,220})["'`]"""
UI = re.compile(r"(?:\bpath\s*[:=]\s*|[\"']path[\"']\s*:\s*)" + LITERAL)
MENU = re.compile(r"""(?:\b(?:resCode|menuCode)|["'](?:resCode|menuCode)["'])\s*:\s*""" + LITERAL)
HTTP = re.compile(r"""(?:@(?:RequestMapping|GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping)\(\s*(?:(?:path|value)\s*=\s*)?|(?:\b(?:app|router|server)\.(?:get|post|put|patch|delete|route)|@(?:Get|Post|Put|Patch|Delete))\(\s*)""" + LITERAL, re.I)
CLIENT = re.compile(r"""(?:\burl\s*:\s*|\b(?:request|fetch|axios\.(?:get|post|put|delete|patch))\s*(?:<[^()\n]{1,100}>)?\(\s*)""" + LITERAL)
BACKGROUND = re.compile(r"@((?:Scheduled|XxlJob|KafkaListener|RabbitListener|RocketMQMessageListener|SqsListener))\b|\bclass\s+(\w+(?:JobHandler|Consumer))\b")
ROUTE_FILE = re.compile(r"router|route|menu|navigation|(?:^|/)pages\.json$|(?:^|/)app\.json$", re.I)
WEB = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".vue"}
CONFIG = {".json", ".yaml", ".yml"}


def matches(path, content):
    patterns = []
    suffix = path.suffix.lower()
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
                yield kind, n, next(value for value in match.groups() if value)
        previous = stripped.rstrip()


def git_command(directory, *args):
    return ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(directory), *args]


def git(directory, *args):
    try:
        out = subprocess.run(git_command(directory, *args), capture_output=True, timeout=8, check=True)
        return os.fsdecode(out.stdout).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def path_key(name):
    return unicodedata.normalize("NFC", name.casefold())


def same_entry(actual, indexed):
    try:
        info = actual.lstat()
        if not os.path.samestat(info, indexed.lstat()) or not actual.parent.samefile(indexed.parent):
            return False
        if info.st_nlink > 1 and actual.name != indexed.name:
            # Two differently spelled hard links can share an inode on a case-sensitive filesystem.
            return not {actual.name, indexed.name}.issubset(os.listdir(actual.parent))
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


def conflict_directories(top, unmerged, starts):
    """Find the file side's blob at a sibling name that is a tree on the other side."""
    @lru_cache(maxsize=None)
    def siblings(stage, directory):
        for ref in (("HEAD",) if stage == 2 else ("MERGE_HEAD", "REBASE_HEAD", "CHERRY_PICK_HEAD")):
            tree = ref if directory == Path(".") else f"{ref}:{directory.as_posix()}"
            rows = git(top, "ls-tree", "-z", tree)
            if rows is not None:
                entries = {}
                for row in rows.split("\0"):
                    if row:
                        metadata, name = row.split("\t", 1)
                        _, kind, oid = metadata.split()
                        entries[name] = (kind, oid)
                return entries
        return None

    origins = {}
    uncertain = {}
    for name, stages in unmerged.items():
        sides = stages.keys() & {2, 3}
        parent = Path(name).parent
        if len(sides) != 1 or not any(in_scan(top / parent, start) or in_scan(start, top / parent)
                                      for start in starts):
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


def git_sources(top, paths):
    """Match the checkout's bounded input set against Git's own spelling of file names."""
    wanted = defaultdict(list)
    for path in paths:
        name = path.relative_to(top).as_posix()
        wanted[path_key(name)].append(name)
    found = defaultdict(dict)
    unmerged = defaultdict(dict)
    # A literal filename pathspec misses e.g. Routes.ts after a case-only rename on macOS.
    # Stream Git's names once per repository and keep only matches for the requested inputs.
    # All index entries are needed: a rename/delete conflict may have no worktree file.
    cmd = git_command(top, "ls-files", "-tz", "--stage", "--cached", "--others", "--exclude-standard")
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        timer = threading.Timer(8, proc.kill)
        timer.start()
        try:
            tail = b""
            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                *rows, tail = (tail + chunk).split(b"\0")
                for row in rows:
                    tag, payload = row[:1], row[2:]
                    # Only untracked rows omit the index metadata preceding the first tab.
                    metadata, raw = (b"", payload) if tag == b"?" else payload.split(b"\t", 1)
                    name = os.fsdecode(raw)
                    if tag == b"M":
                        state = "unmerged"
                        _, oid, stage = metadata.split()
                        unmerged[name][int(stage)] = oid.decode("ascii")
                    else:
                        state = "untracked" if tag == b"?" else "tracked"
                    for actual in wanted.get(path_key(name), ()):
                        if actual != name and not same_entry(top / actual, top / name):
                            continue
                        previous = found[actual].get(name)
                        if previous != "unmerged" and (previous != "tracked" or state == "unmerged"):
                            found[actual][name] = state
            proc.wait()
            if proc.returncode or tail:
                raise OSError("Git 文件清单读取不完整")
        finally:
            timer.cancel()
    return found, unmerged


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
        for parent in [target, *target.parents]:
            if not parent.is_relative_to(root):
                break
            try:
                if linked(parent):
                    raise ValueError("扫描范围不能经过符号链接")
            except FileNotFoundError:
                continue
        if not target.exists():
            missing.add(target)
        elif not (target.is_file() or target.is_dir()):
            raise ValueError("扫描范围必须是文件或目录")
        starts.append(target)
    # Scan nested/overlapping requested ranges only once.
    starts = [p for p in sorted(set(starts)) if not set(p.parents).intersection(starts)]
    report = {"scopes": [p.relative_to(root).as_posix() for p in starts], "match": term,
              "limit": limit, "maxFiles": max_files, "scannedFiles": 0, "matchedCandidates": 0,
              "fileBudgetReached": False, "repositories": {}, "candidates": [],
              "warnings": [], "incomplete": False, "excludedDirectories": sorted(EXCLUDED),
              "limitations": "Git 仓扫描索引跟踪和非忽略的未跟踪源码（均读取工作树内容）；非 Git 项目扫描本地源码。动态注册、隐藏目录、依赖、生成物和测试未覆盖。权限、部署、用户结果需另行核对。",
              "indexLimitations": "indexHint 仅检查本地索引文件是否存在。查询结果须与当前检出核对，未提交修改尤其可能与索引不同。"}
    owners = {}
    samples = {}

    def repo(path):
        if path not in owners:
            if path == root or (path / ".git").exists():
                key = path.relative_to(root).as_posix()
                top = git(path, "rev-parse", "--show-toplevel")
                project_path = Path(top) if top else path
                status = git(path, "status", "--porcelain", "--untracked-files=normal") if top else None
                scope = "tracked-and-unignored" if top else "filesystem"
                if not top and any((folder / ".git").exists() for folder in (path, *path.parents)):
                    scope = "git-unavailable"
                    report["warnings"].append({"path": key, "message": "无法核对 Git 忽略范围，已跳过该仓"})
                    report["incomplete"] = True
                report["repositories"][key] = {
                    "head": git(path, "rev-parse", "--verify", "HEAD") if top else None,
                    "dirty": bool(status) if status is not None else None, "scannedFiles": 0,
                    "sourceScope": scope, "scannedBySource": Counter(), "excludedByGit": 0,
                    "ambiguousGitPaths": 0, "unmergedGitPaths": 0,
                    "countsByKind": Counter(), "codegraph": {"projectPath": str(project_path),
                        "indexHint": index_hint(project_path), "queries": []}}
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
                per_repo.setdefault(repo(base), [])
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
                continue
            if attempted >= max_files:
                report["fileBudgetReached"] = report["incomplete"] = True
                return
            attempted += 1
            yield path

    per_repo = defaultdict(list)
    for start in sorted(set(starts) | missing):
        per_repo.setdefault(repo(start if start.is_dir() else start.parent), [])
    for start in starts:
        if start in missing:
            continue
        for path in source_paths(start):
            per_repo[repo(path.parent)].append(path)
        if report["fileBudgetReached"]:
            break

    counts = Counter()
    needle = term.casefold()
    for owner, paths in per_repo.items():
        repository = report["repositories"][owner]
        top = Path(repository["codegraph"]["projectPath"])
        if repository["sourceScope"] == "git-unavailable":
            continue
        membership = None
        if repository["sourceScope"] == "tracked-and-unignored":
            try:
                membership, unmerged = git_sources(top, paths)
                origins, uncertain = conflict_directories(top, unmerged, starts)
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
            except OSError:
                report["incomplete"] = True
                report["warnings"].append({"path": owner, "message": "无法核对 Git 文件范围，已跳过该仓"})
                repository["sourceScope"] = "git-unavailable"
                continue
        for path in paths:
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
            text = read_candidate(root, relative, report)
            if text is None:
                continue
            repository["scannedFiles"] += 1
            repository["scannedBySource"][source] += 1
            report["scannedFiles"] += 1
            digest = None
            path_matches = needle in relative.casefold()
            for kind, line, entry in matches(Path(relative), text):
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
