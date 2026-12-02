#!/usr/bin/env python3
"""Publish a business requirement as a portable JSON record and an offline handbook."""
import argparse
from contextlib import contextmanager
from copy import deepcopy
import hashlib
from html import escape
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import quote, urlsplit

FORMAT = "panorama/1"
PUBLICATION = {"human": "handbook.html", "agent": "model.json"}
KINDS = {"rule": "业务规则", "contract": "接口契约", "decision": "业务决定",
         "implementation": "实际实现", "verification": "验证观察", "gap": "未决与缺口", "activity": "执行记录"}
OBSERVATION = {"expected": "预期", "actual": "实际观察", "environment": "环境与条件", "limitations": "结论边界"}
AFFECTS_EVIDENCE = {"rule", "contract", "decision", "implementation"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def read_json(path):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, "重复的 JSON 字段：" + key)
            value[key] = item
        return value
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def fields(value, required, optional):
    require(isinstance(value, dict), "需要 JSON 对象")
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    require(not missing, "缺少字段：" + ", ".join(sorted(missing)))
    require(not extra, "未知字段：" + ", ".join(sorted(extra)))


def string(value):
    require(isinstance(value, str) and value.strip() and "\0" not in value, "需要非空文字")


def string_list(value):
    require(isinstance(value, list), "需要文字数组")
    for item in value:
        string(item)


def object_list(work, key):
    items = work.get(key, [])
    require(isinstance(items, list) and all(isinstance(item, dict) for item in items), key + " 需要对象数组")
    return items


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[\w-][\w.-]*", value), "ID 应由文字、数字、点、连字符或下划线组成")


def revision(value, highest):
    require(type(value) is int and 1 <= value <= highest, "版次无效")


def applicability(record, work, features):
    targets = record.get("features", [])
    latest = (max([work["scopeRevision"], *(features[key]["revision"] for key in targets)])
              if targets else work["contextRevision"])
    return {"latestRelevantRevision": latest, "needsReview": latest > record["revision"]}


def validate(model):
    fields(model, ["protocol", "work"], [])
    require(model["protocol"] == {"version": FORMAT, "publication": PUBLICATION},
            "仅支持 panorama/1，已有其他格式的需求卡保留原件")
    work = model["work"]
    fields(work, ["id", "title", "goal", "source", "raw_request", "revision", "scopeRevision", "contextRevision"],
           ["scope", "features", "records", "next"])
    identifier(work["id"])
    for key in ("title", "goal", "source", "raw_request"):
        string(work[key])
    require(type(work["revision"]) is int and work["revision"] >= 1, "需求版次无效")
    revision(work["contextRevision"], work["revision"])
    revision(work["scopeRevision"], work["contextRevision"])
    for key in ("scope", "next"):
        string_list(work.get(key, []))
    indexed = {}
    for group in ("features", "records"):
        index = {}
        for item in object_list(work, group):
            if group == "features":
                fields(item, ["id", "title", "revision"], ["description", "next"])
                if "description" in item:
                    string(item["description"])
                string_list(item.get("next", []))
            else:
                fields(item, ["id", "kind", "title", "detail", "revision"],
                       ["features", "sources", "supersedes", "applicability", *OBSERVATION])
                require(isinstance(item["kind"], str) and item["kind"] in KINDS, "未知记录类型")
                string(item["detail"])
                for key in OBSERVATION:
                    if key in item:
                        string(item[key])
                string_list(item.get("sources", []))
                refs = item.get("features", [])
                string_list(refs)
                require(len(refs) == len(set(refs)) and all(key in indexed["features"] for key in refs),
                        "功能关联不存在或重复：" + str(item.get("id")))
                if "supersedes" in item:
                    identifier(item["supersedes"])
            identifier(item["id"])
            string(item["title"])
            revision(item["revision"], work["revision"])
            if group == "features" or item["kind"] in AFFECTS_EVIDENCE:
                revision(item["revision"], work["contextRevision"])
            if group == "records":
                if item["kind"] == "verification":
                    require(canonical(item.get("applicability")) == canonical(applicability(item, work, indexed["features"])),
                            "验证适用性与当前功能和业务范围不一致：" + item["id"])
                else:
                    require("applicability" not in item, "仅验证观察包含 applicability")
            require(item["id"] not in index, group + " ID 重复：" + item["id"])
            index[item["id"]] = item
        indexed[group] = index
    for feature in indexed["features"].values():
        targets = feature.get("next", [])
        require(len(targets) == len(set(targets)) and all(key in indexed["features"] for key in targets),
                "后续业务操作不存在或重复：" + feature["id"])
    records = indexed["records"]
    for record in records.values():
        seen = {record["id"]}
        while "supersedes" in record:
            older = record["supersedes"]
            require(older in records and older not in seen and records[older]["kind"] == record["kind"],
                    "订正必须关联同类型历史记录，且不能形成循环：" + older)
            seen.add(older)
            record = records[older]


