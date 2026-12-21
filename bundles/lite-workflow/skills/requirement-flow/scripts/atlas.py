"""Read-only map mode of reader.py. Only a separate explicit save can create a file."""
import json
import os
from pathlib import Path
import re
import stat
import sys
from urllib.parse import parse_qs

from atlas_facts import Facts, brief, requirement_progress, task_references
from atlas_sources import LOST, OUTSIDE, Selection, boundary, digest, display_text, mapping, readable
from cli_output import print_json, print_text
from panorama import atomic, parse_json, writer_lock
from reader import MAX_BYTES, ReaderError, checked_path, path_parts, source_mime


NO_COMMIT = "所选 Git 来源尚无首个提交，无法核实来源历史。当前只能预览，请在原仓有首个提交后重新选择来源，核对后再保存。"


def document(value, watched, project=None):
    if value == "-":
        raw = sys.stdin.buffer.read(2 * 1024 * 1024 + 1)
    else:
        path = Path(value)
        if not path.is_absolute():
            path_parts(path.as_posix())
            path = Path(project).resolve(strict=True) / path
        path = Path(os.path.abspath(path))
        boundary(path)
        raw = readable(path.parent, path.name)
        watched.append((path, digest(raw)))
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("地图或目录映射超过 2 MiB，请缩小范围。")
    obj = parse_json(raw.decode("utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError("地图与目录映射需要 JSON 对象。")
    return obj


def render_text(key, data, selected):
    text = data.decode("utf-8-sig")
    if key.lower().endswith(".json"):
        return display_text(key, selected.json_text(key, text), selected.files, structured=True)
    return display_text(key, text, selected.files)


class Atlas:
    index_page = "atlas.html"

    def __init__(self, project, bindings, guide, watched=()):
        self.project = Path(project).resolve(strict=True)
        saved = guide.get("schema") == "lw-map/1"
        self.guide = guide.get("guide") if saved else guide
        if not isinstance(self.guide, dict):
            raise ValueError("需要可核验的业务地图。")
        self.selected = Selection(self.project, bindings, self.guide.get("sources", []), watched)
        self.guide = self.selected.shareable_guide(self.guide)
        self.keys = {digest(key)[:20]: key for key in self.selected.files}
        for short, key in self.keys.items():
            self.selected.files[key]["key"] = short
        try:
            risk_links = []
            projection = Facts(self.selected)
            self.facts = projection.build(self.guide, risk_links=risk_links)
        except (TypeError, KeyError, IndexError, AttributeError, RecursionError):
            raise ValueError("地图格式或引用有误，请核对来源、条款和关联记录。") from None
        self.version = self._version(self.selected.sources)
        if saved and not self._matches(guide):
            raise ValueError("无法核实已保存版本 " + str(guide.get("version", ""))[:12]
                             + " 的资料、关联或来源历史。原地图已保留，请重新选择来源，更新版本前复核依据。")
        # Reader destinations are derived exclusively from the versioned facts above.
        self.data = dict(self.facts, riskLinks=risk_links, requirementProgress=requirement_progress(self.facts),
                         taskReferences={r["id"]: task_references(r) for r in self.facts["requirements"]},
                         snapshot=self.version)
        if projection.repair_links:
            self.data["repairProgress"] = projection.repair_links
        self.body = json.dumps(self.data, ensure_ascii=False).encode()
        self.selected.verify()

    def _version(self, sources, *, facts=None):
        # Equal bytes can resolve project-relative aliases differently after a remap.
        selected_facts = self.facts if facts is None else facts
        return digest({"guide": self.guide, "files": self.selected.fingerprint,
                       "facts": {**selected_facts, "sources": sources}})

    def _matches_version(self, version, sources):
        if version == (self.version if sources is self.selected.sources else self._version(sources)):
            return True
        if not any(m.get("schema") == "project-panorama/2" and m.get("tasks")
                   for _, m in self.selected.models):
            return False
        # Both earlier projections predate the current release, handoff and
        # proof checks. Only the first also showed a remaining repair count.
        # Compare each complete snapshot, never mixing old and current facts.
        for old_repairs in (False, True):
            prior = Facts(self.selected, previous_release=True, old_repairs=old_repairs).build(self.guide)
            if version == self._version(sources, facts=prior):
                return True
        return False

    def _matches(self, record):
        if digest(record.get("files")) != self.selected.fingerprint or record["guide"] != self.guide:
            return False
        version = record.get("version")
        heads = record.get("heads", {})
        if not isinstance(heads, dict) or not all(isinstance(value, str) for value in heads.values()):
            return False
        # An empty HEAD cannot establish identity, even when both checkouts
        # are unborn. Legacy maps never recorded nested checkout history.
        if (not all(heads.values()) or not all(self.selected.revisions.values())
                or "heads" not in record and any("nestedHeads" in s for s in self.selected.sources)):
            raise ValueError("已保存版本缺少可核实的 Git 提交历史，无法确认来源。原地图已保留，"
                             "请在原仓有提交后重新选择来源，复核资料再保存。")
        if "heads" not in record:
            if not self.selected.revisions:
                return self._matches_version(version, self.selected.sources)
            # Older records have no original HEAD to replay. Require the exact
            # old snapshot, including its then-current Git version fields.
            legacy = [{k: v for k, v in s.items() if k != "scope"} for s in self.selected.sources]
            return self._matches_version(version, legacy)
        if heads.keys() != self.selected.revisions.keys():
            return False
        if heads == self.selected.revisions:
            return self._matches_version(version, self.selected.sources)
        # Replay only Git-derived fields on copies. The live data, service
        # checks and any subsequent save always use the new checkout.
        explicit = {s["id"] for s in self.guide.get("sources", []) if s.get("version")}
        original = [dict(s) for s in self.selected.sources]
        for source in original:
            key = source["id"]
            if "nestedHeads" in source:
                source["nestedHeads"] = {alias: heads[alias] for alias in source["nestedHeads"]}
            if key in heads:
                source["head"] = heads[key]
                if key not in explicit:
                    source["version"] = heads[key][:12]
        return self._matches_version(version, original) and self.selected.matches_history(heads)

    def save_sentence(self):
        title = re.sub(r"[^\w ·.-]+", "", self.data["title"])[:80] or "所选项目"
        return f"确认保存业务地图 {title} · {len(self.keys)} 份资料的索引与解读 [{self.version[:16]}]"

    def _save_record(self, decision):
        record = dict(schema="lw-map/1", version=self.version, decision=decision, guide=self.guide,
                      files={k: v["sha256"] for k, v in self.selected.files.items()})
        if self.selected.revisions:
            record["heads"] = self.selected.revisions
        content = (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode()
        if len(content) > MAX_BYTES:
            raise ValueError("共享地图超过 2 MiB，请精简解读。")
        return record, content

    def _save_target(self, record):
        dest = ".requirements/atlas/" + self.version + ".json"
        path, exists = checked_path(self.project, dest)
        parent = self.project
        for directory in (path.parent.parent, path.parent):
            name = directory.relative_to(self.project).as_posix()
            _, info = checked_path(self.project, name)
            if info and not stat.S_ISDIR(info.st_mode):
                raise ValueError(f"{name} 已被占用，保存业务地图需要目录。请核对原件后重新预览。")
            if info:
                parent = directory
        if exists:
            prior = parse_json(readable(self.project, dest).decode())
            if not isinstance(prior, dict) or prior != {**record, "decision": prior.get("decision")}:
                raise ValueError("同版地图内容已有差异，已保留原件。")
        else:
            # Check the directory where the first new entry belongs, without
            # creating a probe. On POSIX writer_lock also opens atlas for reading.
            access = os.W_OK | os.X_OK
            if os.name != "nt" and parent == path.parent:
                access |= os.R_OK
            if not parent.stat().st_mode & 0o222 or not os.access(parent, access):
                name = "项目根目录" if parent == self.project else parent.relative_to(self.project).as_posix()
                raise ValueError(f"无法在 {name} 写入业务地图。请核对目录权限后重新预览。")
        return path, exists

    def prepare_save(self):
        """Offer confirmation only after checking the same inputs used for publication."""
        if not all(self.selected.revisions.values()):
            raise ValueError(NO_COMMIT)
        missing = [s["id"] for s in self.selected.sources if not s["count"]]
        if not self.keys or missing:
            scope = "、".join(missing) or "所选范围"
            raise ValueError(f"{scope} 缺少可读资料。请用 --source 补选，或移除无效来源后重新预览。")
        self.selected.verify_guide_paths(self.guide)
        self.selected.verify()
        # The three host IDs must be nonempty. Measure the smallest possible
        # receipt here and recheck the real serialized bytes after consent.
        minimum, _ = self._save_record(dict(thread="x", turn="x", item="x", sha256="0" * 64))
        self._save_target(minimum)
        return self.save_sentence()

    def preview_save(self):
        if not all(self.selected.revisions.values()):
            return NO_COMMIT
        sentence = self.prepare_save()
        if Path(__file__).resolve().parents[3].name == ".claude":
            return (f"地图版本 [{self.version[:16]}]。Claude Code 仅可预览。"
                    "请转交 Codex 桌面主会话，用相同来源和解读重新运行 --preview-save，"
                    "核对版本并取得本人明确同意后，再用 --save-map 保存。")
        return sentence

    def save(self):
        from codex_host import require_decision
        sentence = self.prepare_save()
        permit = require_decision(self.project, sentence)
        record, content = self._save_record(permit)
        path, _ = self._save_target(record)
        path.parent.mkdir(parents=True, exist_ok=True)
        with writer_lock(path.parent):
            self.selected.verify()
            require_decision(self.project, sentence, previous=permit)
            _, exists = self._save_target(record)
            if not exists:
                atomic(path, content)
        return path.relative_to(self.project).as_posix()

    def answer(self, handler, route, query):
        mime, policy, download = "application/json; charset=utf-8", None, None
        status = 200
        q = parse_qs(query, keep_blank_values=True)
        if route not in {"/api/atlas", "/api/atlas/check", "/api/atlas/file"}:
            raise ReaderError("只读地图没有这个入口。", 404)
        reselect = route == "/api/atlas" and "reselect" in q
        if ((route != "/api/atlas" and q.get("snapshot") != [self.version])
                or (reselect and q["reselect"] != [self.version])):
            raise ReaderError("地图版本已变化，请重新打开。", 409)
        with self.selected.lock:
            try:
                if route == "/api/atlas/file":
                    ids = q.get("id", [])
                    if len(ids) != 1 or ids[0] not in self.keys:
                        raise ReaderError("没有选择这份资料。", 404)
                    self.selected.authorize()
                    key = self.keys[ids[0]]
                    info = self.selected.files[key]
                    data = self.selected.original(key)
                    if info["kind"] == "attachment":
                        body, mime, policy = data, source_mime(key), "sandbox; default-src 'none'"
                        if mime == "application/pdf":
                            download = Path(key).name
                    else:
                        text, links = render_text(key, data, self.selected)
                        body = json.dumps(dict(snapshot=self.version, key=ids[0], text=text, links=links),
                                          ensure_ascii=False).encode()
                elif route == "/api/atlas/check":
                    body = json.dumps({"snapshot": self.version}).encode()
                else:
                    body = self.body
                # Include the final authorization check for files, search, and
                # map data. A stale server stays closed until explicit reselect.
                self.selected.verify(reselect=reselect)
            except (ValueError, OSError) as error:
                if getattr(error, "status", None) == 404 and route == "/api/atlas/file" and (
                        len(q.get("id", [])) != 1 or q["id"][0] not in self.keys):
                    raise
                self.selected.invalid = True
                # A viewer denied its very first map needs the original version
                # for an explicit retry. Never return the map itself on failure.
                if route != "/api/atlas" or getattr(handler, "headers", {}).get("Accept") != "application/json":
                    raise ReaderError(LOST, 409) from None
                status = 409
                body = json.dumps(dict(error=LOST, snapshot=self.version), ensure_ascii=False).encode()
        handler.answer(status, body, mime, policy, download)


def arguments(parser):
    parser.add_argument("--map", nargs="?", const="", metavar="GUIDE", help="业务地图，可给解读 JSON 或 - 读取标准输入")
    parser.add_argument("--source", action="append", default=[], metavar="ID=PATH", help="仅选择该文件或目录，允许多次")
    parser.add_argument("--bindings", help="个人来源代号到本机目录或文件的 JSON 映射")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--brief", action="store_true", help="输出与网页同版的聊天摘要")
    mode.add_argument("--json", action="store_true", help="输出同版的 AI 结构化记录")
    mode.add_argument("--preview-save", action="store_true", help="只读预览保存范围与确认句")
    mode.add_argument("--save-map", action="store_true", help="核实当前主会话明确要求后保存该版本")


def start(args):
    if args.entry or args.tasks:
        raise ValueError("地图与单卡入口请分开使用。用 --source 指定地图的每份资料。")
    watched = []
    if args.map == args.bindings == "-":
        raise ValueError("标准输入一次只能提供一份资料。")
    guide = document(args.map, watched, args.project) if args.map else {}
    aliases = mapping(args.source)
    if args.bindings:
        local = document(args.bindings, watched, args.project)
        if not all(isinstance(s, str) and s for s in local.values()):
            raise ValueError("来源位置需要非空文字。")
        aliases = mapping(args.source + [key + "=" + path for key, path in local.items()])
    if not aliases and not guide.get("sources"):
        raise ValueError("请用 --source 选择文件或目录。例如 --map --source prd=docs/product。")
    reader = Atlas(args.project, aliases, guide, watched)
    if args.json:
        print_json(reader.data, indent=None)
    elif args.preview_save:
        print_text("共享来源代号、相对位置、版本摘要和本次解读。本机映射不保存。", sys.stdout)
        for source in reader.selected.sources:
            print_text(f'{source["id"]} {source["label"]} {source["status"]} {source["version"]} '
                       f'{source["count"]} 份', sys.stdout)
        print_text(reader.preview_save(), sys.stdout)
    elif args.save_map:
        print_text(reader.save(), sys.stdout)
    else:
        print_text(brief(reader.data), sys.stdout)
        if not args.brief:
            sys.stdout.flush()
            return reader
