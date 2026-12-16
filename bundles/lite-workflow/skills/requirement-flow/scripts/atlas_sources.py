"""Selected local inputs for the in-memory business map, independent of legacy discovery."""
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import threading

from feature_scan import (EXCLUDE, FILE_TOKEN, HTTP, LINE_PIN, OUTSIDE, git_command, git_env, ignored_paths,
                          json_source_path, matches, outside_reference, resolve_local, selected_json, unmerged_paths)
from panorama import parse_json, reference_href
from reader import (ATTACHMENTS, MARKDOWN, MAX_DOCUMENTS, TEXT_TYPES, ReaderError,
                    checked_path, link_target, path_parts, read_source_bytes, source_bytes)

LIMIT = 32 * 1024 * 1024
PROJECT_MODEL = PurePosixPath(".requirements/panorama/model.json")
ID = re.compile(r"[A-Za-z][a-zA-Z0-9_.-]{0,63}")
LOCAL_PATH = re.compile(r"/(?:Users|home|private|var|tmp|Volumes)/|[a-zA-Z]:[\\/]|file://|\.\.[\\/]")
# FILE_TOKEN may stop inside a pin. Allow the full LINE_PIN at a prose boundary,
# then let lookup validate the entire match. A colon before whitespace ends a citation.
WHOLE_FILE = re.compile(
    FILE_TOKEN.pattern + r"(?:" + LINE_PIN.pattern.removesuffix("$") + r")?"
    r"(?![a-zA-Z0-9_/%\\#-]|\.[\w./\\%-]|:\S)", FILE_TOKEN.flags)
LOST = "资料权限、位置或版本已变化，已停止显示。恢复后请重新选择来源并核对版本。"
# Keep identities, coverage and independently checkable children of an
# unavailable record. Its prose and pins must never reach a saved guide.
RELATIONS = {
    "id", "source", "kind", "target", "targets", "task", "tasks", "case", "round", "version", "revision",
    "feature", "features", "requirements", "clauses", "evidence", "refs", "versions", "design", "product",
    "implementations", "steps", "changes", "scope", "results", "contexts", "rounds", "drafts", "proof",
    "reviews", "solutions", "prd", "ui", "origin", "dependencies", "records", "files", "checks", "milestones",
}


def digest(value):
    if not isinstance(value, bytes):
        value = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(value).hexdigest()


def mapping(arguments):
    result = {}
    for argument in arguments:
        key, sep, value = argument.partition("=")
        if not sep or not value or not ID.fullmatch(key) or key in result:
            raise ValueError("请按 --source 唯一代号=所选文件或目录 指定每个来源。")
        result[key] = value
    return result


def git(directory, *args):
    # No repo-wide inventory, refresh, filters, hooks, or index writes.
    command = git_command(directory, "--literal-pathspecs", *args)
    env = git_env()
    env["LC_ALL"] = "C"
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8, env=env)
    except FileNotFoundError:
        raise ReaderError("无法核对仓库范围，请先恢复 Git。") from None
    if result.returncode:
        if args[0] == "rev-parse":
            if b"not a git repository" in result.stderr:
                return None
            if b"Needed a single revision" in result.stderr:
                return b""  # unborn repository, still honor its index and ignores
        raise ReaderError("无法核对所选范围的仓库版本。")
    return result.stdout


def revision(directory):
    # A worktree has a .git entry (file or directory), a bare repository
    # has HEAD. Recheck the markers on every request, without walking trees,
    # following links or caching a negative result across permission changes.
    for parent in (directory, *directory.parents):
        for name in (".git", "HEAD"):
            try:
                (parent / name).lstat()
            except FileNotFoundError:
                continue
            head = git(directory, "rev-parse", "--verify", "HEAD")
            if name == ".git" and head is None:
                raise ReaderError("无法核对仓库范围")
            return head
    return None


def boundary(path):
    # Check every ancestor, including the selected directory itself. Never
    # resolve a symlink and subsequently mistake the target for a grant.
    checked, info = checked_path(Path(path.anchor), path.relative_to(path.anchor).as_posix())
    if (not info or not info.st_mode & 0o444 or not os.access(checked, os.R_OK)
            or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))):
        raise ReaderError("来源不可读")
    if stat.S_ISDIR(info.st_mode) and not os.access(checked, os.X_OK):
        raise ReaderError("目录不可进入")
    return info.st_dev, info.st_ino


def worktree(directory):
    try:
        info = (directory / ".git").lstat()
    except FileNotFoundError:
        return False
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise ReaderError("无法核对嵌套仓库范围")
    return True


