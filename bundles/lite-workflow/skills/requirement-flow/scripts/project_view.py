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


@lru_cache(maxsize=1)
def workflow():
    return run_path(str(Path(__file__).with_name("lifecycle.py")))


STAGES = {"requirements": "独立需求审核", "archive-prd": "需求说明归档复核", "archive-ui": "原型归档复核",
          "archive-requirement": "整项需求归档复核", "plan": "方案", "design": "用例设计", "cases": "用例审核",
          "develop": "开发", "pre": "代码审核", "integration": "联调", "post": "联调后审核", "test": "测试",
          "fix": "缺陷修复", "pm": "需求整理", "ui": "设计",
          "architecture": "技术方案设计", "architecture-review": "独立技术方案评审"}
STATUS = {"pending": "待准备", "active": "进行中", "blocked": "暂停执行", "delivered": "已交付",
          "archived": "本轮已归档", "deferred": "已延期"}


def materials(item, key):
    if item.get("origin"):
        yield item["origin"], key + "@origin"
    for draft in item.get("drafts", []):
        ref = key + "@draft-" + str(draft["revision"])
        yield draft, ref
        for name in ("prd", "ui"):
            if name in draft:
                yield draft[name], ref + "-" + name
        for change in draft["changes"]:
            yield change, ref + "-" + change["id"]
    for rd in (*item.get("solutions", []), *item.get("rounds", [])):
        for review in rd["reviews"]:
            report = review["report"]
            sources = [report] if "source" in report else []
            for group in ("files", "observations", "bugs", "milestones"):
                sources += report.get(group, [])
            for i, src in enumerate(sources):
                if isinstance(src, dict) and src.get("source") and src.get("sha256"):
                    yield ({"source": src["source"], "sourceBinding": {"status": "bound", "sha256": src["sha256"]}},
                           key + "@proof-" + review["request"] + "-" + str(i))


def details(title, lines):
    return "<details><summary>" + escape(title) + "</summary>" + "".join(lines) + "</details>"


