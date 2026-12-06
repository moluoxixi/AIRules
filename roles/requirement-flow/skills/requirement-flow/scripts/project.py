#!/usr/bin/env python3
"""维护任务、产品需求与产品功能的同源全景图。"""
import argparse
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
import re
from runpy import run_path
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parent
common = run_path(str(HERE / "panorama.py"))
require = common["require"]
fields = common["fields"]
string = common["string"]
string_list = common["string_list"]
item_id = common["identifier"]
SCHEMA = "project-panorama/1"
GROUP = {"requirement": "requirements", "feature": "features", "task": "tasks"}


@lru_cache(maxsize=1)
def view():
    return run_path(str(HERE / "project_view.py"))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def objects(value):
    require(isinstance(value, list) and all(isinstance(x, dict) for x in value), "需要对象列表")
    return value


def by_id(items, key):
    for item in items:
        if item["id"] == key:
            return item
    raise ValueError("没有找到标识：" + str(key))


def position(number, length):
    require(type(number) is int and 1 <= number <= length, "引用的修订或上下文不存在：" + str(number))
    return number - 1


def at_version(items, ref):
    fields(ref, ["id", "revision"], [])
    item_id(ref["id"])
    item = by_id(items, ref["id"])
    return item["versions"][position(ref["revision"], len(item["versions"]))]


def sourced(value):
    for key in ("detail", "source", "recordedAt"):
        string(value[key])
    binding = value["sourceBinding"]
    fields(binding, ["status"], ["sha256"])
    require(binding["status"] in ("bound", "missing", "unavailable", "external", "text"), "来源状态无效")
    if binding["status"] == "bound":
        require(isinstance(binding.get("sha256"), str) and
                re.fullmatch(r"[a-f0-9]{64}", binding["sha256"]), "来源摘要无效")
    else:
        require("sha256" not in binding, "未绑定的来源不能有摘要")


def validate(model):
    fields(model, ["schema", "revision", *GROUP.values()], [])
    require(model["schema"] == SCHEMA, "目录中已有其他格式，保留原件；请检查项目路径")
    require(type(model["revision"]) is int and model["revision"] >= 1, "项目版次无效")
    for group in GROUP.values():
        ids = set()
        for item in objects(model[group]):
            item_id(item.get("id"))
            string(item.get("title"))
            require(item["id"] not in ids, "同类标识重复：" + item["id"])
            ids.add(item["id"])
    for group in ("features", "requirements"):
        for item in model[group]:
            fields(item, ["id", "title", "versions"], [])
            versions = objects(item["versions"])
            require(versions and item["title"] == versions[-1].get("title"), "当前标题与最近修订不符")
            for n, v in enumerate(versions, 1):
                extra = ["features"] if group == "requirements" else ["environment", "role", "baseline"]
                fields(v, ["revision", "title", "detail", "source", "sourceBinding", "recordedAt", *extra], [])
                require(type(v["revision"]) is int and v["revision"] == n, "产品修订必须连续")
                string(v["title"])
                sourced(v)
                if group == "features":
                    for k in extra:
                        string(v[k])
                else:
                    string_list(v["features"])
                    require(len(set(v["features"])) == len(v["features"]), "功能关联重复")
                    for key in v["features"]:
                        by_id(model["features"], key)
    for task in model["tasks"]:
        fields(task, ["id", "title", "detail", "source", "sourceBinding", "recordedAt", "contexts", "results"], [])
        sourced(task)
        for n, ctx in enumerate(objects(task["contexts"]), 1):
            fields(ctx, ["revision", "recordedAt", "requirements", "features", "baseline"], [])
            require(type(ctx["revision"]) is int and ctx["revision"] == n, "任务上下文必须连续")
            string(ctx["recordedAt"])
            string_list(ctx["baseline"])
            require(ctx["baseline"] or ctx["features"] or ctx["requirements"], "任务上下文为空")
            for group in ("requirements", "features"):
                seen = set()
                for ref in objects(ctx[group]):
                    at_version(model[group], ref)
                    pair = (ref["id"], ref["revision"])
                    require(pair not in seen, "固定版本关联重复")
                    seen.add(pair)
        for result in objects(task["results"]):
            fields(result, ["context", "detail", "source", "sourceBinding", "recordedAt"], ["gap"])
            sourced(result)
            if result["context"] is not None:
                position(result["context"], len(task["contexts"]))
            if "gap" in result:
                string(result["gap"])