def owner(root, name, cache):
    """Find the nearest worktree without ever listing an unselected parent."""
    path, _ = checked_path(root, name)
    directory = root
    current = root
    for part in path.relative_to(root).parts[:-1]:
        directory /= part
        if directory not in cache:
            cache[directory] = worktree(directory)
        if cache[directory]:
            current = directory
    return current


def listed(root, names, heads):
    conflicts, nested = set(), set()
    markers = {}

    def scoped(directory, files):
        if directory not in heads:
            boundary(directory)
            head = revision(directory)
            if head is None:
                raise ReaderError("无法核对嵌套仓库范围")
            heads[directory] = head
        if heads[directory] is None:
            # A plain directory can contain several independent checkouts.
            if files is not None:
                yield from files
            else:
                yield from walk(directory)
            return
        prefix = directory.relative_to(root)
        if directory != root:
            nested.add(directory)
        scope = [Path(name).relative_to(prefix).as_posix() for name in files] if files is not None else ["."]
        if not scope:
            return
        conflicts.update((prefix / name).as_posix() for name in unmerged_paths(directory, scope))
        if files is not None:
            excluded = ignored_paths(directory, scope)
            for name in scope:
                if name not in excluded:
                    yield (prefix / name).as_posix()
            return
        rows = git(directory, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ".")
        for name in sorted({os.fsdecode(value) for value in rows.split(b"\0") if value}):
            relative = (prefix / name).as_posix()
            if name.endswith("/"):
                child, info = checked_path(root, relative)
                if info and stat.S_ISDIR(info.st_mode) and worktree(child):
                    yield from scoped(child, None)
            else:
                yield relative

    def walk(directory):
        boundary(directory)
        with os.scandir(directory) as children:
            for child in sorted(children, key=lambda item: item.name):
                if child.name.startswith(".") or child.name.casefold() in EXCLUDE:
                    continue
                path = directory / child.name
                if child.is_dir(follow_symlinks=False):
                    if worktree(path):
                        yield from scoped(path, None)
                    else:
                        yield from walk(path)
                else:
                    yield path.relative_to(root).as_posix()

    if names is None:
        return scoped(root, None), conflicts, nested
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError("files 必须是所选来源内的相对文件名列表。")
    grouped = {}
    for name in dict.fromkeys(names):
        path_parts(name)
        try:
            directory = owner(root, name, markers)
        except (OSError, ReaderError):
            continue
        grouped.setdefault(directory, []).append(name)
    accepted = {name for directory, files in grouped.items() for name in scoped(directory, files)}
    return (name for name in dict.fromkeys(names) if name in accepted), conflicts, nested


def readable(root, name):
    path, info = checked_path(root, name)
    if not info or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_mode & 0o444:
        raise ReaderError("来源无权读取或存在链接")
    if path.parts[-3:] == PROJECT_MODEL.parts:
        # Retain the reader's project limit even when the grant is a single file.
        return source_bytes(path.parents[2], PROJECT_MODEL.as_posix())
    if path.suffix.lower() == ".log":
        if info.st_size > 2 * 1024 * 1024:
            raise ReaderError("请先缩小日志范围")
        data = read_source_bytes(root, name, attachment=True)
        if b"\x00" in data:
            raise ReaderError("不支持二进制日志")
        return data
    return source_bytes(root, name)


class DocumentLinks(HTMLParser):
    """Locate real link boundaries while preserving original source line numbers."""

    names = {"a", "link", "img", "object", "video", "audio", "iframe", "source", "script", "area", "embed"}

    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.text = text
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]
        self.tags = []
        self.feed(text)
        self.close()

    def _source_offset(self):
        line, column = self.getpos()
        return self.starts[line - 1] + column

    def handle_starttag(self, tag, attrs, empty=False):
        if tag in self.names:
            start = self._source_offset()
            targets = [v or "" for k, v in attrs if k in ("href", "src", "data", "xlink:href")]
            self.tags.append((start, start + len(self.get_starttag_text()), tag, targets, False, empty))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs, True)

    def handle_endtag(self, tag):
        if tag in self.names:
            start = self._source_offset()
            self.tags.append((start, self.text.index(">", start) + 1, tag, [], True, False))

    def handle_comment(self, data):
        start = self._source_offset()
        if self.text.startswith("<!--", start):
            # A comment belongs to neither the caption nor a discovered service.
            end = self.text.find(">", start + 4 + len(data))
            self.tags.append((start, end + 1 if end >= 0 else len(self.text), "", [], False, True))


def preserve_lines(original, replacement):
    # The page numbers the filtered text. Keep each subsequent original
    # on its own line even when a link or HTML tag spans several lines.
    return replacement + "\n" * (original.count("\n") - replacement.count("\n"))