def make_model(draft, previous=None):
    require(isinstance(draft, dict), "草稿应为 work 对象")
    work = deepcopy(draft)
    old = previous["work"] if previous else {}
    version = old.get("revision", 0) + 1
    if "revision" in work:
        require(type(work["revision"]) is int and work["revision"] == old.get("revision"),
                "草稿版次与当前记录不一致；重新读取后合并改动")
    if old:
        for key in ("id", "raw_request", "source"):
            require(work.get(key) == old[key], "保留原需求 " + key + "，目标变化可写入 goal 与决定记录")
    scope_changed = any(work.get(key) != old.get(key) for key in ("goal", "scope"))
    changed_features = set()
    context_changed = False

    def mark_record(item):
        nonlocal scope_changed, context_changed
        if item and item["kind"] in AFFECTS_EVIDENCE:
            context_changed = True
            if item.get("features"):
                string_list(item["features"])
                changed_features.update(item["features"])
            else:
                scope_changed = True

    for group in ("features", "records"):
        history = {item["id"]: item for item in old.get(group, [])}
        for item in object_list(work, group):
            identifier(item.get("id"))
            before = history.pop(item["id"], None)
            item.pop("revision", None)
            if item.get("kind") == "verification":
                item.pop("applicability", None)
            old_content = {k: v for k, v in (before or {}).items() if k not in ("revision", "applicability")}
            same = item == old_content
            if before and group == "records":
                require(item.get("kind") == before["kind"], "已有记录 ID 不能改变类型：" + item["id"])
                if before["kind"] in ("decision", "verification"):
                    require(same, "用新记录的 supersedes 订正历史决定或观察：" + item["id"])
            if not same:
                if group == "features":
                    context_changed = True
                elif isinstance(item.get("kind"), str):
                    mark_record(before)
                    mark_record(item)
            item["revision"] = before["revision"] if same else version
        if group == "records":
            require(not any(item["kind"] in ("decision", "verification") for item in history.values()),
                    "保留历史决定及观察，可添加 supersedes 订正")
            for removed in history.values():
                mark_record(removed)
        else:
            context_changed |= bool(history)
    work["revision"] = version
    work["scopeRevision"] = version if scope_changed or not old else old["scopeRevision"]
    work["contextRevision"] = version if scope_changed or context_changed or not old else old["contextRevision"]
    features = {item["id"]: item for item in work.get("features", [])}
    for key in changed_features & features.keys():
        features[key]["revision"] = version
    for item in work.get("records", []):
        if item.get("kind") == "verification":
            string_list(item.get("features", []))
            require(all(key in features for key in item.get("features", [])), "验证观察关联了不存在的功能")
            item["applicability"] = applicability(item, work, features)
    model = {"protocol": {"version": FORMAT, "publication": PUBLICATION}, "work": work}
    validate(model)
    if previous and dict(work, revision=old["revision"]) == old:
        return previous
    return model