def reviews(rows, *, plan=None, blockers=(), exploration=False):
    parts = []
    mark_plans = blockers or any(r["stage"] == "plan" and r["report"].get("blockers") for r in rows)
    current = workflow()["latest"](rows, "plan") if plan and mark_plans else None
    for row in rows:
        report = row["report"]
        body = [f'<p>{escape(row["role"])} · {escape(row["receipt"]["thread"])} · {escape(row["recordedAt"])}</p>',
                f'<p>请求 {escape(row["request"])} · 版本 <code>{escape(row["version"])}</code></p>']
        if row["stage"] in workflow()["PRODUCT"]:
            if "uiDelta" in report:
                body.append("<p>原型局部复审 · 业务依据沿用上一版独审</p>")
            if "goal" in report:
                goal = report["goal"]
                if goal.get("expectations"):
                    body.append(details("独审业务预期", ["<p>" + escape(k + " · " + v) + "</p>"
                                                        for k, v in goal["expectations"].items()]))
                label = "通过" if workflow()["assessment"](goal) else "未通过"
                body.append(f'<p><strong>目标达成 · {label}</strong> {escape(goal["basis"])}</p>')
                body.extend('<p>待解决 · ' + escape(issue) + '</p>' for issue in goal["issues"])
                body.append(details("正反例依据", ["<p>" + escape(k + " · " + v) + "</p>"
                                                   for k, v in goal["coverage"].items()]))
            for key, name in (("state", "状态机"), ("logic", "前后端逻辑闭环")):
                verdict = report[key]
                label = "通过" if workflow()["assessment"](verdict, key) else "未通过"
                body.append(f'<p><strong>{name} · {label}</strong> {escape(verdict["basis"])}</p>')
                body.extend('<p>待解决 · ' + escape(issue) + '</p>' for issue in verdict["issues"])
                body.append(details("逐项依据", ["<p>" + escape(k + " · " + v) + "</p>"
                                                 for k, v in verdict["coverage"].items()]))
        if "verdict" in report:
            body.append("<p>" + ("通过" if workflow()["assessment"](report) else "未通过") + " · "
                        + escape(report["basis"]) + "</p>")
            body.extend("<p>待解决 · " + escape(issue) + "</p>" for issue in report["issues"])
            if row["stage"] in ("pre", "post"):
                for risk in report.get("risks", []):
                    body.append("<p>交独验核实 · " + escape(risk["id"] + " · " + risk["reason"]) + "</p>")
            if row["stage"] == "test":
                for obs in report.get("observations", []):
                    if obs.get("riskId"):
                        body.append("<p>风险实测 · " + escape(obs["riskId"] + " · " + obs["verdict"] +
                                                            " · " + obs["source"]) + "</p>")
        for key, label in (("detail", "内容"), ("before", "改动前"), ("after", "改动后"), ("choices", "取舍"),
                           ("methods", "关键方法"), ("interface", "接口"), ("data", "数据"), ("rootCause", "根因")):
            if isinstance(report.get(key), str):
                body.append("<p>" + label + " · " + escape(report[key]) + "</p>")
        if row["stage"] == "plan" and mark_plans:
            selected = row is current and plan == report
            body.append("<p>" + ("当前稿" if selected else "历史稿") + " · " + escape(report["version"]) + "</p>")
            issues = blockers if selected else report.get("blockers", [])
            label = "本稿开工前须解决" if selected else "历史阻塞"
            body.extend("<p>" + label + " · " + escape(issue) + "</p>" for issue in issues)
        if row["stage"] == "architecture-review":
            body.append("<p>反例 · " + escape(report["counterexample"]) + "</p><p>验证与复审 · "
                        + escape(report["verification"]) + "</p>")
        for milestone in report.get("milestones", []):
            label = "部署" if milestone["kind"] == "deployment" else "业务验收"
            body.append("<p>" + label + " · " + escape(milestone["environment"]) + " · "
                        + escape(milestone["actual"]) + " · " + escape(milestone["at"]) + "</p>")
        if exploration and row["stage"] == "test" and isinstance(report.get("untested"), list):
            if isinstance(report.get("regression"), str):
                body.append("<p>回归 · " + escape(report["regression"]) + "</p>")
            body.append("<p>未测 · " + escape("、".join(map(str, report["untested"])) or "无") + "</p>")
        for o in report.get("observations", []):
            if exploration and o.get("exploration"):
                label = "表外探索" if o.get("exploratory") else "自主探索与规定用例"
                body.append("<p>" + label + " · " + escape(str(o["exploration"])) + "</p>")
            body.append("<p>" + " · ".join(escape(str(o.get(k, ""))) for k in
                        ("case", "scope", "environment", "input", "expected", "actual", "verdict", "mode")) + "</p>")
        parts.append(details(STAGES[row["stage"]] + " · " + row["request"], body))
    return "".join(parts)


def solution_card(model, item, key, sol):
    value = workflow()["solutions"]()["describe"](item, sol, model=model)
    n = sol["revision"]
    label = value["status"] + ("" if value["current"] else " · 历史版本")
    parts = [f'<section class="entry" id="{escape(key)}@solution-{n}"><h4>技术方案 {n} · {label}</h4>',
             '<p>' + escape(value["version"] + " · " + value["detail"]) + '</p>',
             '<p>适用基线 · ' + escape("、".join(value["baseline"])) + '</p>']
    if value.get("blockers"):
        title = "本版采用前须解决" if value["current"] else "历史阻塞"
        parts.extend("<p>" + title + " · " + escape(issue) + "</p>" for issue in value["blockers"])
        if value["current"]:
            parts.append("<p>独立评审通过也不能解除原稿的阻塞，请提交新版并重新独立评审。</p>")
    for option in value["options"]:
        chosen = option["id"] == value["choice"]
        note = ("已选" if sol.get("approval") else "推荐") if chosen else "备选"
        lines = ["<p>" + title + " · " + escape(option[field]) + "</p>" for title, field in
                 (("收益", "benefit"), ("代价", "cost"), ("风险", "risk"), ("取舍", "reason"))]
        parts.append(details(note + " " + option["id"] + " · " + option["title"], lines))
    for assumption in value["assumptions"]:
        parts.append("<p>前提 · " + escape(assumption) + "</p>")
    parts.append("<p>重评条件 · " + escape(value["reconsider"]) + "</p><p>验证办法 · "
                 + escape(value["verification"]) + "</p>")
    parts.append("<p>技术方案的采用或归档不授权开发。</p>" + reviews(sol["reviews"]) + "</section>")
    return "".join(parts)


