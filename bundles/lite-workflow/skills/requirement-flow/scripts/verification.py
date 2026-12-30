"""Resolve local callers without importing project code. Prove only narrow, read-only query diffs."""
import ast
from collections import defaultdict
import os
from pathlib import Path, PurePosixPath
import posixpath
import re


WEB = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".vue"}
TOKENS = re.compile(r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|[\w$]+|[^\s]""")


def python_imports(name, content, modules):
    try:
        tree = ast.parse(content, filename=name)
    except (ValueError, SyntaxError, RecursionError):
        # Incomplete sources still need the simple import edges that can be read.
        tree = ast.Module(body=[], type_ignores=[])
        for line in content.splitlines():
            if line.lstrip().startswith(("from ", "import ")):
                try:
                    tree.body.extend(ast.parse(line.lstrip()).body)
                except (ValueError, SyntaxError, RecursionError):
                    continue
    parent = PurePosixPath(name).parts[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                if node.level > len(parent) + 1:
                    continue
                base = ".".join((*parent[:len(parent) - node.level + 1], base)).rstrip(".")
            names = [base, *((base + "." + a.name).lstrip(".") for a in node.names)]
        else:
            continue
        for key in names:
            while key:
                yield from modules.get(key, ())
                key = key.rpartition(".")[0]


def web_imports(name, content, files):
    previous = before = None
    for match in TOKENS.finditer(content):
        token = match[0]
        if token.startswith(("//", "/*")):
            continue
        if (token[0] in "'\"" and (previous in ("from", "import")
                or previous == "(" and before in ("require", "import"))):
            spec = re.split(r"[?#]", token[1:-1])[0]
            if spec.startswith(("./", "../", "/")):
                path = posixpath.normpath(posixpath.join(posixpath.dirname(name), spec)).lstrip("/")
                possible = {path, *(path + ext for ext in WEB), *(path + "/index" + ext for ext in WEB)}
                if path.endswith((".js", ".mjs", ".cjs", ".jsx")):
                    possible.update(path.rsplit(".", 1)[0] + ext for ext in (".ts", ".tsx", ".mts", ".cts"))
                yield from possible & files
        before, previous = previous, token


def callers(project, writes, reader):
    suffixes = {PurePosixPath(name).suffix for name in writes}
    include = (WEB if suffixes & WEB else set()) | ({".py"} & suffixes)
    if not include:
        return set()
    files = set(writes)
    excluded = reader["BLOCKED_PARTS"] | {".requirements", "__pycache__", ".venv", "venv", "vendor", "dist", "build"}
    for root, dirs, entries in os.walk(project):
        dirs[:] = [d for d in dirs if d.lower() not in excluded and not d.lower().startswith(".env")
                   and not (Path(root) / d).is_symlink()]
        for entry in entries:
            path = Path(root) / entry
            if path.suffix in include and not path.is_symlink() and path.is_file():
                files.add(path.relative_to(project).as_posix())
    modules = defaultdict(set)
    for name in files:
        if name.endswith(".py"):
            parts = PurePosixPath(name[:-3]).parts
            if parts[-1] == "__init__":
                parts = parts[:-1]
            # Source roots (e.g. src/) are not necessarily on this interpreter's sys.path.
            for i in range(len(parts)):
                modules[".".join(parts[i:])].add(name)
    reverse = defaultdict(set)
    for name in files - writes:
        content = reader["read_source_bytes"](project, name, attachment=True).decode("utf-8-sig", "replace")
        imports = python_imports(name, content, modules) if name.endswith(".py") else web_imports(name, content, files)
        for dependency in imports:
            reverse[dependency].add(name)
    seen, pending = set(writes), list(writes)
    while pending:
        for name in reverse[pending.pop()] - seen:
            seen.add(name)
            pending.append(name)
    return seen - writes


def query_base(project, rd, git):
    files = rd.get("files", [])
    if len(files) != 1 or not files[0].endswith(".py") or rd.get("inputs"):
        return None
    try:
        if Path(git(project, "rev-parse", "--show-toplevel")).resolve() != project.resolve():
            return None
        revision = git(project, "rev-parse", "--verify", "HEAD")
        if not git(project, "status", "--porcelain", "-z", "-uall", "--", ".", ":(exclude).requirements/**"):
            git(project, "cat-file", "-e", revision + ":" + files[0])
            return revision
    except (OSError, ValueError):
        pass  # No verifiable clean Git base means code review is necessary.


def filter_shape(name, text):
    # Only inclusive/exclusive range bounds in a pure list filter can vary. No new API, calls or writes.
    module = ast.parse(text)
    if len(module.body) != 1 or not isinstance(module.body[0], ast.FunctionDef):
        return None
    fn = module.body[0]
    if (fn.decorator_list or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return)
            or not isinstance(fn.body[0].value, ast.ListComp)
            or re.search(r"auth|access|acl|permission|privilege|policy|role|tenant|owner|admin|session|token|"
                         r"grant|allow|deny|security|identity|scope|权限|授权|鉴权|角色|租户", name + " " + text, re.I)):
        return None
    comp = fn.body[0].value
    if (len(comp.generators) != 1 or comp.generators[0].is_async
            or not isinstance(comp.elt, ast.Name) or not isinstance(comp.generators[0].target, ast.Name)
            or comp.elt.id != comp.generators[0].target.id
            or not isinstance(comp.generators[0].iter, ast.Name)):
        return None
    params = {arg.arg for arg in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)}
    if (not comp.generators[0].ifs or comp.generators[0].iter.id not in params
            or any(isinstance(node, (ast.Call, ast.NamedExpr, ast.Await, ast.Yield)) for node in ast.walk(fn))):
        return None
    for predicate in comp.generators[0].ifs:
        for node in ast.walk(predicate):
            if not isinstance(node, (ast.Name, ast.Load, ast.Constant, ast.Subscript, ast.BoolOp, ast.And, ast.Or,
                                     ast.Compare, ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
                return None
            if isinstance(node, ast.Name) and node.id not in params | {comp.elt.id}:
                return None
            if isinstance(node, ast.Compare):
                if not all(isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for op in node.ops):
                    return None
                node.ops = [ast.Lt() if isinstance(op, (ast.Lt, ast.LtE)) else ast.Gt() for op in node.ops]
    return ast.dump(module)


def safe_query(project, rd, git, reader):
    base = rd.get("queryBase")
    if not base or rd.get("batch") or rd.get("impact") != "query":
        return False
    try:
        names = {file["source"] for file in rd["candidate"]["files"]}
        if len(names) != 1 or names != set(rd["files"]) or rd.get("inputs"):
            return False
        name = next(iter(names))
        paths = ("--", ".", ":(exclude).requirements/**")
        diff = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", "-z", base)
        changed = set(git(project, *diff, *paths).split("\0")) - {""}
        staged = set(git(project, *diff, "--cached", *paths).split("\0")) - {""}
        if (changed != names or not staged <= names or staged and git(project, "diff", "--name-only", "-z", *paths)
                or git(project, "ls-files", "--others", "--exclude-standard", "-z", *paths)
                or git(project, *diff, "--diff-filter=ACDRTUXB", *paths) or callers(project, names, reader)):
            return False
        before = git(project, "show", "--no-textconv", base + ":" + name)
        after = reader["read_source_bytes"](project, name).decode("utf-8-sig")
        shape = filter_shape(name, before)
        return bool(shape and shape == filter_shape(name, after))
    except (OSError, SyntaxError, ValueError, RecursionError):
        return False