def reference_href(value):
    if value != value.strip() or any(ord(char) < 32 for char in value) or "\\" in value or value.startswith("/"):
        return None
    try:
        url = urlsplit(value)
        if url.scheme in ("http", "https") and url.hostname:
            return value
        # A filename such as rules.md:12 would otherwise be interpreted as a URI scheme.
        url = urlsplit(re.sub(r"^([^?#]+?):\d+(?::\d+)?(?=[?#]|$)", r"\1", value))
        if not url.scheme and not url.netloc and ("/" in url.path or Path(url.path).suffix):
            path = quote(url.path, safe="/.%")
            return path + (("?" + url.query) if url.query else "") + (("#" + url.fragment) if url.fragment else "")
    except ValueError:
        return None
    return None


def reference(value):
    href = reference_href(value)
    return f'<a href="{escape(href, quote=True)}">{escape(value)}</a>' if href else escape(value)


def links(items):
    return "<ul>" + "".join("<li>" + item + "</li>" for item in items) + "</ul>"


def render(model):
    validate(model)
    work = model["work"]
    features = work.get("features", [])
    records = work.get("records", [])
    feature_by_id = {item["id"]: item for item in features}
    record_by_id = {item["id"]: item for item in records}

    def jump(prefix, item):
        return f'<a href="#{prefix}-{escape(item["id"])}">{escape(item["title"])}</a>'

    def related(record):
        return set(record.get("features", []))

    def show_record(item):
        rows = []
        if item.get("features"):
            rows.append(("关联功能", " · ".join(jump("feature", feature_by_id[key]) for key in item["features"])))
        for key, label in OBSERVATION.items():
            if key in item:
                rows.append((label, escape(item[key])))
            elif item["kind"] == "verification" and key != "limitations":
                rows.append((label, "未记录"))
        if item.get("sources"):
            rows.append(("依据与附件", links(map(reference, item["sources"]))))
        elif item["kind"] == "verification":
            rows.append(("依据与附件", "尚无可打开的验证材料"))
        if item.get("supersedes"):
            rows.append(("订正此前记录", jump("record", record_by_id[item["supersedes"]])))
        newer = [other for other in records if other.get("supersedes") == item["id"]]
        if newer:
            rows.append(("后续订正", " · ".join(jump("record", other) for other in newer)))
        if item.get("applicability", {}).get("needsReview"):
            latest = item["applicability"]["latestRelevantRevision"]
            rows.append(("适用范围", f"关联的需求范围、功能或依据在 v{latest} 有更新，请复核这次观察是否仍适用。"))
        metadata = "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in rows)
        return (f'<details class="record" id="record-{escape(item["id"])}"><summary><span>{escape(item["title"])}</span>'
                f'<small>{escape(item["id"])} · v{item["revision"]}</small></summary>'
                f'<div class="body"><p>{escape(item["detail"])}</p><dl>{metadata}</dl></div></details>')

    sections = []
    if features:
        cards = []
        for feature in features:
            attached = [f'<small>{KINDS[item["kind"]]}</small> · ' + jump("record", item)
                        for item in records if feature["id"] in related(item)]
            flow = [jump("feature", feature_by_id[key]) for key in feature.get("next", [])]
            cards.append(f'<article id="feature-{escape(feature["id"])}"><small>{escape(feature["id"])}</small>'
                         f'<h3>{escape(feature["title"])}</h3><p>{escape(feature.get("description", ""))}</p>'
                         + ('<div class="flow"><strong>后续业务操作</strong> → ' + " · ".join(flow) + "</div>" if flow else "")
                         + (links(attached) if attached else "") + "</article>")
        sections.append(("features", "功能与关联", '<div class="features">' + "".join(cards) + "</div>"))
    for key, label in KINDS.items():
        members = [item for item in records if item["kind"] == key]
        if members:
            sections.append((key, label, "".join(show_record(item) for item in members)))
    if work.get("next"):
        sections.append(("next", "接手后从这里继续", links(map(escape, work["next"]))))
    nav = "".join(f'<a href="#{key}">{label}</a>' for key, label, _ in sections)
    body = "".join(f'<section id="{key}"><h2>{label}</h2>{value}</section>' for key, label, value in sections)
    scope = ("<h3>本期范围</h3>" + links(map(escape, work["scope"]))) if work.get("scope") else ""
    data = canonical({"model": model}).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    template = Path(__file__).with_name("panorama.html").read_text(encoding="utf-8")
    parts = {"HASH": hashlib.sha256(canonical(model).encode()).hexdigest(), "TITLE": escape(work["title"]),
             "ID": escape(work["id"]), "VERSION": str(work["revision"]), "GOAL": escape(work["goal"]),
             "REQUEST": escape(work["raw_request"]), "SOURCE": reference(work["source"]), "SCOPE": scope,
             "NAV": nav, "SECTIONS": body, "DATA": data}
    return re.sub(r"@@([A-Z]+)@@", lambda match: parts[match[1]], template)


def atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".panorama-", delete=False) as stream:
        name = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            name.unlink(missing_ok=True)
            raise
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


@contextmanager
def writer_lock(card):
    if os.name == "nt":
        # Exclusive creation with delete-on-close releases the name even after process death.
        fd = os.open(card / ".panorama-write.lock", os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_TEMPORARY)
    else:
        import fcntl
        fd = os.open(card, os.O_RDONLY)
    try:
        if os.name != "nt":
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def safe_pair(card):
    paths = [card / name for name in ("model.json", "handbook.html")]
    for path in [card, *paths]:
        require(not path.is_symlink() and not (path.exists() and getattr(path.lstat(), "st_file_attributes", 0) & 0x400),
                "不能修改链接路径：" + str(path))
    return paths


def check_page(path, model):
    require(path.read_text(encoding="utf-8") == render(model),
            "handbook.html 与当前模型生成的页面不一致；核对原件后可用 repair 重新生成")


def publish(command, card, input_path=None, expected=None):
    card = Path(card).absolute()
    model_path, page_path = safe_pair(card)
    if command == "check":
        model = read_json(model_path)
        validate(model)
        check_page(page_path, model)
        return model
    if input_path is not None:
        require(input_path.resolve() not in (model_path.resolve(), page_path.resolve()), "草稿须与已发布文件分开")
        draft = read_json(input_path)
    if command == "create":
        model = make_model(draft)
        page = render(model).encode()
        card.mkdir(parents=True)
        try:
            with writer_lock(card):
                try:
                    atomic(model_path, (json.dumps(model, ensure_ascii=False, indent=2) + "\n").encode())
                    atomic(page_path, page)
                except BaseException:
                    model_path.unlink(missing_ok=True)
                    page_path.unlink(missing_ok=True)
                    raise
        except BaseException:
            if not any(card.iterdir()):
                card.rmdir()
            raise
        return model
    with writer_lock(card):
        model_path, page_path = safe_pair(card)
        previous = read_json(model_path)
        validate(previous)
        require(previous["work"]["revision"] == expected, "版次冲突；请重新读取并合并改动")
        if command == "repair":
            atomic(page_path, render(previous).encode())
            return previous
        require(command == "update", "未知操作")
        check_page(page_path, previous)
        model = make_model(draft, previous)
        if model is previous:
            return previous
        old_page = page_path.read_bytes()
        atomic(page_path, render(model).encode())
        try:
            atomic(model_path, (json.dumps(model, ensure_ascii=False, indent=2) + "\n").encode())
        except BaseException:
            atomic(page_path, old_page)
            raise
        return model


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "update", "check", "repair"):
        command = commands.add_parser(name)
        command.add_argument("card", type=Path, help="需求全景目录")
        if name in ("create", "update"):
            command.add_argument("--input", required=True, type=Path, help="独立的 work JSON 草稿")
        if name in ("update", "repair"):
            command.add_argument("--revision", required=True, type=int, help="刚读取的当前版次")
    args = parser.parse_args(argv)
    try:
        model = publish(args.command, args.card, getattr(args, "input", None), getattr(args, "revision", None))
        print(f'{model["work"]["id"]} v{model["work"]["revision"]} · {args.card}')
        return 0
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