def lifecycle(item, key, model, offline_notice, legacy, task_summary, *, progress=False):
    parts = []
    if "contexts" in item:
        status = task_summary(item)
        parts.append(f'<p><strong>{STATUS[status["status"]]}</strong> · {escape(status["next"])}</p>')
        parts.append('<p>' + " · ".join(label + " " + escape(status[k]) for k, label in
                     (("development", "开发"), ("testing", "测试"), ("deployment", "部署"),
                      ("acceptance", "业务验收"))) + '</p>')
        if "remaining" in status:
            parts.append(f'<p>任务修复已用 {status["used"]} 轮，剩余 {status["remaining"]} 轮</p>')
        else:
            parts.append(f'<p>累计修复 {status["used"]} 批</p>')
        if status["requirement"]:
            parts.append(related("当前归属", [jump("requirement-" + status["requirement"], status["requirement"])]))
        if item.get("deferred"):
            value = item["deferred"]
            parts.append('<p>延期依据 · ' + escape(value["reason"]) + '。接续 · ' + escape(value["next"]) + '</p>')
    else:
        linked = workflow()["requirements"](model, item)
        if (not legacy or legacy == "lw05") and workflow()["rule_conflict"](model, item, legacy=legacy):
            parts.append("<p>暂停执行 · 请核收原件，补正业务规则并独立复审状态机和前后端逻辑闭环。</p>")
        parts.append(related("关联任务", [jump("task-" + t["id"], t["title"] + " · "
                             + STATUS[task_summary(t)["status"]]) for t in linked]))
        if not linked:
            parts.append('<p class="muted">尚未拆分任务。</p>')
        for ref in item.get("references", []):
            parts.append(related("沿用原任务", [jump("task-" + ref["task"], ref["task"])]))
        if not item["versions"]:
            parts.append('<p class="muted">尚无正式版本。</p>')
    if "intent" in item:
        decision = workflow()["get"](model["receipts"], item["intent"])["result"]
        terms = decision["terms"]
        parts.append('<p>本人授权 · ' + escape(workflow()["intents"]()["STOPS"][terms["stop"]] +
                     " · " + terms["environment"] + " · " + "、".join(terms["scope"])) + '</p>')
        parts.append('<p>目标 · ' + escape(terms["goal"]) + '</p>')
        for k, label in (("constraints", "限制"), ("acceptance", "验收"), ("counterexamples", "反例")):
            parts.extend('<p>' + label + ' · ' + escape(value) + '</p>' for value in terms[k])
    for solution in reversed(item.get("solutions", [])):
        parts.append(solution_card(model, item, key, solution))
    for draft in reversed(item.get("drafts", [])):
        number = draft["revision"]
        entry = key + "@draft-" + str(number)
        parts.append(f'<section class="entry" id="{escape(entry)}"><h4>目标草案 {number} · {escape(draft["title"])}</h4>')
        parts.append('<p>' + escape(draft["detail"]) + '</p><p>范围 · ' + escape("、".join(draft["scope"])) +
                     '</p><p>验收条件 · ' + escape("、".join(draft["acceptance"])) + '</p>')
        for criterion, scopes in draft.get("acceptanceScope", {}).items():
            parts.append("<p>适用端 · " + escape(criterion + " · " + "、".join(scopes)) + "</p>")
        for rule, keys in draft.get("acceptanceTasks", {}).items():
            parts.append("<p>验收任务 · " + escape(rule + " · " + "、".join(keys)) + "</p>")
        for k, label in (("prd", "需求说明"), ("ui", "原型")):
            if k in draft:
                parts.append("<p>" + label + " · " + escape(draft[k]["version"]) + "</p>")
        if "confirmed" in draft:
            parts.append('<p>直接引用本人决定 · 未另派产品审核</p>')
            original = workflow()["get"](model["receipts"], draft["confirmed"])["result"]["terms"]
            for rule in draft["acceptance"]:
                parts.append("<p>" + escape(rule + " → " + original["expectations"][rule] if "expectations" in original else rule) + "</p>")
        elif not draft["reviews"]:
            parts.append('<p>暂停执行 · 需分别核对状态机和前后端逻辑闭环。</p>')
        parts.append(reviews(draft["reviews"]) + '</section>')
    for rd in reversed(item.get("rounds", [])):
        plan = rd.get("plan") if rd is item["rounds"][-1] else None
        if plan:
            # A delivered standalone task can later be linked to a requirement without a draft.
            goal = workflow()["owner"](model, item)
            if not goal.get("drafts") or rd["target"] != workflow()["target_version"](goal):
                plan = None
        title = f'第 {rd["round"]} 轮 · 目标修订 {rd["revision"]} · ' + "、".join(rd["scope"])
        lines = ['<p>' + escape(rd["reason"]) + " · " + escape(rd["environment"]) + '</p>',
                 '<p>基线 · ' + escape("、".join(rd["baseline"])) + '</p>',
                 related("依赖", [jump("task-" + dep, dep) for dep in rd["dependencies"]]),
                 reviews(rd["reviews"], plan=plan, blockers=workflow()["plan_blockers"](item, rd),
                         exploration=rd.get("exploration"))]
        if "steps" in rd:
            lines.append("<p>合并实施步骤 · " + escape(rd["steps"]) + "</p>")
        if "rollback" in rd:
            lines.append("<p>回退方式 · " + escape(rd["rollback"]) + "</p>")
        if rd.get("impact") in ("query", "local"):
            original = workflow()["get"](model["receipts"], rd["intent"])["result"]["terms"]
            choices = "DIRECT" if "expectations" in original and "confirmed" in item["drafts"][rd["revision"] - 1] else "IMPACTS"
            if "proofVersion" not in rd:
                choices = "LEGACY_" + choices
            lines.append("<p>工程范围 · " + escape(workflow()["intents"]()[choices][rd["impact"]]) + "</p>")
        if "implementation" in rd:
            lines.append("<p>负责人交稿与自测 · " + escape(rd["implementation"]["report"]["candidate"]) + "</p>")
        if rd.get("inputs"):
            lines.append("<p>随版本核验 · " + escape("、".join(f["source"] for f in rd["inputs"])) + "</p>")
        if rd.get("checks"):
            passed = [name for k, name in (("cases", "用例"), ("start", "开工依据")) if k in rd["checks"]]
            lines.append('<p>工程核验 · ' + "、".join(passed) + '</p>')
        if "solution" in rd:
            scope = "task-" if rd["object"] == item["id"] else "requirement-"
            lines.append(jump(scope + rd["object"] + "@solution-" + str(rd["solution"]),
                              "依据技术方案 " + str(rd["solution"])))
        if rd.get("delivery"):
            lines.append('<p>交付版本 · ' + escape(rd["delivery"]["candidate"]) + '</p>')
        parts.append(details(title, lines))
    if progress:
        for request, label, material in workflow()["repair_handoffs"](item):
            parts.append('<p>' + escape(label) + '</p>')
            if material:
                parts.append(origin(material, key + "@progress-" + request, offline_notice))
    if item.get("dispatches"):
        parts.append(details("委派和收讫", ["<p>" + escape(req["id"] + " · " + STAGES[req["stage"]]
                     + " · 发起 " + req["owner"] + " · 派发 " + req["dispatcher"] + " · 执行 "
                     + req.get("executor", "待核实") + " · " + req["state"]
                     + (" · 原件已收，规则冲突期间不放行" if req.get("held") else "")
                     + (" · 已核对中断时的写入范围" if req.get("written") else "")
                     + (" · 接手收讫 " + req["receivedBy"] if "receivedBy" in req else "")) + "</p>"
                     for req in item["dispatches"].values()]))
    for bug in item.get("bugs", []):
        parts.append('<p>缺陷 · ' + escape(bug["title"] + " · " + bug["status"] + " · 负责人 " + bug["owner"]) + '</p>')
    links = [origin(m, ref, offline_notice) for m, ref in materials(item, key)]
    if links:
        parts.append(details("采用原件和逐次核验材料", links))
    receipts = [r for r in model["receipts"] if r["object"] == item["id"]]
    if receipts:
        labels = {**workflow()["LABELS"], "budget": "调整修复上限"}
        parts.append(details("本人决定与归档回执", ["<p>" + escape(labels[r["action"]] +
                     " · " + r["id"] + " · " + r["recordedAt"]) + "</p>" for r in receipts]))
    return "".join(parts)