def parse_ref(value):
    key, sep, version = value.rpartition("@")
    item_id(key)
    require(sep and re.fullmatch(r"[1-9][0-9]*", version), "请用 标识@修订号 固定历史版本")
    return {"id": key, "revision": int(version)}


def add_context(task, args):
    previous = task["contexts"][-1] if task["contexts"] else {}
    ctx = {"baseline": args.baseline if args.baseline is not None else previous.get("baseline", [])}
    for name in ("requirement", "feature"):
        raw = getattr(args, name)
        ctx[GROUP[name]] = ([parse_ref(ref) for ref in raw] if raw is not None else previous.get(GROUP[name], []))
    if not any(ctx.values()) or all(previous.get(key) == val for key, val in ctx.items()):
        return
    ctx.update(revision=len(task["contexts"]) + 1, recordedAt=now())
    task["contexts"].append(ctx)


def new_id(kind):
    return kind + "-" + uuid4().hex[:12]


def observation(args, project):
    return {"detail": args.detail if args.detail is not None else args.title, "source": args.source,
            "sourceBinding": common["source_binder"](project, project)(args.source)}


def product_edit(model, args, project):
    kind = args.command
    items = model[GROUP[kind]]
    v = {"title": args.title, **observation(args, project)}
    if kind == "feature":
        v.update(environment=args.environment, role=args.role, baseline=args.baseline)
    if args.id:
        require(args.revision is not None, "更新前请读取该条目当前修订，并用 --revision 指定")
        item = by_id(items, args.id)
        require(args.revision == len(item["versions"]), "产品修订冲突；请重读现有修订再合并")
    else:
        require(args.revision is None, "创建新条目无需指定修订")
        matches = [] if args.new else [x for x in items if x["title"] == args.title]
        require(len(matches) <= 1, "同名条目有多个，请用 --id 选择：" + ", ".join(x["id"] for x in matches))
        item = matches[0] if matches else None
        if item is None:
            item = {"id": new_id(kind), "title": args.title, "versions": []}
            items.append(item)
    previous = item["versions"][-1] if item["versions"] else {}
    if kind == "requirement":
        v["features"] = args.feature if args.feature is not None else previous.get("features", [])
    else:
        previous = next((x for x in reversed(item["versions"])
                         if (x["environment"], x["role"]) == (v["environment"], v["role"])), {})
    if all(previous.get(k) == val for k, val in v.items()) and item["title"] == v["title"]:
        return item, previous["revision"]
    require(args.id or not item["versions"],
            "已有同名条目：" + item["id"] + "；用 --id 和 --revision 更新，确实独立的业务条目可用 --new")
    v.update(revision=len(item["versions"]) + 1, recordedAt=now())
    item["versions"].append(v)
    item["title"] = args.title
    return item, v["revision"]


def mutate(model, args, project):
    if args.command in ("requirement", "feature"):
        return product_edit(model, args, project)
    if args.command == "open":
        task = {"id": new_id("task"), "title": args.title, **observation(args, project),
                "recordedAt": now(), "contexts": [], "results": []}
        model["tasks"].append(task)
        add_context(task, args)
        return task, None
    task = by_id(model["tasks"], args.task)
    if args.command == "link":
        require(args.baseline or args.requirement or args.feature, "请指定新关联的固定版本或当时的系统基线")
        add_context(task, args)
    else:
        require(args.context is not None or len(task["contexts"]) <= 1,
                "任务有多个历史上下文，请用 --context 指定本次结果实际采用的编号")
        number = args.context if args.context is not None else (len(task["contexts"]) or None)
        result = {"context": number, **observation(args, project)}
        if args.gap is not None:
            result["gap"] = args.gap
        if not task["results"] or any(task["results"][-1].get(k) != v for k, v in result.items()):
            task["results"].append({**result, "recordedAt": now()})
    return task, None


