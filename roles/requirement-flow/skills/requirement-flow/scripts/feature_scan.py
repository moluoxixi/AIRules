"""Read-only inventory of source entry points. Findings are leads for business investigation."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

sys.dont_write_bytecode = True  # A read-only scan can run from the project's installed skill.
from workflow_conflicts import read_candidate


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
    if path.suffix in WEB | CONFIG:
        if ROUTE_FILE.search(path.as_posix()) or "<Route " in content:
            patterns.append(("route", UI))
        patterns.append(("menu", MENU))
    if path.suffix not in CONFIG:
        patterns.extend((("http", HTTP), ("background", BACKGROUND)))
    if path.suffix in WEB:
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


def git(directory, *args):
    try:
        out = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
                              "-C", str(directory), *args],
                             capture_output=True, timeout=8, check=True)
        return os.fsdecode(out.stdout).strip()
    except (OSError, subprocess.SubprocessError):
        return None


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
    for scope in scopes or ["."]:
        part = Path(scope)
        if part.is_absolute() or ".." in part.parts:
            raise ValueError("范围必须是项目内的相对路径")
        target = root / part
        if any(linked(parent) for parent in [target, *target.parents] if parent.is_relative_to(root)):
            raise ValueError("扫描范围不能经过符号链接")
        if not (target.is_file() or target.is_dir()):
            raise ValueError("扫描范围必须是文件或目录")
        starts.append(target)
    # Scan nested/overlapping requested ranges only once.
    starts = [p for p in sorted(set(starts)) if not set(p.parents).intersection(starts)]
    report = {"scopes": [p.relative_to(root).as_posix() for p in starts], "match": term,
              "limit": limit, "maxFiles": max_files, "scannedFiles": 0, "matchedCandidates": 0,
              "fileBudgetReached": False, "repositories": {}, "candidates": [],
              "warnings": [], "incomplete": False, "excludedDirectories": sorted(EXCLUDED),
              "limitations": "仅列出源码中可识别的静态入口；覆盖指定范围的本地文件。动态注册、隐藏目录、依赖、生成物和测试未覆盖。权限、部署、用户结果需另行核对。",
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
                report["repositories"][key] = {
                    "head": git(path, "rev-parse", "--verify", "HEAD") if top else None,
                    "dirty": bool(status) if status is not None else None, "scannedFiles": 0,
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
            dirs[:] = [name for name in sorted(dirs) if not name.startswith(".")
                       and name.casefold() not in EXCLUDED and not linked(base / name)]
            for name in sorted(names):
                if not name.startswith("."):
                    yield base / name

    counts = Counter()
    attempted = 0
    needle = term.casefold()
    for start in starts:
        repo(start if start.is_dir() else start.parent)
        for path in files(start):
            if path.suffix not in SOURCE or re.search(r"\.(?:test|spec|min)\.|(?:Test|IT)\.java$", path.name):
                continue
            if attempted >= max_files:
                report["fileBudgetReached"] = True
                report["incomplete"] = True
                break
            attempted += 1
            relative = path.relative_to(root).as_posix()
            text = read_candidate(root, relative, report)
            if text is None:
                continue
            owner = repo(path.parent)
            repository = report["repositories"][owner]
            repository["scannedFiles"] += 1
            report["scannedFiles"] += 1
            digest = None
            path_matches = needle in relative.casefold()
            for kind, line, name in matches(Path(relative), text):
                if not path_matches and needle not in name.casefold():
                    continue
                counts[kind] += 1
                repository["countsByKind"][kind] += 1
                report["matchedCandidates"] += 1
                if kind not in samples[owner]:
                    samples[owner][kind] = {"kind": kind, "entry": name, "path": relative,
                                             "line": line, "repository": owner}
                if not summary and len(report["candidates"]) < limit:
                    if digest is None:
                        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
                    report["candidates"].append({"kind": kind, "entry": name, "path": relative,
                                                 "line": line, "repository": owner,
                                                 "utf8TextSha256": digest})
        if report["fileBudgetReached"]:
            break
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".", help="项目或多仓工作区")
    parser.add_argument("--scope", action="append", help="项目内源码目录或文件，可重复")
    parser.add_argument("--match", default="", help="按候选入口或源文件路径过滤（不区分大小写）")
    parser.add_argument("--limit", type=positive, help="最多展示的候选条数（默认明细 200、摘要 12）")
    parser.add_argument("--max-files", type=positive, default=4000, help="最多检查的源码文件数")
    parser.add_argument("--summary", action="store_true", help="按仓与入口类型各取代表来源，输出精简 JSON")
    args = parser.parse_args()
    try:
        result = scan(args.project, args.scope, args.match, args.limit or (12 if args.summary else 200),
                      args.max_files, args.summary)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