def citations(model, *, progress=True):
    for task in model["tasks"]:
        key = "task-" + task["id"]
        yield citation(task, key)
        if progress:
            for request, _, material in workflow()["repair_handoffs"](task):
                if material:
                    yield citation(material, key + "@progress-" + request)
        for record, anchor in materials(task, key):
            yield citation(record, anchor)
        for number, result in enumerate(task["results"], 1):
            yield citation(result, f"{key}@result-{number}")
    for group, kind in (("requirements", "requirement"), ("features", "feature")):
        for item in model[group]:
            for record, anchor in materials(item, kind + "-" + item["id"]):
                yield citation(record, anchor)
            for version in item["versions"]:
                key = f'{kind}-{item["id"]}@v{version["revision"]}'
                yield citation(version, key)
                if version.get("proof"):
                    yield citation(version["proof"], key + "-proof")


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
    if model["schema"] == "project-panorama/2":
        if any(rd.get("impact") == "query" and "proofVersion" not in rd
               for task in model["tasks"] for rd in task.get("rounds", [])):
            yield render(model, old_query=True)
        yield render(model, old_repairs=True)
        yield render(model, previous_release=True)
    # Existing handbooks used the same stable link with a different label.
    if any(v["features"] for req in model["requirements"] for v in req["versions"]):
        yield render(model, old_feature_label=True)
    # Early project-panorama/1 pages printed the digest without an offline instruction.
    if model["schema"] == "project-panorama/1":
        yield render(model, offline_notice=False)
    else:
        # Accept the prior projection without treating its historical hints as current.
        yield render(model, legacy="lw05")
        yield render(model, legacy="lw03")
        yield render(model, legacy="lw02")
        yield render(model, legacy="lw01")
        # Older handbooks projected the next stage even after a failed check.
        yield render(model, legacy=True)