def task_resume(model, query):
    tasks = model["tasks"]
    def candidates(items):
        return {"candidates": [{k: x[k] for k in ("id", "title", "detail", "source")} for x in items]}

    if not query:
        return candidates(tasks)
    task = next((x for x in tasks if x["id"] == query), None)
    if not task:
        matches = ([x for x in tasks if query.casefold() == x["title"].casefold()]
                   or [x for x in tasks if query.casefold() in x["title"].casefold()])
        require(matches, "未找到任务，可查旧卡 .requirements/{active,archive}/ 或项目阅读器")
        if len(matches) > 1:
            return candidates(matches)
        task = matches[0]
    pinned = {"requirements": {}, "features": {}}
    linked = {"requirements": set(), "features": set()}
    for ctx in task["contexts"]:
        for group, versions in pinned.items():
            for ref in ctx[group]:
                linked[group].add(ref["id"])
                versions[f'{ref["id"]}@{ref["revision"]}'] = at_version(model[group], ref)
    current = {"requirements": {}, "features": {}}
    for item in model["requirements"]:
        if item["id"] in linked["requirements"]:
            latest = item["versions"][-1]
            current["requirements"][item["id"]] = latest
            linked["features"].update(latest["features"])
    for item in model["features"]:
        if item["id"] in linked["features"]:
            scopes = {(v["environment"], v["role"]): v for v in item["versions"]}
            current["features"][item["id"]] = list(scopes.values())
    return {"id": task["id"], "task": task, "pinned": pinned, "current": current}


def check_projection(page, model):
    recovery = (f'可单独读取 {page.with_name("model.json")}；'
                f'用 repair --revision {model["revision"]} 从该版模型恢复图页')
    try:
        actual = page.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise ValueError(f"无法读取全景图 {page}；{recovery}") from error
    require(any(actual == common["page_text"](candidate) for candidate in view()["published_pages"](model)),
            "全景图与模型不一致；" + recovery)