def markdown_links(text, rewrite):
    """Balance nested labels and destinations before truncating a title or returning text."""
    if "<!--" in text:
        # Keep line breaks and the boundary between adjacent references.
        # Comments inside a label or destination must not split it.
        try:
            tags = DocumentLinks(text).tags
        except (AssertionError, ValueError):
            return preserve_lines(text, OUTSIDE)
        parts, cursor = [], 0
        for start, end, name, _, _, _ in tags:
            if not name:
                parts.append(text[cursor:start])
                boundary = text[start - 1:start] == "]" and text.startswith(("[", "<!--"), end)
                parts.append(preserve_lines(text[start:end], " " if boundary else ""))
                cursor = end
        if parts:
            parts.append(text[cursor:])
            text = "".join(parts)

    hidden, defined = set(), set()

    def normalize(label):
        return " ".join(label.split()).casefold()

    def definition(match):
        label, spacing, bracketed, path = match.groups()
        key = normalize(label)
        defined.add(key)
        value = rewrite(label, bracketed or path, spacing)
        if value == OUTSIDE:
            hidden.add(key)
            # Text on a removed definition line turns the next valid
            # definition into a paragraph in the Markdown reader.
            return preserve_lines(match[0], "")
        return preserve_lines(match[0], value)

    text = re.sub(r"(?m)^[ \t]{0,3}\[([^\]\n]+)\]:([ \t]*(?:\n[ \t]*)?)(?:<([^>\n]+)>|(\S+))[^\n]*",
                  definition, text)

    def pairs():
        stacks, closing = {"[": [], "(": []}, {}
        for m in re.finditer(r"\\.|\[|\]|\(|\)", text):
            token = m[0]
            if token in stacks:
                stacks[token].append(m.start())
            elif token in ("]", ")"):
                stack = stacks["[" if token == "]" else "("]
                if stack:
                    closing[stack.pop()] = m.start()
        return closing

    closing = pairs()
    if hidden:
        # Resolve only actual reference labels. An adjacent inline link
        # owns its caption and must remain independently selectable.
        reference = re.compile(r"[ \t]*(?:\n[ \t]*)?\[")
        result, cursor = [], 0
        identifiers = set()
        for start in re.finditer(r"!?\[", text):
            opening = start.end() - 1
            end = closing.get(opening)
            if (start.start() < cursor or opening in identifiers or
                    end is None or text[end + 1:end + 2] == "("):
                continue

            key = normalize(text[start.end():end])
            final = end
            second = reference.match(text, end + 1)
            if second:
                other = second.end() - 1
                stop = closing.get(other)
                if stop is not None and text[stop + 1:stop + 2] != "(":
                    label = text[second.end():stop]
                    target = normalize(label) if label else key
                    # Adjacent labels form an explicit reference. Across
                    # whitespace, keep defined shortcuts independent and
                    # retain wrapped captions without their own definition.
                    separate = other > end + 1 and (
                        key in defined or text[stop + 1:stop + 2] == "["
                    )
                    if not separate and target in defined:
                        key, final = target, stop
                        identifiers.add(other)

            if key not in hidden:
                continue
            result.append(text[cursor:start.start()])
            cursor = final + 1
            result.append(preserve_lines(text[start.start():cursor], OUTSIDE))
        if result:
            result.append(text[cursor:])
            text = "".join(result)
            closing = pairs()
    result = []
    cursor = 0
    for start in re.finditer(r"!?\[", text):
        end = closing.get(start.end() - 1)
        if start.start() < cursor or end is None or text[end + 1:end + 2] != "(":
            continue
        final = closing.get(end + 1)
        result.append(text[cursor:start.start()])
        if final is None:
            cursor = text.find("\n", end)
            if cursor < 0:
                cursor = len(text)
            result.append(preserve_lines(text[start.start():cursor], OUTSIDE))
        else:
            label = text[start.end():end]
            dest = re.match(r"\s*(?:<([^>]+)>|([^\s]+))", text[end + 2:final])
            replacement = rewrite(label, dest[1] or dest[2]) if dest and "](" not in label else OUTSIDE
            result.append(preserve_lines(text[start.start():final + 1], replacement))
            cursor = final + 1
    result.append(text[cursor:])
    return html_links("".join(result), rewrite)