def render(model, *, offline_notice=True, legacy=False, old_feature_label=False, old_repairs=False,
           previous_release=False, old_query=False):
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

    # A linked requirement repeats the task card's status for this projection only.
    summaries = {}

    def task_summary(task):
        if task["id"] not in summaries:
            status = workflow()["summary"](model, task, legacy=legacy,
                                           previous_release=previous_release or bool(legacy) or old_feature_label or old_repairs)
            if old_query and task.get("rounds"):
                rd = task["rounds"][-1]
                if ("proofVersion" not in rd and rd.get("impact") == "query"
                        and status["next"] == "请独立代码审核"):
                    status["next"] = "请独立测试"
            if old_repairs or legacy or old_feature_label:
                status = workflow()["historical_repair_summary"](task, status)
            summaries[task["id"]] = status
        return summaries[task["id"]]

    def version_ref(kind, ref):
        rev = ref["revision"]
        item = names[kind][ref["id"]]
        title = item["versions"][rev - 1]["title"]
        return jump(f'{kind}-{ref["id"]}@v{rev}', f'{title} · v{rev}')

    def task_card(task):
        key = "task-" + task["id"]
        parts = [f'<article id="{escape(key)}"><h3>{escape(task["title"])}</h3>',
                 f'<p>{escape(task["detail"])}</p>{origin(task, key, offline_notice)}']
        if model["schema"] == "project-panorama/2":
            parts.append(lifecycle(task, key, model, offline_notice, legacy, task_summary,
                                   progress=not (legacy or old_feature_label or old_repairs or previous_release)))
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
        if not feature and model["schema"] == "project-panorama/2":
            parts.append(lifecycle(item, key, model, offline_notice, legacy, task_summary))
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
            if ver.get("proof"):
                proof = ver["proof"]
                parts.append(f'<p>补录依据 · 第 {proof["line"]} 行 <code>{escape(proof["quote"])}</code></p>')
                parts.append(origin(proof, anchor + "-proof", offline_notice))
            if not feature:
                label = "涉及功能" if legacy or not offline_notice or old_feature_label else "功能目录（当前名称）"
                parts.append(related(label, [jump("feature-" + fid, names["feature"][fid]["title"])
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