def execute(args):
    project = Path(args.project).absolute()
    require(project.is_dir(), "项目目录不存在")
    card = project / ".requirements" / "panorama"
    model_path, page_path = common["safe_pair"](card)
    paths = {"model": str(model_path), "handbook": str(page_path)}
    if args.command in ("resume", "check"):
        if not model_path.exists():
            require(not page_path.exists(), f"图页缺少配对模型；请从备份恢复 {model_path} 后运行 check")
            require(args.command == "resume" and not args.task,
                    "未找到项目任务，可查旧卡 .requirements/{active,archive}/ 或项目阅读器")
            return {"candidates": []}
        model = common["read_json"](model_path)
        validate(model)
        check_projection(page_path, model)
        info = task_resume(model, args.task) if args.command == "resume" else {}
        if "id" in info:
            paths["handbook"] += "#task-" + info["id"]
        return {**info, **paths, "projectRevision": model["revision"]}
    if args.command in ("open", "requirement", "feature"):
        card.mkdir(parents=True, exist_ok=True)
    with common["writer_lock"](card):
        common["safe_pair"](card)
        exists = model_path.exists()
        if exists:
            model = common["read_json"](model_path)
            validate(model)
            if args.command == "repair":
                require(args.revision == model["revision"], "项目修订冲突")
                common["atomic"](page_path, view()["render"](model).encode())
                return {**paths, "projectRevision": model["revision"]}
            check_projection(page_path, model)
        else:
            require(args.command in ("open", "requirement", "feature"), "尚未建立项目全景图")
            require(not any(p.name != ".panorama-write.lock" for p in card.iterdir()), "全景目录已有其他文件，保留原件")
            model = {"schema": SCHEMA, "revision": 0, "tasks": [], "requirements": [], "features": []}
        previous = common["canonical"](model)
        item, observed = mutate(model, args, project)
        if common["canonical"](model) != previous:
            model["revision"] += 1
            validate(model)
            page = view()["render"](model).encode()
            data = (json.dumps(model, ensure_ascii=False, indent=2) + "\n").encode()
            # JSON commits the change. A stopped process can regenerate either interrupted page from it.
            if exists:
                old_page = page_path.read_bytes()
                common["atomic"](page_path, page)
                try:
                    common["atomic"](model_path, data)
                except BaseException:
                    common["atomic"](page_path, old_page)
                    raise
            else:
                common["atomic"](model_path, data)
                common["atomic"](page_path, page)
        kind = args.command if args.command in ("requirement", "feature") else "task"
        paths["handbook"] += "#" + kind + "-" + item["id"]
        info = {"id": item["id"], "projectRevision": model["revision"]}
        if observed is not None:
            paths["handbook"] += "@v" + str(observed)
            info.update(revision=observed, latestRevision=len(item["versions"]))
        elif args.command == "result":
            info["context"] = item["results"][-1]["context"]
        else:
            info["context"] = len(item["contexts"]) or None
        return {**info, **paths}


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="项目根目录；本地来源相对于这里")
    cmds = parser.add_subparsers(dest="command", required=True)
    for name, usage in (("open", "新开任务卡"), ("resume", "按标识/标题接手；省略条件则列出候选"),
                        ("requirement", "记录已确认的产品需求修订"), ("feature", "记录指定范围内的功能观察"),
                        ("link", "为任务固定当时使用的版本和基线"), ("result", "把结果、证据和遗留关联到当时的上下文"),
                        ("check", "核对 JSON、引用和人读图页"), ("repair", "用指定版次的 JSON 重新生成图页")):
        p = cmds.add_parser(name, help=usage, description=usage)
        if name in ("resume", "link", "result"):
            p.add_argument("task", nargs="?" if name == "resume" else None)
        if name in ("open", "requirement", "feature"):
            p.add_argument("--title", required=True)
        if name in ("open", "requirement", "feature", "result"):
            p.add_argument("--source", required=True, help="原话、外部地址或项目根相对文件")
            p.add_argument("--detail", required=name != "open", help="任务原话、采用的需求条款、实测观察或结果")
        if name in ("requirement", "feature"):
            identity = p.add_mutually_exclusive_group()
            identity.add_argument("--id", help="已有产品条目标识；新建时由工具生成")
            identity.add_argument("--new", action="store_true", help="明确创建一个独立的同名产品条目")
            p.add_argument("--revision", type=int, help="更新前的条目 latestRevision；回执中 revision 才是本次采用的版本")
        if name == "requirement":
            p.add_argument("--feature", action="append", help="受该版需求影响的功能标识；省略则保留已有关系")
            p.add_argument("--clear-features", action="store_const", const=[], dest="feature",
                           help="明确移除新版需求的所有功能关联")
        if name == "feature":
            for flag in ("environment", "role", "baseline"):
                p.add_argument("--" + flag, required=True)
        if name in ("open", "link"):
            for flag in ("requirement", "feature"):
                p.add_argument("--" + flag, action="append", help="可重复：固定的标识@修订；省略沿用上一上下文")
            p.add_argument("--baseline", action="append", help="当时的仓库/提交、部署/环境或未知范围，可重复")
        if name == "result":
            p.add_argument("--context", type=int, help="结果所依据的任务上下文编号；有多个时须指定")
            p.add_argument("--gap", help="待验证的范围、未决的问题或下一步")
        if name == "repair":
            p.add_argument("--revision", required=True, type=int)
    return parser


def main(argv=None):
    args = cli().parse_args(argv)
    try:
        receipt = execute(args)
        output = json.dumps(receipt, ensure_ascii=False, indent=2)
        try:
            output.encode(sys.stdout.encoding or "utf-8")
        except UnicodeEncodeError:
            output = json.dumps(receipt, ensure_ascii=True, indent=2)
        print(output)
        return 0
    except (OSError, ValueError) as error:
        common["print_message"](str(error), sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