def html_links(text, rewrite, *, standalone=False):
    # Hide the whole caption, including nested Markdown, when an HTML link
    # crosses the selection. Never put a raw href, title or event in the page.
    parts, stack, cursor = [], [], 0
    if "<" not in text:
        return text
    try:
        tags = DocumentLinks(text).tags
    except (AssertionError, ValueError):
        # Unsupported declarations must not expose an unparsed caption.
        return preserve_lines(text, OUTSIDE)
    for start, end, name, attrs, closing, empty in tags:
        parts.append(text[cursor:start])
        cursor = end
        raw = text[start:end]
        if not name:
            parts.append(preserve_lines(raw, ""))
            continue
        # Standalone prototypes are escaped code. An inline script without
        # a source is selected code, unlike a linked script's fallback text.
        if standalone and name == "script" and not attrs and not (closing and stack and stack[-1][0] == name):
            parts.append(raw)
            continue
        if closing:
            if stack and name == stack[-1][0]:
                _, opening, target, parent = stack.pop()
                rendered = rewrite("".join(parts), target) if target else OUTSIDE
                parts = parent
                parts.append(preserve_lines(text[opening:cursor], rendered))
            else:
                parts.append(preserve_lines(raw, ""))
            continue
        target = attrs[0] if len(attrs) == 1 else None
        if name == "a" or (name in ("object", "iframe", "script", "video", "audio") and not empty):
            stack.append((name, start, target, parts))
            parts = [preserve_lines(raw, "")] if standalone else []
        else:
            parts.append(preserve_lines(raw, OUTSIDE))
    if stack:
        _, start, _, parts = stack[0]
        parts.append(preserve_lines(text[start:], OUTSIDE))
    else:
        parts.append(text[cursor:])
    return "".join(parts)


def display_text(key, text, files, *, heading=False, structured=False):
    """Apply the same source boundary before indexing titles or serving documents."""
    links = {}
    # Keep the same line boundaries as str.splitlines() used for pins.
    text = re.sub(r"\r\n?|\v|\f|[\x1c-\x1e\x85\u2028\u2029]", "\n", text)

    def rewrite(label, target, spacing=None):
        path = key if target.startswith("#") else resolve_local(key, target)
        if path not in files:
            return OUTSIDE
        line = LINE_PIN.search(target)
        if line and (len(line[1]) > 9 or not 1 <= int(line[1]) <= files[path]["lines"]):
            return OUTSIDE
        if heading:
            return label
        code = digest(path)[:20]
        links[code] = path
        href = "#file/" + code + (f"/{int(line[1])}" if line else "")
        if spacing is not None:
            return "[" + label + "]:" + spacing + href
        return "[" + label + "](" + href + ")"

    if files[key]["kind"] == "document":
        text = markdown_links(text, rewrite)
    elif key.lower().endswith(".html"):
        text = html_links(text, rewrite, standalone=True)
    if not structured:
        text = FILE_TOKEN.sub(lambda m: m[0] if resolve_local(key, m[0]) in files else OUTSIDE, text)
    return text, links


