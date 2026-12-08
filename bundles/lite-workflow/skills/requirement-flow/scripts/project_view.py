"""Offline projection of the project's task, product requirement and feature records."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from html import escape
from pathlib import Path
from runpy import run_path
from urllib.parse import unquote, urlsplit


@lru_cache(maxsize=1)
def _panorama():
    return run_path(str(Path(__file__).with_name("panorama.py")))


def source_href(value):
    href = _panorama()["reference_href"](value)
    if not href or urlsplit(href).scheme:
        return href
    path = unquote(urlsplit(href).path)
    if path.startswith("/") or "\\" in path:
        return None
    depth = 0
    for part in path.split("/"):
        if part not in ("", "."):
            depth += -1 if part == ".." else 1
        if depth < 0:
            return None
    return "../../" + href


def citation(item, key):
    value = item["source"]
    binding = item["sourceBinding"]
    href = source_href(value)
    if href and not urlsplit(href).scheme:
        href = _panorama()["observation_href"]({"id": key, "sourceBindings": {href: binding}}, href)
    return value, href, key, binding


def citations(model):
    for task in model["tasks"]:
        key = "task-" + task["id"]
        yield citation(task, key)
        for number, result in enumerate(task["results"], 1):
            yield citation(result, f"{key}@result-{number}")
    for group, kind in (("requirements", "requirement"), ("features", "feature")):
        for item in model[group]:
            for version in item["versions"]:
                yield citation(version, f'{kind}-{item["id"]}@v{version["revision"]}')


def origin(item, key, offline_notice):
    value, href, _, binding = citation(item, key)
    link = (f'<a href="{escape(href)}" rel="noreferrer">{escape(value)}</a>' if href else escape(value))
    if binding["status"] == "bound":
        note = f'登记时 SHA-256 <code>{escape(binding["sha256"])}</code>'
        if offline_notice:
            note += '。离线链接打开当前位置的文件，请核对登记摘要；项目阅读器会自动核对原件。'
    else:
        note = escape(_panorama()["UNBOUND"][binding["status"]])
    return f'<p class="source">来源 · {link}<br>{note}</p>'


def jump(key, title):
    return f'<a href="#{escape(key)}">{escape(title)}</a>'


def related(title, links):
    return (f'<p class="related"><strong>{escape(title)}</strong> · {" · ".join(links)}</p>'
            if links else "")


def published_pages(model):
    yield render(model)
    # Early project-panorama/1 pages printed the digest without an offline instruction.
    yield render(model, offline_notice=False)


def render(model, *, offline_notice=True):
    """Call after model validation. Return deterministic HTML without third-party assets."""
    names = {kind: {item["id"]: item for item in model[group]}
             for group, kind in (("requirements", "requirement"), ("features", "feature"))}
    task_refs = defaultdict(list)
    feature_reqs = defaultdict(list)
    for req in model["requirements"]:
        for version in req["versions"]:
            for feature in version["features"]:
                feature_reqs[feature].append(jump(f'requirement-{req["id"]}@v{version["revision"]}',
                                                  f'{version["title"]} · v{version["revision"]}'))

    def version_ref(kind, ref):
        rev = ref["revision"]
        item = names[kind][ref["id"]]
        title = item["versions"][rev - 1]["title"]
        return jump(f'{kind}-{ref["id"]}@v{rev}', f'{title} · v{rev}')

    def task_card(task):
        key = "task-" + task["id"]
        parts = [f'<article id="{escape(key)}"><h3>{escape(task["title"])}</h3>',
                 f'<p>{escape(task["detail"])}</p>{origin(task, key, offline_notice)}']
        for context in task["contexts"]:
            number = context["revision"]
            anchor = f"{key}@context-{number}"
            parts.append(f'<section class="entry" id="{escape(anchor)}"><h4>工作依据 {number}</h4>')
            for field, kind, label in (("requirements", "requirement", "采用的产品需求"),
                                       ("features", "feature", "当时的产品功能")):
                refs = context[field]
                parts.append(related(label, [version_ref(kind, ref) for ref in refs]))
                for ref in refs:
                    task_refs[kind, ref["id"], ref["revision"]].append(
                        jump(anchor, f'{task["title"]} · 依据 {number}'))
            if context["baseline"]:
                parts.append('<p><strong>系统基线</strong></p><ul>' + ''.join(
                    f'<li>{escape(line)}</li>' for line in context["baseline"]) + '</ul>')
            parts.append(f'<small>{escape(context["recordedAt"])}</small></section>')
        if not task["contexts"]:
            parts.append('<p class="muted">尚未登记当时的需求、功能或系统基线。</p>')
        for number, result in enumerate(task["results"], 1):
            result_key = f"{key}@result-{number}"
            parts.append(f'<section class="entry" id="{escape(result_key)}"><h4>工作结果 {number}</h4>'
                         f'<p>{escape(result["detail"])}</p>')
            if result.get("gap"):
                parts.append(f'<p><strong>遗留问题</strong> · {escape(result["gap"])}</p>')
            if result["context"] is not None:
                parts.append(related("使用依据", [jump(f'{key}@context-{result["context"]}',
                                                   f'工作依据 {result["context"]}')]))
            else:
                parts.append('<p class="muted">此结果未关联当时的工作依据。</p>')
            parts.append(origin(result, result_key, offline_notice) + f'<small>{escape(result["recordedAt"])}</small></section>')
        parts.append(f'<footer>开卡于 {escape(task["recordedAt"])}</footer></article>')
        return ''.join(parts)

    def product_card(item, kind):
        feature = kind == "feature"
        key = f'{kind}-{item["id"]}'
        parts = [f'<article id="{escape(key)}"><h3>{escape(item["title"])}</h3>']
        versions = item["versions"]
        latest = {(v["environment"], v["role"]): v["revision"] for v in versions} if feature else {}
        for ver in reversed(versions):
            rev = ver["revision"]
            anchor = f"{key}@v{rev}"
            if feature:
                state = "该环境与角色最近观察" if latest[ver["environment"], ver["role"]] == rev else "历史观察"
            else:
                state = "最新确认版本" if rev == versions[-1]["revision"] else "历史需求"
            parts.append(f'<section class="entry" id="{escape(anchor)}"><h4>{escape(ver["title"])} · v{rev}</h4>'
                         f'<small>{state} · {escape(ver["recordedAt"])}</small>')
            if feature:
                parts.append(f'<p><strong>环境</strong> · {escape(ver["environment"])}<br>'
                             f'<strong>角色</strong> · {escape(ver["role"])}<br>'
                             f'<strong>基线</strong> · {escape(ver["baseline"])}</p>')
            parts.append(f'<p>{escape(ver["detail"])}</p>{origin(ver, anchor, offline_notice)}')
            if not feature:
                parts.append(related("涉及功能", [jump("feature-" + fid, names["feature"][fid]["title"])
                                                   for fid in ver["features"]]))
            parts.append(related("使用此版本的任务", task_refs[kind, item["id"], rev]) + '</section>')
        if feature:
            parts.append(related("涉及此功能的需求版本", feature_reqs[item["id"]]))
        parts.append('</article>')
        return ''.join(parts)

    groups = [("tasks", "任务", [task_card(task) for task in model["tasks"]]),
              ("requirements", "产品需求", [product_card(req, "requirement") for req in model["requirements"]]),
              ("features", "产品功能", [product_card(feat, "feature") for feat in model["features"]])]
    nav = ''.join(jump(group, title + f' · {len(cards)}') for group, title, cards in groups)
    body = ''.join(f'<section class="group" id="{group}"><h2>{title}</h2>'
                   + (''.join(cards) or '<p class="muted">尚无记录。</p>') + '</section>'
                   for group, title, cards in groups)
    digest = sha256(_panorama()["canonical"](model).encode()).hexdigest()
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="model-sha256" content="{digest}"><title>项目全景图</title>
<style>
:root{{color-scheme:light dark;--paper:#faf8f3;--card:#fffefa;--ink:#25312e;--muted:#52615c;--accent:#82402f;--line:#d4d4c8}}
@media(prefers-color-scheme:dark){{:root{{--paper:#19211f;--card:#202a27;--ink:#f2f0e7;--muted:#c0c8c0;--accent:#ffb49c;--line:#4d5550}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font:16px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}}
.wrap{{max-width:1100px;margin:auto;padding:26px clamp(16px,4vw,48px) 60px}}
header{{border-top:4px solid var(--accent);padding:20px 0;margin-bottom:20px}}h1,h2,h3,h4,p,ul{{margin:0}}
h1,h2{{font-family:"Songti SC",serif}}h1{{margin:5px 0;font-size:clamp(1.9rem,4vw,2.7rem)}}h2{{padding-bottom:6px;border-bottom:1px solid var(--line)}}
a{{color:var(--accent);text-underline-offset:3px}}:focus-visible,:target{{outline:2px solid var(--accent);outline-offset:3px}}
nav{{display:flex;flex-wrap:wrap;gap:8px 24px;margin:0 0 24px}}nav a{{padding:6px 0;font-weight:600}}
.group{{margin:0 0 34px}}article{{margin:16px 0;padding:16px 20px;background:var(--card);border:1px solid var(--line);border-radius:5px}}
.entry{{border-left:2px solid var(--line);margin:14px 0 0;padding:2px 0 2px 14px}}p{{white-space:pre-wrap;margin:7px 0}}small,.muted,footer,.source{{color:var(--muted)}}footer,.source{{font-size:.88rem}}footer{{margin-top:12px}}code{{word-break:break-all}}
</style></head><body><div class="wrap"><header><small>项目修订 {model["revision"]}</small><h1>项目全景图</h1>
<a href="model.json">同版 AI 记录</a></header><nav aria-label="全景维度">{nav}</nav><main>{body}</main></div></body></html>
'''