class Selection:
    """Allow-list by alias and relative filename. Never send local bindings to the browser."""

    def __init__(self, project, bindings, specs, watched=()):
        self.project = Path(project).resolve(strict=True)
        self.roots, self.paths, self.files, self.aliases = {}, {}, {}, {}
        self.sources, self.models, self.leads = [], [], []
        self.watched = watched
        self.lock = threading.RLock()
        self.invalid = False
        self.size = 0
        if not isinstance(specs, list) or not all(isinstance(s, dict) and isinstance(s.get("id"), str)
                                                 and ID.fullmatch(s["id"]) for s in specs):
            raise ValueError("sources 需要逐个列出有效来源代号。")
        registry = {s["id"]: s for s in specs}
        if len(registry) != len(specs):
            raise ValueError("来源代号不可重复。")
        for key in bindings:
            if not isinstance(key, str) or not ID.fullmatch(key):
                raise ValueError("请提供有效来源代号。")
            registry.setdefault(key, {"id": key})
        self.names = set(registry)
        self.heads, self.checkouts = {}, {}
        documents, code = {}, {}
        for key, spec in registry.items():
            kind = "product" if key.casefold() in ("product", "prd") else "code"
            info = {"id": key, "label": str(spec.get("label") or key), "kind": str(spec.get("kind") or kind),
                    "version": str(spec.get("version") or ""), "count": 0, "skipped": 0, "conflicts": 0,
                    "status": "未选择" if key not in bindings else "不可读"}
            self.sources.append(info)
            if key not in bindings:
                continue
            raw = Path(bindings[key])
            if not raw.is_absolute():
                if raw != Path("."):
                    path_parts(raw.as_posix())
                raw = self.project / raw
            raw = Path(os.path.abspath(raw))
            try:
                identity = boundary(raw)
                root = raw if raw.is_dir() else raw.parent
                if root not in self.heads:
                    self.heads[root] = revision(root)
                head = self.heads[root]
                names = spec.get("files")
                if raw != root:
                    if names is not None and names != [raw.name]:
                        raise ReaderError("所选文件与来源清单不符")
                    names = [raw.name]
                entries, conflicts, nested = listed(root, names, self.heads)
                self.roots[key] = (raw, identity, root, head)
                if head is not None:
                    # Keep a checkout portable, but distinguish two same-byte
                    # subdirectories in that checkout without sharing local paths.
                    info["scope"] = digest(git(root, "rev-parse", "--show-prefix"))
                    self.checkouts[key] = root
                if head:
                    info["head"] = head.decode("ascii").strip()
                if not info["version"]:
                    info["version"] = info.get("head", "")[:12]
                maps = (self.project / ".requirements" / "atlas"
                        if names is None and self.project.is_relative_to(root) else None)
                for name in entries:
                    if (maps and name.endswith(".json") and (root / name).parent == maps
                            and re.fullmatch(r"[a-f0-9]{64}\.json", Path(name).name)):
                        # Hidden map output must not change its own skipped count.
                        continue
                    if len(self.files) >= MAX_DOCUMENTS or self.size >= LIMIT:
                        info["truncated"] = True
                        break
                    if name in conflicts or any(p.casefold() in EXCLUDE or p.startswith(".env")
                                                for p in PurePosixPath(name).parts):
                        info["skipped"] += 1
                        continue
                    if names is None and (name.lower().endswith(".log") or any(
                            p.startswith(".") for p in PurePosixPath(name).parts)):
                        info["skipped"] += 1
                        continue
                    try:
                        self._add(info, root, name, documents, code)
                    except (OSError, ValueError, RecursionError, UnicodeError):
                        info["skipped"] += 1
                        continue
                    if nested:
                        # Only record a nested checkout that supplied selected files.
                        repo = next((p for p in (root / name).parents if p in nested), None)
                        if repo is not None:
                            alias = key + "/" + repo.relative_to(root).as_posix()
                            self.checkouts[alias] = repo
                            info.setdefault("nestedHeads", {})[alias] = self.heads[repo].decode("ascii").strip()
                info["conflicts"] = len(conflicts)
                info["status"] = "可读" if info["count"] else "没有可读文件"
            except (OSError, ValueError, subprocess.SubprocessError):
                if info["count"]:
                    raise ReaderError(LOST, 409) from None
        # Do this after collecting all grants so a selected forward reference
        # survives. Never match two missing endpoints just because both broke.
        for ref, text in code.items():
            if len(self.leads) >= 300:
                break
            self._discover(ref, text)
        json_leads = {}
        for lead in self.leads:
            if outside_reference(lead["ref"], lead["value"], self.files.__contains__):
                lead.update(kind="outside", value=OUTSIDE)
                lead.pop("method", None)
            key = lead["ref"].partition("#")[0]
            if key.lower().endswith(".json"):
                json_leads.setdefault(key, set()).add(lead["kind"])
        # Without a usable entry, the default chat and search show the file
        # title. Keep the selected name and explain why the route is missing.
        for key, kinds in json_leads.items():
            if kinds == {"outside"}:
                self.files[key]["title"] += " · " + OUTSIDE
        # A definition can follow the heading, or span multiple lines. Resolve
        # all links before extracting the heading for product discovery/search.
        for key, text in documents.items():
            visible, _ = display_text(key, text, self.files, heading=True)
            title = next((line.lstrip("# ").strip() for line in visible.splitlines() if line.startswith("# ")), "")
            self.files[key]["title"] = title[:100] or Path(key).name
        for source in self.sources:
            # The fallback label is a validated alias, not free-form text.
            if registry[source["id"]].get("label"):
                source["label"] = self.shareable(source["label"])
            source.update({k: self.shareable(source[k]) for k in ("version", "kind")})
        self.fingerprint = digest({k: v["sha256"] for k, v in self.files.items()})
        self.revisions = {alias: self.heads[root].decode("ascii").strip() for alias, root in self.checkouts.items()}

    def matches_history(self, heads):
        """A different checkout must still contain the original source revision."""
        for key, old in heads.items():
            current = self.revisions[key]
            if not old or not current:
                return False
            if old != current:
                if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", old):
                    return False
                try:
                    git(self.checkouts[key], "merge-base", "--is-ancestor", old, current)
                except (OSError, ReaderError, subprocess.SubprocessError):
                    return False
        return True

    def _add(self, source, root, name, documents, code):
        suffix = PurePosixPath(name).suffix.lower()
        if suffix not in ATTACHMENTS and suffix not in TEXT_TYPES and suffix != ".log":
            raise ReaderError("不支持的文件")
        ref = source["id"] + "/" + name
        if ref in self.files or str(PurePosixPath(name)) != name or "#" in name:
            raise ReaderError("重复或无效的来源名称")
        name.encode("utf-8")
        blob = readable(root, name)
        if self.size + len(blob) > LIMIT:
            source["truncated"] = True
            raise ReaderError("已达容量上限")
        text = "" if suffix in ATTACHMENTS else blob.decode("utf-8-sig")
        if suffix in MARKDOWN and "# " in text:
            documents[ref] = text
        is_model = False
        if suffix == ".json" and (source["kind"] in ("card", "project") or Path(name).name == "model.json"):
            model = parse_json(text)
            if isinstance(model, dict) and (model.get("schema") in ("project-panorama/1", "project-panorama/2")
                                             or isinstance(model.get("work"), dict)):
                self.models.append((ref, model))
                is_model = True
        if not is_model and suffix not in ATTACHMENTS and suffix not in MARKDOWN:
            code[ref] = text
        source["count"] += 1
        self.size += len(blob)
        self.paths[ref] = root, name
        self.aliases.setdefault(root / name, []).append(ref)
        self.files[ref] = dict(id=ref, title=Path(name).name, sha256=digest(blob),
                               source=source["id"], lines=len(text.splitlines()), kind=(
                                   "document" if suffix in MARKDOWN else "attachment" if suffix in ATTACHMENTS else "code"))

    def json_source(self, ref):
        return len(self.aliases.get(json_source_path(self.project, ref), ())) == 1

    def json_fields(self, value):
        return self.shareable(value, allowed=self.json_source)

    def json_text(self, key, text):
        for ref, model in self.models:
            if ref == key:
                project = self.model_root(key)
                card = key if isinstance(model.get("work"), dict) else None
                return selected_json(text, None, lambda value: self.shareable(value, project=project, card=card))
        return selected_json(text, self.json_source, self.json_fields)

    def _discover(self, ref, text):
        _, name = self.paths[ref]
        if ref.lower().endswith(".html"):
            text, _ = display_text(ref, text, self.files, heading=True)
        seen, methods = {}, {}
        lines = text.splitlines()
        for kind, line, token in matches(Path(name), text, selected=self.json_source, project_fields=self.json_fields):
            lead = dict(kind=kind, line=line, value=token, ref=ref + "#L" + str(line))
            occurrence = seen.get((kind, line, token), 0)
            seen[kind, line, token] = occurrence + 1
            if occurrence:
                lead["occurrence"] = occurrence + 1
            if kind == "http":
                if line not in methods:
                    methods[line] = {}
                    for m in HTTP.finditer(lines[line - 1]):
                        methods[line].setdefault(m[1], []).append(m[0])
                entries = methods[line].get(token, [])
                if occurrence < len(entries):
                    method = re.search(r"(get|post|put|patch|delete)(?:Mapping)?\(", entries[occurrence], re.I)
                    if method:
                        lead["method"] = method[1].upper()
            self.leads.append(lead)
            if len(self.leads) == 300:
                break

    def lookup(self, name, *, project=None, card=None):
        if not isinstance(name, str):
            return None
        key = LINE_PIN.sub("", name)
        if project is not None or card is not None:
            # Project records use the same lexical path resolution as source_binder.
            href = reference_href(name)
            if not href:
                return None
            base = "handbook.html"
            if card is not None:
                root, relative = self.paths[card]
                if not (root / relative).is_relative_to(self.project):
                    key = resolve_local(card, href)
                    return key if key in self.files else None
                project = self.project
                base = (root / relative).relative_to(project).as_posix()
            try:
                key, _, kind = link_target(project, base, href)
            except ValueError:
                return None
            if kind == "external":
                return None
        elif key.partition("/")[0] in self.names:
            return key if key in self.files else None
        elif key.startswith("/") or ".." in PurePosixPath(key).parts:
            return None
        candidates = self.aliases.get((project or self.project) / key, [])
        return candidates[0] if len(candidates) == 1 else None

    def model_root(self, key):
        root, name = self.paths[key]
        path = root / name
        if path.parts[-3:] == PROJECT_MODEL.parts:
            return path.parents[2]
        return self.project if path.is_relative_to(self.project) else path.parent

    def implementation_selected(self, report, project):
        files = report.get("files")
        return bool(files and isinstance(files, list) and all(
            isinstance(f, dict) and self.lookup(f.get("source"), project=project) for f in files))

    def visible_batches(self, task, project):
        """A repair summary copies the report of its own request, even after a later fix."""
        if not task.get("batches"):
            return []
        repairs = {(rd["round"], r["request"]): (rd, r) for rd in task.get("rounds", [])
                   for r in rd["reviews"] if r["stage"] == "fix"}
        dispatches = task.get("dispatches", {})
        result = []
        for batch in task.get("batches", []):
            request = batch.get("resumedBy", batch.get("request"))
            row = dispatches.get(request, {})
            rd, review = repairs.get((row.get("round"), request), ({}, {}))
            report = review.get("report", {})
            linked = (row.get("stage") == "fix" and row.get("state") == "done"
                      and isinstance(row.get("batch"), dict) and row["batch"]
                      and row.get("executor") == batch.get("executor")
                      and all(batch.get(k) == v for k, v in row["batch"].items())
                      and review.get("version") == row.get("version") == digest(row["batch"])
                      and batch.get("changes") == report.get("after")
                      and batch.get("rootCause") == report.get("rootCause"))
            if "resumedBy" in batch:
                prior = dispatches.get(batch.get("request"), {})
                linked = (linked and row.get("previous") == batch["request"] and prior.get("next") == request
                          and prior.get("state") == "failed" and prior.get("batch") == row["batch"]
                          and prior.get("round") == batch["round"]
                          and (rd["round"] == batch["round"]
                               or rd.get("priorFix") == {"round": batch["round"], "request": batch["request"]}))
            else:
                linked = linked and row.get("round") == batch["round"] and "previous" not in row
            if not linked or not self.implementation_selected(report, project):
                batch = {k: OUTSIDE if k in ("changes", "rootCause") else v for k, v in batch.items()}
            result.append(batch)
        return result

    def shareable_guide(self, guide):
        """Only validated top-level declarations use source IDs and source-relative filenames."""
        clean = self.shareable(guide)
        for spec, row in zip(guide.get("sources", []), clean.get("sources", [])):
            row["id"] = spec["id"]
            if isinstance(spec.get("files"), list):
                row["files"] = [name if isinstance(name, str) and spec["id"] + "/" + name in self.files
                                else OUTSIDE for name in spec["files"]]
        return clean

    def verify_guide_paths(self, guide):
        """Check keys and prose without mistaking selected src/home/... paths for local directories."""
        roots = [str(path) for path, *_ in self.roots.values()]

        def selected(text):
            return self.lookup(text) and PurePosixPath(text).as_posix() == text

        def private(value):
            if isinstance(value, dict):
                return any(private(k) or private(v) for k, v in value.items())
            if isinstance(value, list):
                return any(map(private, value))
            if not isinstance(value, str):
                return False
            if any(path in value for path in roots):
                return True
            if not LOCAL_PATH.search(value) or selected(value):
                return False
            prose = WHOLE_FILE.sub(lambda m: " " if selected(m[0]) else m[0], value)
            return LOCAL_PATH.search(prose)

        # Only the actual declarations have source-relative filenames. Qualify
        # them for this check alone, leaving the approved guide and hash intact.
        sources = []
        for spec in guide.get("sources", []):
            if spec.get("files") is not None:
                refs = [spec["id"] + "/" + name for name in spec["files"]]
                if any(ref not in self.files for ref in refs):
                    raise ValueError("所选文件未全部可读，请重新核对共享范围。")
                spec = dict(spec, files=refs)
            sources.append(spec)
        if private(dict(guide, sources=sources)):
            raise ValueError("解读包含本机路径，请改用来源代号与相对位置。")

    def shareable(self, value, field="", *, project=None, card=None, projected=False, allowed=None):
        """Keep unresolved references as breaks, without their filenames, quotes or pins."""
        if allowed is None:
            def allowed(ref):
                return self.lookup(ref, project=project, card=card)

        if isinstance(value, dict):
            if not projected and field == "solutions" and isinstance(value.get("reviews"), list):
                # The separate review is derived from the first report's source.
                reviews = value["reviews"]
                author = reviews[0].get("report") if reviews and isinstance(reviews[0], dict) else None
                if not isinstance(author, dict) or not allowed(author.get("source")):
                    return {"revision": value.get("revision")}
            ref = value.get("source")
            plain = False
            if projected and isinstance(ref, dict):
                hidden = ref.get("file") not in self.files
            else:
                if isinstance(ref, dict):
                    ref = ref.get("source", "")
                binding = value.get("sourceBinding")
                plain = (project is not None and isinstance(binding, dict) and binding.get("status") == "text"
                         and isinstance(ref, str) and not reference_href(ref))
                hidden = "source" in value and ref is not None and not plain and not allowed(ref)
            if hidden and field == "steps":
                # A step cannot carry a second origin. Drop all its derived
                # fields, including extensions, before either search or save.
                return {"source": OUTSIDE, "title": OUTSIDE}
            # A backfilled fact is derived from the specimen. Its independently
            # selected product source or textual caption can still be shown.
            proof = value.get("proof")
            hidden_fact = (project is not None and isinstance(proof, dict)
                           and (proof.get("file") not in self.files if projected
                                else "source" in proof and not allowed(proof["source"])))
            hidden_code = (not projected and project is not None and "candidate" in value and "after" in value
                           and not self.implementation_selected(value, project))
            clean = {}
            for key, item in value.items():
                if (field == "sourceBindings" or field == "files" and "source" not in value
                        or FILE_TOKEN.search(key)) and not allowed(key):
                    continue
                if hidden and not projected:
                    if key == "source":
                        clean[key] = OUTSIDE
                        continue
                    if key not in RELATIONS and not (field == "proof" and key == "receipt"):
                        if key in ("title", "detail", "gap", "conflict") and item:
                            clean[key] = OUTSIDE
                        continue
                if not projected and (
                        (field == "receipts" and value.get("action") in ("solution", "archive-solution")
                         and key == "result") or
                        (value.get("stage") in ("architecture", "architecture-review")
                         and key in ("pendingReport", "answer"))):
                    # Decisions and in-flight copies have no independent source pin.
                    continue
                if project is not None and field == "tasks" and key == "batches" and not projected:
                    item = self.visible_batches(value, project)
                if projected and key == "file" and isinstance(item, str) and item in self.files:
                    # The reader has already resolved this link to an unambiguous alias.
                    clean[key] = item
                elif plain and key == "source":
                    clean[key] = self.shareable(item, project=project, card=card)
                elif hidden and item and key in ("title", "detail", "gap", "expected", "actual", "readback", "input",
                                                 "summary", "assertion", "request", "response", "write", "feedback",
                                                 "role", "actor", "from", "to", "method", "exception", "environment",
                                                 "baseline", "limitations", "quote", "sha256"):
                    clean[key] = OUTSIDE
                elif hidden_fact and key in ("title", "detail", "role", "environment", "baseline"):
                    clean[key] = OUTSIDE
                elif hidden_code and key in ("before", "after", "methods", "interface", "data", "choices", "rootCause"):
                    clean[key] = OUTSIDE
                else:
                    clean[key] = self.shareable(item, key, project=project, card=card, projected=projected,
                                                allowed=allowed)
            # Project records mirror the latest revision's title on the
            # parent. Do not reintroduce a hidden title through that copy.
            versions = clean.get("versions")
            if (versions and isinstance(versions, list) and isinstance(versions[-1], dict)
                    and versions[-1].get("title") == OUTSIDE and "title" in clean
                    and value["title"] == value["versions"][-1].get("title")):
                clean["title"] = OUTSIDE
            return clean
        if isinstance(value, list):
            return [self.shareable(v, field, project=project, card=card, projected=projected, allowed=allowed)
                    for v in value]
        if not isinstance(value, str):
            return value
        if field in ("source", "refs", "product", "design", "implementations") or card and field == "sources":
            return value if allowed(value) else OUTSIDE
        if "](" in value or "]:" in value or "<" in value:
            value = markdown_links(value, lambda label, path, spacing=None: label if allowed(path) else OUTSIDE)
        return FILE_TOKEN.sub(lambda m: m[0] if allowed(m[0]) else OUTSIDE, value)

    def original(self, ref):
        if ref not in self.files:
            raise ReaderError("不在本次已选择的资料内。", 404)
        self.authorize()
        return self._read_original(ref)

    def _read_original(self, ref):
        root, name = self.paths[ref]
        data = readable(root, name)
        if digest(data) != self.files[ref]["sha256"]:
            raise ReaderError(LOST, 409)
        return data

    def authorize(self, *, reselect=False):
        if self.invalid and not reselect:
            raise ReaderError(LOST, 409)
        watched = {}
        for path, checksum in self.watched:
            boundary(path)
            watched.setdefault(path.parent, []).append(path.name)
            if digest(readable(path.parent, path.name)) != checksum:
                raise ReaderError(LOST)
        # A personal map/binding may be ignored, but its contents must still
        # be settled. Limit the index check to these explicit input files.
        if any(revision(directory) is not None and unmerged_paths(directory, names)
               for directory, names in watched.items()):
            self.invalid = True
            raise ReaderError(LOST, 409)
        for raw, identity, _, _ in self.roots.values():
            if boundary(raw) != identity:
                raise ReaderError(LOST)
        selected, markers = {}, {}
        for root, name in self.paths.values():
            directory = owner(root, name, markers)
            if directory not in self.heads:
                raise ReaderError(LOST)
            if self.heads[directory] is not None:
                selected.setdefault(directory, []).append((root / name).relative_to(directory).as_posix())
        if any(revision(directory) != head for directory, head in self.heads.items()):
            raise ReaderError(LOST)
        if any(ignored_paths(directory, names) or unmerged_paths(directory, names)
               for directory, names in selected.items()):
            self.invalid = True
            raise ReaderError(LOST, 409)

    def verify(self, *, reselect=False):
        with self.lock:
            try:
                self.authorize(reselect=reselect)
                for key in self.paths:
                    self._read_original(key)
                self.authorize(reselect=reselect)
            except (OSError, ValueError, subprocess.SubprocessError):
                self.invalid = True
                raise ReaderError(LOST, 409) from None
            self.invalid = False
