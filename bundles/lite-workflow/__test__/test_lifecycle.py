"""Project write boundary. Only this test module substitutes the native Codex host."""
import concurrent.futures
import io
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
from runpy import run_path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/requirement-flow/scripts/project.py"
PASS = {"verdict": "pass", "basis": "逐项核对各端与失败路径", "issues": []}
DUAL = {k: {**PASS, "coverage": {c: "已逐项核对原文" for c in checks}}
        for k, checks in (("state", ("success", "refusal", "failure", "cancel", "duplicate", "concurrency")),
                          ("logic", ("trigger", "authority", "write", "readback", "feedback", "recovery")))}
WITHDRAWN = {"申请状态": "已撤回", "写入": "待审改撤回", "界面提示": "列表显示撤回", "通知次数": 1}
DENIED = {"申请状态": "待审", "写入": "无变更", "界面提示": "拒绝跨店", "通知次数": 0}
CLOSED = {"界面提示": "已关闭", "写入": "无变更"}


def brief(values):
    return "；".join(k + "：" + (v if isinstance(v, str) and not v.isdecimal()
                              else json.dumps(v, ensure_ascii=False)) for k, v in values.items())


def outcome(expected, actual=None, readback=None):
    actual = expected if actual is None else actual
    readback = actual if readback is None else readback
    return dict(expected=brief(expected), actual=brief(actual), readback=brief(readback),
                write=brief({"写入": actual["写入"]}) if "写入" in actual else brief(actual),
                feedback=brief({"界面提示": actual["界面提示"]}) if "界面提示" in actual else brief(actual),
                assertion=deepcopy(dict(expected=expected, actual=actual, readback=readback)))


CASE = {"id": "C1", "rule": "审核前撤回", "precondition": "本人待审", "steps": "确认撤回",
        "expected": brief(WITHDRAWN), "risk": "重复发送"}
AT = "2026-12-12T03:04:05+00:00"
SPLIT = {"lead": "front", "parts": [{"id": "front", "scope": ["PC"], "files": ["front.py"]},
                                   {"id": "back", "scope": ["服务端"], "files": ["back.py"]}]}


def sha(text):
    return sha256(text.encode()).hexdigest()


class LifecycleFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepare_fixtures(cls)

    @classmethod
    def prepare_fixtures(cls, owner):
        # Atlas and recovery also build real projects using these commands.
        # Scope the caches to the consuming test class and restore on cleanup.
        # run_path still reads every file and executes it in fresh globals.
        # Share only immutable code objects keyed by source bytes, path and mode.
        compiler = patch("runpy.compile", lru_cache(maxsize=32)(compile), create=True)
        compiler.start()
        owner.addClassCleanup(compiler.stop)
        prefixes = patch.object(cls, "prefixes", {}, create=True)
        prefixes.start()
        owner.addClassCleanup(prefixes.stop)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Match the canonical root used by the desktop host, including /var
        # aliases on macOS and short temporary directory names on Windows.
        self.root = Path(tmp.name).resolve()
        self.card = self.root / ".requirements/panorama"
        self.tools = run_path(str(SCRIPT))
        self.parser = self.tools["cli"]()
        self.auth = {}
        self.threads = {}
        self.host = self.tools["host"]()
        self.host.update(main_thread=lambda p: "main", require_decision=self.decision, require_child=self.child,
                         require_terminal=self.terminal, require_unloaded=self.terminal,
                         require_receipt=self.receipt, require_main=self.prior, session=self.session, _items=self.items)
        self.events = {}
        self.summaries = {}
        self.turn_status = {}
        self.deliveries = 0
        self.n = 0
        self.doc = self.file("spec.md", "申请人，审核前撤回")
        self.ui = self.file("page.html", "<button>撤回</button>")
        self.proof = self.file("evidence.log", "已回读，列表已刷新")
        self.plan = {"version": "p1", "detail": "按店校验状态并读回", **self.file("plan.md", "p1")}
        self.design = {"version": "c1", "detail": "覆盖本店待审核", "cases": [CASE], "gaps": [],
                       **self.file("cases.md", "测试申请人撤回")}
        self.target = {"title": "撤回", "detail": "仅审核前", "source": "spec.md", "scope": ["PC"],
                       "acceptance": [CASE["rule"]], "prd": {"version": "p1", "source": "spec.md"},
                       "ui": {"version": "u1", "source": "page.html"}}
        self.params = {"scope": ["PC"], "baseline": ["pc@123"], "environment": "本地隔离",
                       "reason": "补齐撤回", "integration": "single"}
        self.round = 1
        self.threads["pm"] = {"parent": "main", "role": "lw-pm", "thread": "pm", "status": "active",
                              "isolation": "fork_turns=none"}

    def use_prefix(self, build, *args):
        # Run identical setup commands once in a separate project. Only relative files
        # and synthetic records cross this boundary, never a live host or a project path.
        self.assertFalse(self.card.exists())
        # Browser scenarios also use this fixture directly, without a suite
        # lifetime. Build in their own project in that case.
        if not hasattr(self, "prefixes"):
            return build(self, *args)
        key = (build, args)
        if key not in self.prefixes:
            from suite_workers import seeds
            if seeds is None:
                self.prefixes[key] = self.build_prefix(build, args)
            else:
                # Concurrent builders may finish in either order. Only a
                # complete snapshot can win, never a partially written file.
                identity = (build.__qualname__, args)
                snapshot = seeds.get(identity)
                if snapshot is None:
                    snapshot = seeds.setdefault(identity, self.build_prefix(build, args))
                self.prefixes[key] = snapshot
        files, state = self.prefixes[key]
        for name, data in files:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (self.target, self.params, self.auth, self.threads, self.events,
         self.deliveries, self.n, self.round, result) = deepcopy(state)
        return result

    def build_prefix(self, build, args):
        case = type(self)()
        try:
            case.setUp()
            result = build(case, *args)
            files = tuple((p.relative_to(case.root), p.read_bytes()) for p in case.root.rglob("*") if p.is_file())
            state = (case.target, case.params, case.auth, case.threads, case.events,
                     case.deliveries, case.n, case.round, result)
            return files, state
        finally:
            case.doCleanups()

    def file(self, name, text):
        data = text.encode("utf8")
        (self.root / name).write_bytes(data)
        return {"source": name, "sha256": sha256(data).hexdigest()}

    @contextmanager
    def session(self, project):
        def read(method, params):
            thread = params["threadId"]
            events = self.events.get(thread, [])
            if method == "thread/turns/list":
                turns = {key: [] for key, _ in events}
                summaries = self.summaries.get(thread, [])
                actor = self.threads.get(thread, {})
                # The original visible to terminal() also belongs to the paginated
                # history, including when a later question is still in progress.
                if "answer" in actor and not any(key == "out" for key, _ in summaries):
                    if actor.get("status") == "active" and not events and not summaries:
                        turns["current"] = []
                    original = dict(type="agentMessage", phase="final_answer", id="final",
                                    text=self.tools["life"]["canonical"](actor["answer"]))
                    summaries = [*summaries, ("out", original)]
                for key, item in summaries:
                    turns.setdefault(key, []).append(item)
                finished = {key for key, item in [*events, *summaries]
                            if item.get("phase") == "final_answer"}
                rows = [dict(id=key, items=items, status=self.turn_status.get(
                    (thread, key), "completed" if key in finished else "inProgress"))
                        for key, items in (turns or {"current": []}).items()]
            else:
                self.assertEqual(method, "thread/items/list")
                rows = [dict(turnId=key, item=item) for key, item in events]
            offset = int(params.get("cursor") or 0)
            return dict(data=rows[offset:offset + 1], nextCursor=str(offset + 1) if offset + 1 < len(rows) else None)

        yield read

    def items(self, call, thread):
        yield from self.events.get(thread, [])

    def decision(self, project, sentence, *, previous=None, archived=False, retired=(), question=None):
        if sentence.startswith("确认需求并授权 "):
            self.assertTrue(question.endswith("？"))
        if retired:
            self.assertTrue(previous and not archived)
        ref = self.auth.get(sentence)
        if project != self.root or not ref or (previous and previous != ref):
            raise ValueError("缺本人决定")
        if archived:
            self.assertTrue(previous and sentence.startswith(("确认采用用例 ", "确认按方案开工 ", "确认归档整项需求 ",
                                                              "确认采用技术方案 ", "确认需求并授权 ", "确认继续原授权 ",
                                                              "确认延期任务 ")))
            self.prior(project, ref["thread"])
        if ref["thread"] != self.host["main_thread"](project) and not archived:
            raise ValueError("须核实当前主会话决定")
        return ref

    def prior(self, project, thread):
        if project != self.root or thread not in ("main", "next-main"):
            raise ValueError("旧主会话不属本项目")
        return thread

    def child(self, project, thread, *, parent, role, request=None, version=None, since=None, history=False,
              settling=False):
        record = self.threads.get(thread, {})
        if (project, parent, role) != (self.root, record.get("parent"), record.get("role")):
            raise ValueError("未知独立会话")
        if request:
            if (request, version, since) != record["created"]:
                raise ValueError("非本次创建")
        if parent == "main" and self.host["main_thread"](project) != parent and not history:
            raise ValueError("需要核实历史派单")
        child = {k: record[k] for k in ("parent", "role", "status", "thread", "isolation")}
        if request:
            child["answers"] = [item["text"] for _, item in self.events.get(thread, [])
                                if item["type"] == "agentMessage" and item.get("phase") == "final_answer"]
        return child

    def answers(self, thread):
        record = self.threads[thread]
        # The synthetic executor original is out/final. Later replies have
        # separate turns, even when the same author receives a review.
        originals = {}
        if "answer" in record:
            originals["out"] = ("final", self.tools["life"]["canonical"](record["answer"]))
        for turn, item in [*self.summaries.get(thread, []), *self.events.get(thread, [])]:
            if item["type"] == "agentMessage" and item.get("phase") == "final_answer":
                answer = (item.get("id"), item["text"])
                if not item.get("id") or originals.setdefault(turn, answer) != answer:
                    raise ValueError("两处原件冲突")
        return originals

    def terminal(self, project, thread, **opts):
        child = self.child(project, thread, **opts)
        child["answers"] = [text for _, text in self.answers(thread).values()]
        return child

    def receipt(self, project, thread, text, *, parent, previous=None, role, history=False, issued_at=None):
        child = self.child(project, thread, parent=parent, role=role, history=history)
        found = None
        expected = json.loads(text)
        key = self.host["_receipt_key"](expected)
        for turn, (item, original) in self.answers(thread).items():
            value = json.loads(original, object_pairs_hook=self.host["_unique"])
            if value == expected:
                ref = dict(self.host["_ref"](thread, turn, {"id": item}, original), parent=parent)
                if previous == ref or (previous is None and not found):
                    found = ref
            elif key and self.host["_receipt_key"](value) == key:
                raise ValueError("回执失效：同一请求原件冲突")
        if child["status"] not in ("completed", "cancelled", "failed") or not found:
            raise ValueError("回执失效")
        return found

    def cmd(self, *args, data=None):
        argv = ["--project", str(self.root), *map(str, args)]
        if data is not None:
            argv += ["--data", json.dumps(data)]
        return self.tools["execute"](self.parser.parse_args(argv))

    def reject(self, *args, data=None, message=""):
        snapshot = self.snapshot()
        with self.assertRaisesRegex(ValueError, message):
            self.cmd(*args, data=data)
        self.assertEqual(self.snapshot(), snapshot, args)

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.card.glob("*")}

    def model(self):
        return json.loads((self.card / "model.json").read_text(encoding="utf8"))

    def permit(self, *args, data=None):
        preview = self.cmd(*args, "--preview", data=data)
        for line in preview["decisions"]:
            self.auth.setdefault(line, {"thread": self.host["main_thread"](self.root), "turn": "t", "item": "u",
                                        "sha256": sha(line)})
        return preview

    def approved(self, *args, data=None):
        self.permit(*args, data=data)
        return self.cmd(*args, data=data)

    def register(self, key="R17"):
        return self.approved("register", "--key", key, "--title", "撤回", "--source", "spec.md")

    def add(self, key="T1", req="R17"):
        flags = ["--requirement", req + "@0"] if req else []
        return self.approved("open", "--key", key, "--title", "撤回接口", "--source", "spec.md", *flags)

    def dispatch(self, key, stage, *, request=None, action="open", data=None, more=()):
        if action == "open" and "--owner" not in more:
            if stage == "requirements" and self.target.get("author") != "main":
                more = (*more, "--owner", "pm", "--owner-role", "lw-pm")
            if stage in ("cases", "pre", "post"):
                author = {"cases": "design", "pre": "develop", "post": "integration"}[stage]
                task = self.tools["by_id"](self.model()["tasks"], key)
                report = self.tools["life"]["latest"](task["rounds"][-1]["reviews"], author)
                if stage == "pre" and task["rounds"][-1].get("summary"):
                    lead = task["rounds"][-1]["summary"]["request"]
                    report = next(r for r in task["rounds"][-1]["reviews"] if r["request"] == lead)
                if report:
                    more = (*more, "--owner", report["receipt"]["thread"], "--owner-role", report["role"])
        return self.cmd("dispatch", key, stage, "--round", self.round, "--request", request or "q" + str(self.n),
                        "--action", action, *more, data=data)

    def create(self, key, stage, report, more=(), *, pending=False):
        self.n += 1
        row = self.dispatch(key, stage, more=more)
        self.assertEqual(row["effect"], "create")
        thread = "t" + str(self.n)
        if callable(report):
            report = report()
        if stage in ("pre", "post") and report.get("verdict") == "pass" and "risks" not in report:
            report = dict(report, risks=[])
        # AT is the shared fixture placeholder, never an actual event time.
        for bug in report.get("bugs", []):
            if bug.get("foundAt") == AT:
                bug["foundAt"] = datetime.now(timezone.utc).isoformat()
        if report.get("fixedAt") == AT:
            report["fixedAt"] = datetime.now(timezone.utc).isoformat()
        if stage in ("test", "integration"):
            task = self.tools["by_id"](self.model()["tasks"], key)
            document = self.tools["life"]["dispatcher"]()["observation_document"]
            execution_at = row["request"]["history"][-1]["at"]
            for i, obs in enumerate(report["observations"]):
                # Anchor synthetic evidence to the opening record so parallel tests cannot cross a wall-clock boundary.
                obs["at"] = execution_at
                if task["rounds"][-1].get("linkedOperations"):
                    obs.setdefault("operation", f"{stage}-{self.n}-{obs['case']}")
                proof = document(task, task["rounds"][-1], row["template"], obs)
                folder = ".requirements/" if task["rounds"][-1].get("queryExemption") else ""
                obs.update(self.file(f"{folder}evidence-{key}-{self.n}-{i}.json", json.dumps(proof)))
            for i, milestone in enumerate(report.get("milestones", [])):
                milestone.update(at=execution_at, candidateKey=row["candidateKey"])
                document = self.tools["life"]["dispatcher"]()["milestone_document"]
                proof = document(task, task["rounds"][-1], row["template"], milestone)
                milestone.update(self.file(f"milestone-{key}-{self.n}-{i}.json", json.dumps(proof)))
        self.threads[thread] = {"thread": thread, "parent": row["request"]["dispatcher"], "status": "completed",
                                "isolation": "fork_turns=none", "role": row["template"]["role"],
                                "created": self.creation(row),
                                "answer": {**row["template"], "report": deepcopy(report)}}
        if not pending:
            self.dispatch(key, stage, action="created", more=("--thread", thread))
        return row

    def creation(self, opened):
        row = opened["request"]
        return row["id"], row["version"], row["history"][-1]["at"]

    def stage(self, stage, report, key="T1", more=()):
        opened = self.create(key, stage, report, more=more)
        report = self.threads["t" + str(self.n)]["answer"]["report"]
        pending = self.dispatch(key, stage, action="receipt", data=report)
        self.assertEqual(pending["effect"], "relay")
        self.receive(pending)
        if pending["request"]["owner"] != pending["request"]["main"]:
            self.dispatch(key, stage, action="ack", more=("--by", "owner"))
        self.assertEqual(self.dispatch(key, stage, action="ack")["effect"], "advance")
        return opened

    def receive(self, pending):
        row = pending["request"]
        if row["owner"] != row["main"]:
            self.deliveries += 1
            delivery = row["id"] + "-" + str(self.deliveries)
            event = {"type": "agentMessage", "phase": "final_answer", "id": "received-" + delivery,
                     "text": pending["ack"]}
            self.events.setdefault(row["owner"], []).insert(0, ("owner-" + delivery, event))

    def start(self, req="R17"):
        if req:
            self.register(req)
        self.add(req=req)
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.stage("requirements", DUAL)

    def terms(self, **changes):
        return {**dict(goal="允许本人撤回待审申请", scope=self.params["scope"], stop="delivery",
                       environment=self.params["environment"], acceptance=[CASE["rule"]], counterexamples=[],
                       constraints=["仅限本店"], proposals=["按现有权限校验"]), **changes}

    def start_intent(self, *links, **changes):
        self.approved("open", "--key", "T1", "--title", "撤回接口", "--source", "spec.md",
                      *links, data=self.terms(**changes))
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.stage("requirements", self.goal_review())

    def goal_review(self):
        return {**DUAL, "goal": {**PASS, "intents": [self.model()["tasks"][0]["intent"]],
                                 "expectations": {rule: brief(DENIED if "跨店" in rule else
                                                              CLOSED if "关闭" in rule else WITHDRAWN)
                                                  for rule in self.target["acceptance"]},
                                 "coverage": {rule: "对照本人决定核对写入及回读" for rule in self.target["acceptance"]}}}

    def read_only_goal(self, impact="query", reviewed="query", *links):
        self.target.pop("ui")
        self.target.update(title="按天查询", detail="保留当日有交集的班次", acceptance=["跨夜可见", "零点结束不显示"])
        self.file("spec.md", self.target["detail"])
        args = ("open", "--key", "T1", "--title", "查班", "--source", "spec.md", *links)
        terms = self.terms(impact=impact, goal="按日查班", acceptance=["跨夜可见"], counterexamples=["零点结束不显示"])
        self.reject(*args, data=dict(terms, impact="skip"), message="任务影响")
        if impact != "full":
            self.reject(*args, data=dict(terms, review=["cases"]), message="指定审核")
            self.reject(*args, data=dict(terms, counterexamples=[]), message="反例")
        preview = self.permit(*args, data=terms)
        self.assertEqual(len(preview["decisions"]), 1)
        self.cmd(*args, data=terms)
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        report = self.goal_review()
        report["goal"].update(impact=reviewed, expectations={"跨夜可见": "数量：1", "零点结束不显示": "数量：0"})
        self.stage("requirements", report)
        self.params.update(reason="按天查班")
        self.design["cases"] = [dict(CASE, id="R" + str(i), rule=rule, expected=value)
                                for i, (rule, value) in enumerate(report["goal"]["expectations"].items(), 1)]

    def query_report(self):
        return {**PASS, "untested": [], "observations": [
            {**self.observations()["observations"][0], "case": "R" + str(i), "input": text,
             "exploration": "测试自然日交界的分钟边界", **outcome({"数量": count})}
            for i, (text, count) in enumerate((("00:01", 1), ("00:00", 0)), 1)]}

    def confirmed_query(self, impact="query"):
        self.file("spec.md", "查指定日期的班次，日初结束的不显示")
        terms = self.terms(goal="按日查班", impact=impact, acceptance=["查跨夜至 00:01"],
                           counterexamples=["查恰好结束于 00:00"], proposals=[],
                           expectations={"查跨夜至 00:01": "数量：1", "查恰好结束于 00:00": "数量：0"})
        self.params.update(reason="按日查班", steps="取已有班次交集，检查零点后可回退", files=["T1.py"])
        self.approved("open", "--key", "T1", "--title", "按日查班", "--source", "spec.md", data=terms)
        return terms

    def owner_query(self, impact="query"):
        self.confirmed_query(impact)
        prepared = self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.assertEqual(prepared["planning"], [])
        self.assertEqual(list(prepared["verification"]), ["pre", "test"])
        self.cmd("approve", "T1", "both", "--round", 1)
        self.cmd("submit", "T1", "--round", 1, data=dict(self.code(), selfTest=self.proof))

    def plan_round(self, key="T1", authorize=True):
        self.cmd("prepare", key, "--round", self.round, data=self.params)
        self.stage("plan", self.plan, key)
        self.stage("design", self.design, key)
        self.stage("cases", PASS, key)
        if authorize:
            self.approved("approve", key, "both", "--round", self.round)

    def approved_prefix(self):
        self.use_prefix(LifecycleTest.start)
        self.plan_round()

    def review_prefix(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        self.stage("develop", self.code())

    def delivered_prefix(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        self.deliver()

    def code(self, key="T1", value="orig"):
        path = key + ".py"
        return {"candidate": value, "files": [self.file(path, "withdraw = " + repr(value))],
                "before": "缺少读回", "after": "重新读取", "interface": "查状态", "data": "核对权限",
                "methods": "withdraw", "choices": "沿用现有服务"}

    def observations(self):
        return {**PASS, "untested": [], "observations": [
            {**self.proof, "exploration": "撤回后重新读取，确认待办与状态一起更新", "case": "C1", "scope": scope, "environment": "本地隔离", "input": "撤回",
             "at": AT, "mode": "actual", "verdict": "pass", "request": "POST", "response": "200",
             **outcome(WITHDRAWN)}
            for scope in self.params["scope"]]}

    def deliver(self, key="T1", *, candidate=None):
        self.stage("develop", self.code(key, str(self.round)) if candidate is None else candidate, key)
        self.stage("pre", PASS, key)
        if self.params["integration"] == "required":
            self.stage("integration", self.observations(), key)
            self.stage("post", PASS, key)
        self.stage("test", self.observations(), key)

    def reopen_deferred(self):
        self.cmd("prepare", "T2", "--round", 1, data=self.params)
        self.approved("defer", "T2", "--round", 1, "--reason", "等待设备", "--next", "核对详情")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        history = self.model()
        self.approved("reopen", "T2", "--round", 1)
        self.approved("link", "T2", "--requirement", "R17@1")
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "补交详情"})
        self.round = 2
        self.stage("requirements", DUAL, "T2")
        return history

    def defect(self, key):
        return {"verdict": "fail", "kind": "code", "basis": "对照当前候选", "issues": ["遗漏 " + key],
                "bugs": [{"id": key, "title": "遗漏 " + key, "scope": "PC", "foundAt": AT, **self.proof}]}


class LifecycleTest(LifecycleFixture):
    def test_confirmed_direct_query_cannot_skip_pre_by_self_assessment(self):
        self.owner_query()
        gate = self.cmd("resume", "T1")["gate"]
        self.assertEqual(gate["testing"], "未执行")
        self.assertFalse(gate["deliveryVerified"])
        self.assertEqual(self.model()["tasks"][0]["rounds"][0]["reviews"], [])
        with self.assertRaisesRegex(ValueError, "负责人"):
            self.dispatch("T1", "develop")
        with self.assertRaisesRegex(ValueError, "代码审核"):
            self.dispatch("T1", "test", request="bypass")
        self.stage("pre", PASS)
        opened = self.stage("test", self.query_report())
        self.assertEqual([c["expected"] for c in opened["criteria"]], ["数量：1", "数量：0"])
        self.assertTrue(opened["exploration"])
        task = self.model()["tasks"][0]
        self.assertEqual([r["role"] for r in task["dispatches"].values()], ["lw-code-reviewer", "lw-tester"])
        self.assertEqual(len(self.auth), 1)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.assertTrue(self.cmd("resume", "T1")["gate"]["deliveryVerified"])
        self.threads["t1"]["answer"]["report"]["verdict"] = "fail"
        gate = self.cmd("resume", "T1")["gate"]
        self.assertEqual(gate["status"], "paused")
        self.assertFalse(gate["deliveryVerified"])

    def test_direct_examples_have_to_be_confirmed_and_cannot_replace_a_draft_review(self):
        with patch.object(self, "approved", wraps=self.approved) as opened:
            terms = self.confirmed_query()
            args = (*opened.call_args.args[:2], "T2", *opened.call_args.args[3:])
        self.reject(*args, data=dict(terms, expectations={}))
        self.reject(*args, data=dict(terms, impact="full"))
        self.reject(*args, data=terms, message="缺本人决定")
        preview = self.permit(*args, data=terms)
        self.assertIn("数量：0", preview["selected"]["question"])
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, tdd=True))
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, integration="required"))
        self.target = dict(title="查班", detail="外部产品补充", source="spec.md", scope=["PC"],
                           acceptance=list(terms["expectations"]), author="main")
        self.cmd("draft", "T1", "--revision", 1, data=self.target)
        self.reject("prepare", "T1", "--round", 1, data=self.params, message="独立")
        report = self.goal_review()
        report["goal"].update(impact="query", expectations=terms["expectations"])
        self.stage("requirements", report)
        self.cmd("prepare", "T1", "--round", 1, data=self.params)

    def test_owner_needs_start_scope_and_original_self_test(self):
        self.confirmed_query()
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        submit = ("submit", "T1", "--round", 1)
        report = dict(self.code(), selfTest=self.proof)
        self.reject(*submit, data=report)
        self.cmd("approve", "T1", "both", "--round", 1)
        gate = self.cmd("resume", "T1")["gate"]
        self.assertIn("submit", gate["next"])
        self.assertFalse(gate["deliveryVerified"])
        self.reject(*submit, data=self.code())
        self.reject(*submit, data=dict(report, selfTest=report["files"][0]), message="单独提供")
        self.reject(*submit, data=dict(self.code("other"), selfTest=self.proof))
        self.cmd(*submit, "--preview", data=report)
        self.assertNotIn("candidate", self.model()["tasks"][0]["rounds"][0])
        self.cmd(*submit, data=report)
        self.cmd(*submit, data=report)
        self.reject(*submit, data=dict(report, after="重新声明"))
        self.file("evidence.log", "已修改")
        with self.assertRaisesRegex(ValueError, "原件"):
            self.dispatch("T1", "test")

    def test_delivery_rechecks_existing_caller_contract_self_test_and_originals(self):
        self.file("desk.py", "from T1 import withdraw\n")
        self.file("unrelated.py", "from other import withdraw\n")
        self.file("contract.json", '{"order":"input"}')
        self.params["inputs"] = ["contract.json"]
        self.owner_query()
        self.stage("pre", PASS)
        self.stage("test", self.query_report())
        gate = lambda: self.cmd("resume", "T1")["gate"]
        self.file("unrelated.py", "unrelated = 1")
        self.assertEqual(gate()["status"], "verified")
        for path in ("desk.py", "contract.json", "evidence.log", "spec.md", "T1.py", "evidence-T1-2-0.json"):
            with self.subTest(path=path):
                original = (self.root / path).read_bytes()
                self.file(path, "changed")
                stopped = gate()
                self.assertEqual(stopped["status"], "paused")
                self.assertFalse(stopped["deliveryVerified"])
                (self.root / path).write_bytes(original)
        self.assertEqual(gate()["status"], "verified")
        self.file("desk.py", "from T1 import withdraw\norder='sorted'")
        self.round += 1
        self.cmd("prepare", "T1", "--round", 2, data=self.params)
        self.cmd("approve", "T1", "both", "--round", 2)
        self.cmd("submit", "T1", "--round", 2, data=dict(self.code(), selfTest=self.proof))
        self.assertEqual(gate()["testing"], "未执行")
        self.stage("pre", PASS)
        self.stage("test", self.query_report())
        self.assertEqual(gate()["status"], "verified")
        self.assertEqual(len(self.auth), 1)

    def test_input_files_are_bound_but_never_grant_write_permission(self):
        self.confirmed_query()
        self.file("client.ts", "import { run } from './api'")
        self.file("expected.json", "[]")
        params = dict(self.params, files=["api.ts"])
        for paths in (["not-there.md"], ["../other.md"], ["expected.json", "expected.json"], ["api.ts"]):
            self.reject("prepare", "T1", "--round", 1, data=dict(params, inputs=paths))
        prepared = self.cmd("prepare", "T1", "--round", 1, data=dict(params, inputs=["expected.json"]))
        self.assertEqual(set(prepared["inputs"]), {"client.ts", "expected.json"})
        self.file("client.ts", "unexpected = true")
        self.reject("approve", "T1", "both", "--round", 1, message="client.ts")

    def owner_failure(self):
        self.owner_query()
        self.stage("pre", PASS)
        failure = dict(self.query_report()["observations"][0], verdict="fail", **outcome({"数量": 1}, {"数量": 0}))
        self.stage("test", dict(self.defect("B1"), observations=[failure]))
        return dict(self.code(value="fixed"), rootCause="跨夜", fixedAt=datetime.now(timezone.utc).isoformat(),
                    selfTest=self.file("after.log", "重跑跨夜与零点两项"))

    def test_first_owner_correction_keeps_defect_and_requires_review_and_new_retest(self):
        corrected = self.owner_failure()
        submit = ("submit", "T1", "--round", 1, "--bug")
        self.reject(*submit, "wrong", data=corrected)
        self.reject(*submit, "B1", data=dict(corrected, fixedAt=AT))
        self.cmd(*submit, "B1", data=corrected)
        self.cmd(*submit, "B1", data=corrected)
        status = self.cmd("resume", "T1")
        self.assertEqual(status["status"]["status"], "active")
        self.assertEqual(status["task"]["bugs"][0]["status"], "recheck")
        self.assertEqual(len(status["task"]["batches"]), 1)
        with self.assertRaisesRegex(ValueError, "代码审核"):
            self.dispatch("T1", "test", request="early")
        self.stage("pre", PASS)
        report = dict(self.query_report(), regression="相邻日期", retested=["B1"])
        self.create("T1", "test", report)
        self.dispatch("T1", "test", action="collect")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        task = self.model()["tasks"][0]
        self.assertEqual([r["stage"] for r in task["rounds"][0]["reviews"]], ["pre", "test", "pre", "test"])
        self.assertEqual(task["bugs"][0]["status"], "closed")
        self.assertEqual(task["batches"][0]["status"], "verified")
        self.file("evidence-T1-2-0.json", "missing failure")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")

    def test_repeat_after_owner_correction_routes_to_specialist_and_rechecks_original(self):
        corrected = self.owner_failure()
        self.cmd("submit", "T1", "--round", 1, "--bug", "B1", data=corrected)
        self.stage("pre", self.defect("B1"))
        self.reject("submit", "T1", "--round", 1, "--bug", "B1", data=dict(corrected, after="同人再改"))
        self.stage("fix", lambda: dict(self.code(value="fixed2"), rootCause="日期边界", fixedAt=AT),
                   more=("--bug", "B1"))
        self.stage("pre", PASS)
        self.stage("test", dict(self.query_report(), regression="相邻日期", retested=["B1"]))
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.assertEqual([b["status"] for b in self.model()["tasks"][0]["batches"]], ["failed", "verified"])

    def test_owner_can_only_replace_the_approved_part_of_a_feature_proof(self):
        _, key = self.source_fact()
        self.target["features"] = [key]
        self.start_intent("--feature", key + "@1", "--baseline", "pc@123")
        self.params.update(files=["source.py"], steps="保留原权限，改用本店状态")
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.stage("design", self.design)
        self.stage("cases", PASS)
        self.cmd("approve", "T1", "both", "--round", 1)
        report = dict(self.code("source", "仅限本店"), selfTest=self.proof)
        self.file("fact.md", "换了产品规则")
        self.reject("submit", "T1", "--round", 1, data=report, message="fact.md")
        self.file("fact.md", "禁止跨店撤回")
        self.cmd("submit", "T1", "--round", 1, data=report)
        self.stage("pre", PASS)
        self.stage("test", self.observations())
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.file("source.py", "再次修改")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")

    def test_requested_reviews_and_tdd_override_reusable_examples(self):
        self.target.pop("ui")
        self.target.update(author="main", acceptance=[CASE["rule"], "跨店拒绝"])
        self.approved("open", "--key", "T1", "--title", "撤回", "--source", "spec.md",
                      data=self.terms(counterexamples=["跨店拒绝"], review=["cases"]))
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        report = self.goal_review()
        report["goal"]["useCriteria"] = True
        self.stage("requirements", report)
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, steps="直接做"))
        prepared = self.cmd("prepare", "T1", "--round", 1, data=dict(self.params, tdd=True))
        self.assertEqual(prepared["planning"], ["plan", "design", "cases"])
        self.reject("approve", "T1", "both", "--round", 1)

    def test_owner_local_change_keeps_independent_code_review(self):
        self.owner_query("local")
        with self.assertRaisesRegex(ValueError, "代码审核"):
            self.dispatch("T1", "test", request="early")
        self.stage("pre", PASS)
        self.stage("test", self.query_report())
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_confirmed_change_needs_delta_review_and_replaces_test_evidence(self):
        self.owner_query()
        self.stage("pre", PASS)
        self.stage("test", self.query_report())
        terms = self.terms(goal="按日查班", acceptance=["跨夜至 00:01 可见"], counterexamples=["零点恰好结束不显示"],
                           proposals=[], impact="query")
        change = ("link", "T1")
        question = self.permit(*change, data=terms)["selected"]["question"]
        self.assertIn("仅确认以下变化", question)
        self.assertNotIn("本地隔离", question)
        self.cmd(*change, data=terms)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.round = 2
        self.reject("prepare", "T1", "--round", 2, data=self.params)
        self.target = dict(title="查班", detail="校正跨日口径", source="spec.md", scope=["PC"],
                           acceptance=terms["acceptance"] + terms["counterexamples"], author="main")
        self.cmd("draft", "T1", "--revision", 1, data=self.target)
        self.reject("prepare", "T1", "--round", 2, data=self.params)
        report = self.goal_review()
        report["goal"].update(impact="query", useCriteria=True, expectations=dict(zip(
            self.target["acceptance"], ["数量：1", "数量：0"])))
        self.stage("requirements", report)
        prepared = self.cmd("prepare", "T1", "--round", 2, data=self.params)
        self.assertEqual(prepared["planning"], [])
        self.cmd("approve", "T1", "both", "--round", 2)
        self.cmd("submit", "T1", "--round", 2, data=dict(self.code(value="new"), selfTest=self.proof))
        self.assertEqual(self.cmd("resume", "T1")["gate"]["testing"], "未执行")
        self.stage("pre", PASS)
        self.stage("test", self.query_report())
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.assertEqual(len(self.auth), 2)

    def test_shared_contract_reuses_reviewed_examples_and_keeps_both_reviews_and_integration(self):
        self.target.pop("ui")
        self.params.update(scope=["PC", "服务端"], integration="required", files=["T1.py"], steps="回读两端")
        self.target.update(scope=self.params["scope"], author="main", acceptance=[CASE["rule"], "跨店拒绝"])
        self.approved("open", "--key", "T1", "--title", "撤回", "--source", "spec.md",
                      data=self.terms(counterexamples=["跨店拒绝"]))
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        report = self.goal_review()
        report["goal"]["useCriteria"] = True
        self.stage("requirements", report)
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, integration="single"))
        prepared = self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.assertEqual(prepared["planning"], [])
        self.assertEqual(list(prepared["verification"]), ["pre", "integration", "post", "test"])
        self.cmd("approve", "T1", "both", "--round", 1)
        self.cmd("submit", "T1", "--round", 1, data=dict(self.code(), selfTest=self.proof))
        self.stage("pre", PASS)
        def observed():
            rows = self.observations()["observations"]
            return dict(PASS, untested=[], observations=[dict(obs, case="R1") for obs in rows]
                        + [dict(obs, case="R2", input="跨店", **outcome(DENIED)) for obs in rows])
        self.stage("integration", observed())
        with self.assertRaisesRegex(ValueError, "联调后"):
            self.dispatch("T1", "test", request="early")
        self.stage("post", PASS)
        self.stage("test", observed())
        task = self.model()["tasks"][0]
        self.assertEqual([r["stage"] for r in task["dispatches"].values()],
                         ["requirements", "pre", "integration", "post", "test"])
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_query_uses_reviewed_criteria_and_separate_test(self):
        self.read_only_goal()
        params = dict(self.params, steps="在原查询按日取交集，验证后可撤销该改动")
        prepared = self.cmd("prepare", "T1", "--round", 1, data=params)
        self.assertEqual((prepared["planning"], list(prepared["verification"])), ([], ["pre", "test"]))
        self.reject("prepare", "T1", "--round", 1, data=self.params, message="冲突")
        self.cmd("prepare", "T1", "--round", 1, data=params)
        for stage in ("plan", "design", "cases"):
            with self.assertRaisesRegex(ValueError, "已合并"):
                self.dispatch("T1", stage, request=stage)
        for key in ("plan", "cases"):
            self.reject("revise", "T1", key, "--generation", 1, "--round", 1, message="另开一轮")
        self.assertFalse(self.cmd("approve", "T1", "both", "--round", 1, "--preview")["decisions"])
        self.cmd("approve", "T1", "both", "--round", 1)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        with self.assertRaisesRegex(ValueError, "多人开发"):
            self.dispatch("T1", "develop", request="split", data={**SPLIT, "part": "front"})
        self.stage("develop", self.code())
        self.stage("pre", PASS)
        self.assertIn("独立测试", self.cmd("resume", "T1")["gate"]["next"])
        self.stage("test", self.query_report())
        self.assertEqual(self.cmd("resume", "T1")["gate"]["testing"], "已通过")
        self.assertEqual(len(self.model()["receipts"]), 1)

    def test_local_requires_design_and_pre_and_independent_test(self):
        self.read_only_goal("local", "local")
        p = self.cmd("prepare", "T1", "--round", 1, data=dict(self.params, steps="沿用原契约只修边界"))
        self.assertEqual((p["planning"], list(p["verification"])), (["design"], ["pre", "test"]))
        self.reject("approve", "T1", "both", "--round", 1, message="独立回执")
        wrong = deepcopy(self.design)
        wrong["cases"][0]["expected"] = "数量：0"
        self.stage("design", wrong)
        self.reject("approve", "T1", "both", "--round", 1, message="独审的业务预期")
        self.cmd("revise", "T1", "cases", "--round", 1, "--generation", 1)
        self.stage("design", self.design)
        self.cmd("approve", "T1", "both", "--round", 1)
        self.stage("develop", self.code())
        with self.assertRaisesRegex(ValueError, "代码审核"):
            self.dispatch("T1", "test", request="early")
        self.stage("pre", PASS)
        self.stage("test", self.query_report())
        self.assertEqual(self.cmd("resume", "T1")["gate"]["testing"], "已通过")

    def test_grant_alone_cannot_remove_reviews(self):
        self.read_only_goal(reviewed="full")
        p = self.cmd("prepare", "T1", "--round", 1, data=dict(self.params, steps="验证边界"))
        self.assertEqual(p["planning"], ["design", "cases"])
        self.assertIn("pre", p["verification"])
        self.stage("design", self.design)
        self.reject("approve", "T1", "both", "--round", 1, message="独立回执")
        model = self.model()
        model["tasks"][0]["rounds"][0]["impact"] = "query"
        with self.assertRaisesRegex(ValueError, "独审|预期|本轮"):
            self.tools["life"]["validate"](model)

    def test_full_review_cannot_use_shortcuts(self):
        self.read_only_goal("full", "query")
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, steps="直接改"), message="合并实施")
        p = self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.assertEqual(p["planning"], ["plan", "design", "cases"])
        self.assertIn("pre", p["verification"])

    def test_query_escalates_for_tdd_and_linked_execution(self):
        self.read_only_goal()
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, tdd=True, steps="跳过"), message="TDD")
        prepared = self.cmd("prepare", "T1", "--round", 1, data=dict(self.params, integration="required"))
        self.assertEqual(prepared["planning"], ["plan", "design", "cases"])
        self.assertEqual(list(prepared["verification"]), ["pre", "integration", "post", "test"])

    def test_exploratory_failure_requires_review_and_original_input_after_fix(self):
        self.read_only_goal()
        self.cmd("prepare", "T1", "--round", 1, data=dict(self.params, steps="按天查班"))
        self.cmd("approve", "T1", "both", "--round", 1)
        self.stage("develop", self.code())
        self.stage("pre", PASS)
        report = self.query_report()
        extra = dict(report["observations"][0], input="三个跨日班次", exploratory=True, **outcome({"数量": 3}))
        failure = dict(extra, verdict="fail", **outcome({"数量": 3}, {"数量": 2}))
        self.stage("test", dict(self.defect("B1"), observations=report["observations"] + [failure]))
        tester = "t" + str(self.n)
        self.stage("fix", lambda: dict(self.code(value="fixed"), rootCause="提前截断", fixedAt=AT),
                   more=("--bug", "B1", "--owner", tester, "--owner-role", "lw-tester"))
        with self.assertRaisesRegex(ValueError, "代码审核"):
            self.dispatch("T1", "test", request="early")
        self.stage("pre", PASS)
        report.update(regression="补测三班", retested=["B1"])
        report["observations"].append(extra)
        self.create("T1", "test", report)
        for replacement in ([], [dict(extra, input="不同场景")]):
            with self.assertRaisesRegex(ValueError, "原件|原失败"):
                self.dispatch("T1", "test", action="receipt",
                              data=dict(report, observations=report["observations"][:-1] + replacement))
        self.dispatch("T1", "test", action="collect")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["testing"], "已通过")
        self.assertEqual(self.model()["tasks"][0]["bugs"][0]["status"], "closed")

    def test_ui_delta_reuses_only_coverage_and_rechecks_the_original_review(self):
        self.register()
        self.approved("open", "--key", "T1", "--title", "撤回", "--source", "spec.md",
                      "--requirement", "R17@0", data=self.terms())
        self.target["changes"] = [dict(title="撤回", detail="允许审核前撤回", source="spec.md", scope="PC",
                                       role="申请人", baseline="pc@123", environment="本地隔离", task="T1")]
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.stage("requirements", self.goal_review())
        new_ui = self.file("layout.html", '<button class="primary">撤回</button>')
        self.stage("ui", {"version": "u2", "detail": "强调撤回按钮", **new_ui})
        self.cmd("draft", "T1", "--revision", 1,
                 data=dict(self.target, ui={"version": "u2", "source": "layout.html"}))
        opened = self.create("T1", "requirements", {}, more=("--owner", "t2", "--owner-role", "lw-ui"))
        delta = opened["uiReview"]
        for key in ("state", "logic", "goal"):
            self.assertNotIn("verdict", delta[key])
            delta[key].update(PASS, basis="只变更按钮样式，核对交互、权限与反馈无变更")
        answer = self.threads["t3"]["answer"]
        answer["report"] = delta
        args = ("dispatch", "T1", "requirements", "--request", "q3", "--round", 1, "--action", "collect")
        self.reject(*args, message="表现层")
        delta["uiDelta"]["presentationOnly"] = True
        with patch.dict(delta["goal"]["expectations"], {CASE["rule"]: brief(DENIED)}):
            self.reject(*args, message="业务预期")
        self.assertEqual(self.cmd(*args)["effect"], "advance")
        self.assertEqual(self.cmd(*args)["effect"], "ignore")
        self.assertIn("原型局部复审", self.snapshot()["handbook.html"].decode())
        self.plan_round()
        with patch.dict(self.threads["t1"]["answer"], report=DUAL):
            self.reject("approve", "T1", "both", "--round", 1, message="回执失效")
        self.deliver()
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_ui_delta_cannot_span_a_changed_product_rule(self):
        self.start_intent()
        self.file("new-ui.html", "<button>撤回</button>")
        self.cmd("draft", "T1", "--revision", 1,
                 data=dict(self.target, detail="增加代理撤回权限", ui={"version": "u2", "source": "new-ui.html"}))
        report = {**self.goal_review(), "uiDelta": {"base": "old", "presentationOnly": True}}
        self.assertNotIn("uiReview", self.create("T1", "requirements", report))
        with self.assertRaisesRegex(ValueError, "完整审核"):
            self.dispatch("T1", "requirements", action="collect")

    def test_clean_review_collect_checks_author_but_does_not_wake_them(self):
        self.start_intent()
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        def collect(stage, report, *, author=False):
            self.create("T1", stage, report, pending=author)
            thread = "t" + str(self.n)
            args = ("dispatch", "T1", stage, "--round", 1, "--request", "q" + str(self.n), "--action", "collect")
            self.reject(*args, "--thread", "wrong")
            self.reject(*args, data=report, message="不接受")
            if author:
                self.reject(*args, message="created")
                result = self.cmd(*args, "--thread", thread)
                self.assertTrue(result["request"]["mainOnly"])
                self.assertEqual(result["targets"], [])
            else:
                result = self.cmd(*args)
            self.assertEqual(result["effect"], "advance")
            self.assertEqual(list(result["request"]["acks"]), ["main"])
            before = self.snapshot()
            self.assertEqual(self.cmd(*args)["effect"], "ignore")
            self.assertEqual(before, self.snapshot())
        collect("plan", self.plan)
        collect("design", self.design)
        collect("cases", PASS, author=True)
        self.cmd("approve", "T1", "both", "--round", 1)
        collect("develop", self.code())
        collect("pre", PASS, author=True)
        collect("test", self.observations())
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_collect_failed_review_still_delivers_to_the_actual_author(self):
        self.start_intent()
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.stage("plan", self.plan)
        self.stage("design", self.design)
        opened = self.create("T1", "cases", dict(PASS, verdict="fail", kind="revision", issues=["撤回边界"]))
        launch = opened["launch"]
        self.assertEqual(launch["fork_turns"], "none")
        self.assertEqual(launch["argv"][-5:], ["--request", opened["request"]["id"],
                                              "--version", opened["request"]["version"], "lw-tester"])
        waiting = self.dispatch("T1", "cases", action="collect")
        self.assertEqual(waiting["effect"], "relay")
        self.assertEqual(waiting["targets"], [opened["request"]["owner"]])
        self.assertEqual(self.dispatch("T1", "cases", action="collect")["effect"], "relay")
        self.receive(waiting)
        self.assertEqual(self.dispatch("T1", "cases", action="collect")["effect"], "advance")
        self.assertEqual(self.dispatch("T1", "cases", action="collect")["effect"], "ignore")

    def test_collect_never_replaces_an_unavailable_or_ambiguous_original(self):
        self.start_intent()
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.create("T1", "plan", self.plan, pending=True)
        args = ("dispatch", "T1", "plan", "--round", 1, "--request", "q2", "--action", "collect")
        self.reject(*args, "--thread", "t2", message="created")
        self.dispatch("T1", "plan", action="created", more=("--thread", "t2"))
        self.threads["t2"]["status"] = "active"
        self.reject(*args)
        self.threads["t2"]["status"] = "completed"
        answer = self.threads["t2"]["answer"]
        with patch.dict(answer, version="different"):
            self.reject(*args, message="唯一匹配")
        with patch.dict(self.host, require_terminal=lambda *a, **kw: dict(status="completed", answers=[
                json.dumps(answer), json.dumps(dict(answer, report=dict(self.plan, version="other")))])):
            self.reject(*args, message="唯一匹配")
        self.assertEqual(self.cmd(*args)["effect"], "advance")

    def test_intent_expected_facts_override_a_mistaken_pass_and_blocking_gaps(self):
        denial = "跨店撤回必须拒绝，单据保持待审且无通知"
        self.target["acceptance"].append(denial)
        self.start_intent(counterexamples=[denial])
        case = dict(CASE, id="C2", rule=denial, precondition="跨店")
        self.design["cases"].append(case)
        self.plan_round(authorize=False)
        approve = ("approve", "T1", "both", "--round", 1)
        self.reject(*approve, message="业务预期不符")
        for i, change in enumerate(({"通知次数": False}, {}, {}), 1):
            self.cmd("revise", "T1", "cases", "--round", 1, "--generation", i)
            case["expected"] = brief({**DENIED, **change})
            self.stage("design", dict(self.design, version="c" + str(i + 1),
                                      gaps=["拒绝后未验回读"] if i == 2 else [], excluded=["未授权生产切换"]))
            self.stage("cases", PASS)
            if i < 3:
                self.reject(*approve, message="业务预期" if i == 1 else "缺口")
        self.cmd(*approve)
        self.assertEqual(self.model()["tasks"][0]["rounds"][0]["expectations"][denial], brief(DENIED))

    def test_intent_passing_review_needs_independent_expected_facts(self):
        self.approved("open", "--key", "T1", "--title", "撤回", "--source", "spec.md", data=self.terms())
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        audit = self.goal_review()
        del audit["goal"]["expectations"]
        self.create("T1", "requirements", audit)
        with self.assertRaisesRegex(ValueError, "业务预期"):
            self.dispatch("T1", "requirements", action="receipt", data=audit)

    def test_intent_two_tasks_on_one_endpoint_and_a_shared_clause(self):
        self.register()
        first, second, shared = CASE["rule"], "撤回记录查询", "列表同步"
        for k, rule in (("T1", first), ("T2", second)):
            self.approved("open", "--key", k, "--title", rule, "--source", "spec.md", "--requirement", "R17@0",
                          data=self.terms(acceptance=[rule, shared]))
        self.target.update(acceptance=[first, second, shared])
        draft = ("draft", "T1", "--revision", 0)
        for bad in ({first: ["T2"]}, {shared: ["T1"]}, {first: ["T1", "T1"]}, {second: ["unknown"]}):
            self.reject(*draft, data=dict(self.target, acceptanceTasks=bad))
        self.cmd(*draft, data=self.target)
        self.cmd(*draft, data=self.target)
        self.assertEqual(self.model()["requirements"][0]["drafts"][0]["acceptanceTasks"],
                         {first: ["T1"], second: ["T2"], shared: ["T1", "T2"]})
        audit = self.goal_review()
        audit["goal"]["intents"].append(self.model()["tasks"][1]["intent"])
        self.stage("requirements", audit)
        for k, rule in (("T1", first), ("T2", second)):
            for wrong in ([rule], [first, second, shared]):
                self.reject("prepare", k, "--round", 1, data={**self.params, "acceptance": wrong})
            self.cmd("prepare", k, "--round", 1, data=self.params)
        self.assertEqual([t["rounds"][0]["acceptance"] for t in self.model()["tasks"]],
                         [[first, shared], [second, shared]])
        self.design["cases"].append(dict(CASE, rule=shared, id="C2"))
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", PASS)
        test = self.observations()
        test["observations"].append(dict(test["observations"][0], case="C2"))
        self.stage("test", test)
        self.reject("archive", "R17", "requirement", "--revision", 1, "--preview")
        self.approved("defer", "T2", "--round", 1, "--reason", "查询稍后", "--next", "核对查询")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        release = self.model()["requirements"][0]["versions"][0]["delivery"]
        self.assertEqual([r["task"] for r in release["tasks"]], ["T1"])
        self.assertEqual(release["deferred"][0]["acceptance"], [second, shared])

    def test_intent_integration_skips_local_behavior_but_test_still_needs_it(self):
        local = "仅电脑端关闭撤回提示"
        self.params.update(scope=["PC", "服务端"], integration="required")
        self.target.update(scope=self.params["scope"], acceptance=[CASE["rule"], local], acceptanceScope={local: ["PC"]})
        self.design["cases"].append(dict(CASE, id="C2", rule=local, steps="Esc", expected=brief(CLOSED)))
        self.start_intent(acceptance=self.target["acceptance"], acceptanceScope=self.target["acceptanceScope"])
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, integration="single"), message="多端必须联调")
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", PASS)
        for stage, proof in (("integration", self.observations()), ("post", PASS)):
            opened = self.stage(stage, proof)
            self.assertEqual(opened["integrationCases"], [("C1", "PC"), ("C1", "服务端")])
        report = self.observations()
        report["observations"].append(dict(self.proof, case="C2", scope="PC", input="Esc", at=AT,
                                           environment="本地隔离", mode="actual", verdict="pass", **outcome(CLOSED)))
        self.create("T1", "test", report)
        report = self.threads["t" + str(self.n)]["answer"]["report"]
        with patch.dict(report, observations=report["observations"][:-1]), self.assertRaisesRegex(ValueError, "未覆盖"):
            self.dispatch("T1", "test", action="receipt", data=report)
        self.dispatch("T1", "test", action="receipt", data=report)
        self.dispatch("T1", "test", action="ack")
        result = self.cmd("resume", "T1")
        self.assertEqual((result["status"]["status"], result["gate"]["status"]), ("delivered", "verified"))

    def test_intent_explicitly_separate_local_checks_need_no_invented_cross_endpoint_requests(self):
        self.register()
        local = "电脑端关闭提示"
        self.params.update(scope=["PC", "手机"])
        self.target.update(scope=self.params["scope"], acceptance=[CASE["rule"], local],
                           acceptanceScope={CASE["rule"]: ["手机"], local: ["PC"]})
        self.approved("open", "--key", "T1", "--title", "本地操作", "--source", "spec.md", "--requirement", "R17@0",
                      data=self.terms(acceptance=self.target["acceptance"], acceptanceScope=self.target["acceptanceScope"]))
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.stage("requirements", self.goal_review())
        self.design["cases"].append(dict(CASE, id="C2", rule=local, steps="Esc", expected=brief(CLOSED)))
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", PASS)
        report = self.observations()
        report["observations"][0].update(case="C2", input="Esc", **outcome(CLOSED))
        self.stage("test", report)
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)

    def test_intent_one_question_binds_original_results_and_stop(self):
        args = ("open", "--key", "T1", "--title", "撤回接口", "--source", "spec.md", "--new-requirement", "订单")
        terms = self.terms(counterexamples=["跨店拒绝且无写入"])
        preview = self.permit(*args, data=terms)
        self.assertEqual(len(preview["decisions"]), 1)
        self.assertFalse(self.card.exists())
        for text in ("跨店拒绝且无写入", "按现有权限校验", "仅限本店", "订单", "开发", "不归档", "？"):
            self.assertIn(text, preview["selected"]["question"])
        for key, value in (("stop", "plan"), ("counterexamples", []), ("constraints", []), ("review", ["start"])):
            self.reject(*args, data={**terms, key: value})
        self.assertFalse(self.card.exists())
        self.cmd(*args, data=terms)
        self.cmd(*args, data=terms)
        self.assertEqual(len(self.model()["receipts"]), 1)
        self.reject("draft", "T1", "--revision", 0, data=self.target, message="验收")
        self.target["acceptance"].extend(terms["counterexamples"])
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.stage("requirements", self.goal_review())
        for bad in ({"environment": "生产"}, {"acceptance": [CASE["rule"]]}):
            self.reject("prepare", "T1", "--round", 1, data={**self.params, **bad})
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.create("T1", "design", self.design)
        with self.assertRaisesRegex(ValueError, "所有验收条件"):
            self.dispatch("T1", "design", action="receipt", data=self.design)

    def test_intent_engineering_revisions_and_delivery_without_human_receipts(self):
        self.start_intent()
        self.plan_round(authorize=False)
        args = ("approve", "T1", "both", "--round", 1)
        self.assertEqual(self.cmd(*args, "--preview")["decisions"], [])
        self.cmd(*args)
        self.cmd("revise", "T1", "cases", "--round", 1)
        self.stage("design", dict(self.design, version="c2"))
        self.reject(*args)
        self.stage("cases", PASS)
        self.cmd(*args)
        self.deliver()
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        model = self.model()
        self.assertEqual([r["action"] for r in model["receipts"]], ["intent"])
        rd = model["tasks"][0]["rounds"][0]
        self.assertFalse(rd["approvals"])
        self.assertEqual(set(rd["checks"]), {"start", "cases"})
        self.assertNotIn("archive", rd)
        self.reject("archive", "T1", "task", "--round", 1)
        self.auth.clear()
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.reject(*args, message="本人决定")

    def test_intent_plan_stop_and_changed_scope_require_a_real_delta(self):
        self.start_intent(stop="plan")
        self.plan_round(authorize=False)
        gate = self.cmd("resume", "T1")["gate"]
        self.assertEqual((gate["status"], gate["development"]), ("planned", "未开始"))
        self.cmd("approve", "T1", "cases", "--round", 1)
        self.reject("approve", "T1", "both", "--round", 1, message="开发")
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "early", "--action", "open")
        self.reject("link", "T1", data=self.terms())
        change = self.permit("link", "T1", data=self.terms())
        self.assertNotIn(self.terms()["goal"], change["selected"]["question"])
        before = self.model()["tasks"][0]["rounds"][0]
        self.assertEqual(self.cmd("link", "T1", data=self.terms())["continuedRound"], 1)
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.cmd("approve", "T1", "both", "--round", 1)
        after = self.model()["tasks"][0]["rounds"][0]
        self.assertEqual(before["intent"], after["planningIntent"])
        self.assertEqual(before["checks"]["cases"], after["checks"]["cases"])
        self.assertEqual(before["reviews"], after["reviews"])
        self.deliver()
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_intent_plan_allows_manual_case_review_and_checks_stale_materials(self):
        self.start_intent(stop="plan", review=["cases", "start"])
        self.plan_round(authorize=False)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.approved("approve", "T1", "cases", "--round", 1)
        self.reject("approve", "T1", "start", "--round", 1, "--preview", message="未授权开发")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "planned")
        self.file("cases.md", "用例原件已变化")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.approved("link", "T1", data=self.terms(review=["cases", "start"]))
        args = ("approve", "T1", "both", "--round", 1)
        self.reject(*args, "--preview")
        self.file("cases.md", "测试申请人撤回")
        preview = self.permit(*args)
        self.assertEqual(len(preview["decisions"]), 1)
        self.assertIn("开工", preview["decisions"][0])
        self.cmd(*args)
        self.deliver()
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_intent_plan_changes_to_scope_or_business_must_not_inherit_approval(self):
        self.start_intent(stop="plan")
        self.plan_round(authorize=False)
        self.approved("link", "T1", data=self.terms(constraints=["允许受托门店"]))
        self.reject("approve", "T1", "both", "--round", 1, message="授权已变化")
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="独立核对")
        self.assertNotIn("planningIntent", self.model()["tasks"][0]["rounds"][0])

    def test_intent_defer_and_resume_keep_open_and_rechecking_defects(self):
        self.start_intent()
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", self.defect("B1"))
        defer = ("defer", "T1", "--round", 1, "--reason", "优先级调整", "--next", "下周继续")
        self.reject(*defer, message="本人决定")
        for state in ("open", "recheck"):
            before = self.model()["tasks"][0]
            self.approved(*defer)
            gate = self.cmd("resume", "T1")["gate"]
            self.assertEqual(gate["pendingBugs"], {"B1": state})
            altered = self.model()
            del altered["tasks"][0]["deferred"]["checkpoint"]
            with self.assertRaisesRegex(ValueError, "延期依据"):
                self.tools["validate"](altered)
            altered = self.model()
            altered["tasks"][0]["bugs"][0]["status"] = "closed"
            with self.assertRaisesRegex(ValueError, "延期后候选"):
                self.tools["validate"](altered)
            self.reject("approve", "T1", "both", "--round", 1, message="延期")
            self.reject("link", "T1", "--preview", data=self.terms(scope=["PC", "服务端"]), message="恢复")
            self.reject("archive", "T1", "task", "--round", 1, "--preview")
            self.approved("reopen", "T1", "--round", 1)
            self.assertEqual(self.model()["tasks"][0], before)
            if state == "open":
                self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "遗漏权限检查", "fixedAt": AT},
                           more=("--bug", "B1"))
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "回归跨店拒绝", "retested": ["B1"]})
        self.assertEqual(self.model()["tasks"][0]["bugs"][0]["status"], "closed")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_intent_scope_adjustment_keeps_original_defect_and_candidate(self):
        self.start_intent()
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", self.defect("B1"))
        self.reject("link", "T1", "--preview", data=self.terms(scope=["服务端"]), message="受影响端")
        self.reject("link", "T1", "--preview", data=self.terms(environment="生产"), message="环境")
        self.params.update(scope=["PC", "服务端"], integration="required")
        self.target.update(scope=self.params["scope"])
        self.approved("link", "T1", data=self.terms())
        self.cmd("draft", "T1", "--revision", 1, data=self.target)
        self.round = 2
        self.stage("requirements", self.goal_review())
        self.reject("prepare", "T1", "--round", 2, data={**self.params, "baseline": ["other"]}, message="原范围")
        self.plan_round()
        self.assertEqual(self.model()["tasks"][0]["rounds"][-1]["priorDefects"]["bugs"], ["B1"])
        self.stage("develop", self.code())
        self.stage("pre", self.defect("B1"))
        self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "校验遗漏", "fixedAt": AT},
                   more=("--bug", "B1"))
        self.stage("pre", PASS)
        self.stage("integration", self.observations())
        self.stage("post", PASS)
        self.stage("test", {**self.observations(), "regression": "联调回归", "retested": ["B1"]})
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_intent_rule_change_preserves_open_defects_and_original_scope(self):
        self.start_intent()
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", self.defect("B1"))
        review = self.goal_review()
        review["goal"].update(verdict="fail", issues=["受托门店能否撤回有争议"])
        self.round = 2
        self.stage("requirements", review)
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="规则有矛盾")
        self.target["acceptance"].append("受托门店可以撤回")
        change = self.terms(acceptance=self.target["acceptance"], constraints=["仅本店或受托门店"])
        self.reject("link", "T1", "--preview", data={**change, "environment": "生产"})
        self.reject("link", "T1", data=change)
        preview = self.permit("link", "T1", data=change)
        self.assertIn("受托门店可以撤回", preview["selected"]["question"])
        self.assertIn("取消限制「仅限本店」", preview["selected"]["question"])
        self.assertNotIn(CASE["rule"], preview["selected"]["question"])
        self.assertNotIn(change["goal"], preview["selected"]["question"])
        self.cmd("link", "T1", data=change)
        self.cmd("draft", "T1", "--revision", 1, data=self.target)
        self.reject("prepare", "T1", "--round", 2, data=self.params)
        self.stage("requirements", self.goal_review())
        self.cmd("prepare", "T1", "--round", 2, data=self.params)
        task = self.model()["tasks"][0]
        self.assertEqual(task["rounds"][-1]["priorDefects"]["bugs"], ["B1"])
        self.assertNotEqual(task["rounds"][0]["intent"], task["intent"])

    def test_intent_successor_must_confirm_only_continuation_and_recheck_the_original(self):
        self.start_intent()
        self.plan_round()
        before = self.model()["tasks"][0]
        self.assertEqual(self.cmd("link", "T1", "--preview", data=self.terms())["decisions"], [])
        self.host["main_thread"] = lambda p: "next-main"
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.reject("link", "T1", data=self.terms())
        preview = self.permit("link", "T1", data=self.terms())
        self.assertIn("仅核对续接权限", preview["selected"]["question"])
        self.cmd("link", "T1", data=self.terms())
        self.assertEqual(self.model()["tasks"][0], before)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.auth.pop(next(line for line in self.auth if line.startswith("确认需求并授权 ")))
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.reject("link", "T1", "--preview", data=self.terms())

    def test_intent_requested_checkpoint_and_legacy_isolation(self):
        self.start_intent(review=["cases"])
        self.plan_round(authorize=False)
        args = ("approve", "T1", "both", "--round", 1)
        self.reject(*args)
        preview = self.permit(*args)
        self.assertEqual(len(preview["decisions"]), 1)
        self.assertIn("采用用例", preview["decisions"][0])
        self.cmd(*args)
        self.cmd("revise", "T1", "plan", "--round", 1)
        self.stage("plan", dict(self.plan, version="p2"))
        self.assertEqual(self.cmd(*args, "--preview")["decisions"], [])
        self.cmd(*args)
        self.deliver()
        self.add("OLD", req=None)
        self.reject("link", "OLD", data=self.terms())
        self.reject("open", "--key", "OLD", "--title", "撤回接口", "--source", "spec.md", "--preview",
                    data=self.terms())

    def test_intent_multi_endpoint_cannot_silently_narrow_checks_or_goal(self):
        self.params.update(scope=["PC", "服务端"], integration="required")
        self.target.update(scope=self.params["scope"])
        self.approved("open", "--key", "T1", "--title", "撤回接口", "--source", "spec.md", data=self.terms())
        self.reject("draft", "T1", "--revision", 0,
                    data={**self.target, "acceptanceScope": {CASE["rule"]: ["PC"]}}, message="适用端")
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.create("T1", "requirements", DUAL)
        with self.assertRaisesRegex(ValueError, "目标达成"):
            self.dispatch("T1", "requirements", action="receipt", data=DUAL)

    def test_intent_multi_endpoint_round_requires_originals_after_delivery(self):
        self.params.update(scope=["PC", "服务端"], integration="required")
        self.target.update(scope=self.params["scope"])
        denial = "跨店拒绝且无写入"
        self.target["acceptance"].append(denial)
        self.design["cases"].append(dict(CASE, id="C2", rule=denial, precondition="他店待审单", expected=brief(DENIED)))
        self.start_intent(counterexamples=[denial])
        self.reject("prepare", "T1", "--round", 1, data={**self.params, "scope": ["PC"]})
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", PASS)
        for stage in ("integration", "test"):
            report = self.observations()
            obs = report["observations"]
            obs.extend([dict(o, case="C2", input="跨店撤回", response="403", **outcome(DENIED)) for o in obs])
            if stage == "integration":
                self.stage(stage, report)
                self.stage("post", PASS)
            else:
                self.create("T1", stage, report)
                for altered in (obs[:-1], [*obs[:-1], dict(obs[-1], readback="")]):
                    with self.assertRaises(ValueError):
                        self.dispatch("T1", stage, action="receipt", data={**report, "observations": altered})
                self.receive(self.dispatch("T1", stage, action="receipt", data=report))
                self.assertEqual(self.dispatch("T1", stage, action="ack")["effect"], "advance")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        model = self.model()
        self.assertEqual(len(model["receipts"]), 1)
        self.assertIn("目标达成 · 通过", self.snapshot()["handbook.html"].decode())
        self.assertIn("交付结果", self.cmd("resume", "T1")["gate"]["next"])
        for k in ("cases", "start"):
            altered = deepcopy(model)
            altered["tasks"][0]["rounds"][0]["checks"][k] = "changed"
            with self.assertRaisesRegex(ValueError, "工程审核"):
                self.tools["validate"](altered)
        model["receipts"][0]["result"]["terms"]["constraints"] = []
        with self.assertRaisesRegex(ValueError, "授权"):
            self.tools["validate"](model)

    def test_tdd_opt_out_is_the_ordinary_round_in_either_order(self):
        self.start()
        prepare = ("prepare", "T1", "--round", 1)
        self.cmd(*prepare, data=self.params)
        before = self.snapshot()
        self.cmd(*prepare, data=dict(self.params, tdd=False))
        self.assertEqual(self.snapshot(), before)
        self.reject(*prepare, data=dict(self.params, tdd=True), message="轮次冲突")
        self.cmd("prepare", "T1", "--round", 2, data=dict(self.params, tdd=False))
        self.assertNotIn("tdd", self.model()["tasks"][0]["rounds"][-1])
        self.cmd("prepare", "T1", "--round", 2, data=self.params)

    def test_tdd_split_selects_only_the_assigned_end_and_does_not_leak_the_other_entry(self):
        self.params["tdd"] = True
        only_pc = {"case": "C1", "entry": "撤回按钮", "observe": "显示撤回", "scope": ["PC"]}
        api = {"case": "C2", "entry": "withdraw", "observe": "跨店被拒绝"}
        self.target["acceptance"].append("跨店拒绝")
        self.target["acceptanceScope"] = {"跨店拒绝": ["服务端"]}
        self.design["cases"].append(dict(CASE, id="C2", rule="跨店拒绝", expected=brief(DENIED)))
        self.design["tdd"] = [only_pc, api]
        self.split_round()
        first = self.dispatch("T1", "develop", request="front", data={**SPLIT, "part": "front"})
        second = self.dispatch("T1", "develop", request="back", data={"part": "back"})
        self.assertEqual(first["tdd"], [only_pc])
        self.assertEqual(second["tdd"], [api])
        self.assertEqual(first["template"]["report"], {"tdd": [only_pc]})
        self.assertEqual(second["template"]["report"], {"tdd": [api]})
        self.assertEqual(self.model()["tasks"][0]["rounds"][0]["cases"]["tdd"], [only_pc, api])
        self.part_writer(first, {**self.code("front"), "tdd": [api]})
        with self.assertRaisesRegex(ValueError, "TDD"):
            self.part_ack("front")

    def test_tdd_empty_repair_list_is_not_missing_or_another_ends_work(self):
        self.params["tdd"] = True
        api = {"case": "C1", "entry": "withdraw", "observe": "回读状态", "scope": ["服务端"]}
        self.design["tdd"] = [api]
        self.target["scope"] = ["PC", "服务端"]
        self.params.update(scope=self.target["scope"], integration="required")
        self.start()
        self.plan_round()
        self.stage("develop", {**self.code(), "tdd": [api]})
        self.stage("pre", self.defect("B1"))
        self.create("T1", "fix", lambda: {**self.code(value="fixed"), "rootCause": "遗漏", "fixedAt": AT},
                    more=("--bug", "B1"))
        original = self.threads["t" + str(self.n)]["answer"]["report"]
        for key in ({}, {"tdd": [api]}):
            original.update(key)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "TDD"):
                self.dispatch("T1", "fix", action="receipt", data=original)
        original["tdd"] = []
        self.assertEqual(self.dispatch("T1", "fix", action="receipt", data=original)["effect"], "relay")

    def test_tdd_writer_must_return_exactly_the_dispatched_checklist(self):
        self.start()
        self.params["tdd"] = True
        entry = {"case": "C1", "entry": "withdraw", "observe": "回读状态"}
        self.design["tdd"] = [entry]
        self.plan_round()
        code = self.code()
        self.create("T1", "develop", {**code, "tdd": [entry]})
        original = self.threads["t" + str(self.n)]["answer"]
        for wrong in [{}, {"tdd": True}, {"tdd": []}, {"tdd": [dict(entry, entry="another")]}]:
            original["report"] = {**code, **wrong}
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ValueError, "TDD"):
                self.dispatch("T1", "develop", action="receipt", data=original["report"])
        self.assertNotIn("candidate", self.model()["tasks"][0]["rounds"][0])
        original["report"] = {**code, "tdd": [entry]}
        self.dispatch("T1", "develop", action="receipt", data=original["report"])
        self.assertEqual(self.dispatch("T1", "develop", action="ack")["effect"], "advance")

    def test_tdd_review_gets_the_checklist_and_repair_excludes_unrelated_ends(self):
        self.params["tdd"] = True
        api = {"case": "C1", "entry": "withdraw", "observe": "状态变为已撤回", "scope": ["服务端"]}
        self.design["tdd"] = [api]
        self.target["scope"] = ["PC", "服务端"]
        self.params.update(scope=self.target["scope"], integration="required")
        self.start()
        self.plan_round()
        self.stage("develop", {**self.code(), "tdd": [api]})
        reviewed = self.stage("pre", self.defect("B1"))
        self.assertEqual(reviewed["tdd"], [api])
        repair = self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "页面遗漏", "fixedAt": AT, "tdd": []},
                            more=("--bug", "B1"))
        self.assertEqual(repair["request"]["batch"]["scope"], ["PC"])
        self.assertEqual(repair["tdd"], [])
        self.assertEqual(repair["template"]["report"], {"tdd": []})
        self.assertEqual(self.stage("pre", PASS)["tdd"], [api])
        self.stage("integration", self.observations())
        self.assertEqual(self.stage("post", PASS)["tdd"], [api])
        final = self.stage("test", {**self.observations(), "regression": "跨店", "retested": ["B1"]})
        self.assertNotIn("tdd", final)
        task = self.model()["tasks"][0]
        self.assertEqual(task["bugs"][0]["status"], "closed")
        self.assertEqual(task["rounds"][0]["delivery"]["candidate"], "fixed")

    def test_tdd_cannot_expand_a_case_beyond_its_reviewed_scope(self):
        rd = {"tdd": True, "scope": ["PC", "服务端"], "acceptance": [CASE["rule"]],
              "acceptanceScope": {CASE["rule"]: ["PC"]}}
        check = self.tools["life"]["dispatcher"]()["checks"]
        entry = {"case": "C1", "entry": "withdraw", "observe": "回读状态"}
        for scope in ("PC", [], ["PC", "PC"], ["手机"], ["PC", "服务端"]):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                check(dict(self.design, tdd=[dict(entry, scope=scope)]), rd)

    def test_tdd_uses_reviewed_cases_and_both_existing_decisions(self):
        self.start()
        self.params["tdd"] = True
        boundaries = [{"case": "C1", "entry": "can_withdraw", "observe": "返回是否允许撤回"}]
        self.design["tdd"] = boundaries
        self.plan_round(authorize=False)
        preview = self.permit("approve", "T1", "both", "--round", 1)
        self.assertEqual(len(preview["decisions"]), 2)
        self.assertIn("TDD", preview["decisions"][0])
        self.assertEqual(preview["selected"]["tdd"], boundaries)
        self.cmd("approve", "T1", "cases", "--round", 1)
        with self.assertRaisesRegex(ValueError, "人工决定"):
            self.dispatch("T1", "develop", request="early")
        self.cmd("approve", "T1", "start", "--round", 1)
        opened = self.dispatch("T1", "develop", request="ready")
        self.assertEqual(opened["tdd"], boundaries)
        self.assertEqual(opened["effect"], "create")

    def test_tdd_preview_round_trips_through_native_decisions(self):
        self.start()
        self.params["tdd"] = True
        self.design["tdd"] = [dict(case="C1", entry="can_withdraw", observe="回读撤回权限")]
        self.plan_round(authorize=False)
        args = ("approve", "T1", "both", "--round", 1)
        cases, start = self.cmd(*args, "--preview")["decisions"]
        one = ("approve", "T1", "cases", "--round", 1)
        self.assertEqual(self.cmd(*one, "--preview")["decisions"], [cases])
        native = run_path(str(SCRIPT.with_name("codex_host.py")))["require_decision"]
        self.host["require_decision"] = native
        def reply(text):
            self.events["main"] = [("t", dict(type="userMessage", id="u", clientId="native",
                                               content=[dict(type="text", text=text)]))]
        with patch.dict(native.__globals__, session=self.session, _main=lambda call, project: "main"):
            for altered in ("0", "01", "2", "-1", "先别"):
                reply(cases.replace("1 项", altered + " 项") + "\n" + start)
                self.reject(*args, message="明确同意")
            reply(cases)
            self.cmd(*one)
            self.reject(*args, message="明确同意")
            reply(cases + "\n" + start)
            self.cmd(*args)
            self.assertEqual(set(self.model()["tasks"][0]["rounds"][0]["approvals"]), {"cases", "start"})
            self.cmd("revise", "T1", "cases", "--round", 1)
            self.design["tdd"][0]["entry"] = "withdraw_v2"
            self.stage("design", self.design)
            self.stage("cases", PASS)
            self.reject(*one, message="明确同意")

    def test_tdd_missing_or_unrelated_boundary_never_advances_design(self):
        self.start()
        self.params["tdd"] = True
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        good = {"case": "C1", "entry": "can_withdraw", "observe": "允许撤回"}
        check = self.tools["life"]["dispatcher"]()["checks"]
        for wrong in [None, [], [dict(good, entry=" ")], [dict(good, observe="")],
                      [dict(good, case="C2")], [good, good], [dict(good, approved=True)]]:
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                check(dict(self.design, tdd=wrong), self.params | {"acceptance": self.target["acceptance"]})
        with self.assertRaisesRegex(ValueError, "TDD"):
            self.stage("design", self.design)
        self.assertNotIn("cases", self.model()["tasks"][0]["rounds"][0])

    def test_tdd_cannot_be_enabled_by_an_unreviewed_design_or_truthy_string(self):
        self.start()
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, tdd="true"), message="tdd")
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.design["tdd"] = [{"case": "C1", "entry": "can_withdraw", "observe": "允许撤回"}]
        with self.assertRaisesRegex(ValueError, "TDD"):
            self.stage("design", self.design)

    def test_tdd_revision_requires_new_review_and_only_renews_cases(self):
        self.start()
        self.params["tdd"] = True
        self.design["tdd"] = [{"case": "C1", "entry": "withdraw", "observe": "回读状态"}]
        self.plan_round()
        original = self.model()["tasks"][0]["rounds"][0]["approvals"]
        self.cmd("revise", "T1", "cases", "--round", 1)
        self.design["tdd"][0]["entry"] = "withdraw_v2"
        self.stage("design", self.design)
        self.reject("approve", "T1", "cases", "--round", 1, "--preview")
        self.stage("cases", PASS)
        with self.assertRaisesRegex(ValueError, "人工决定"):
            self.dispatch("T1", "develop", request="too-early")
        self.approved("approve", "T1", "cases", "--round", 1)
        current = self.model()["tasks"][0]["rounds"][0]["approvals"]
        self.assertNotEqual(original["cases"], current["cases"])
        self.assertEqual(original["start"], current["start"])
        self.stage("develop", {**self.code(), "tdd": self.design["tdd"]})
        self.stage("pre", self.defect("B1"))
        opened = self.dispatch("T1", "fix", request="fix", more=("--bug", "B1"))
        self.assertEqual(opened["tdd"], self.design["tdd"])
        self.assertEqual(opened["template"]["report"], {"tdd": self.design["tdd"]})
        self.assertEqual(opened["effect"], "create")

    def split_round(self, authorize=True, *, dependency=False):
        self.target["scope"] = ["PC", "服务端"]
        if self.card.exists():
            self.cmd("draft", "R17", "--revision", 1, data=self.target)
            self.stage("requirements", DUAL)
        else:
            self.start()
        if dependency:
            self.add("T0")
            self.plan_round("T0")
            self.deliver("T0")
            self.params = dict(self.params, dependencies=["T0"])
        self.params.update(scope=self.target["scope"], integration="required", files=["front.py", "back.py"])
        self.plan_round(authorize=authorize)

    def part_writer(self, opened, report=None):
        request = opened["request"]["id"]
        actor = "writer-" + request
        self.threads[actor] = dict(thread=actor, parent=opened["request"]["dispatcher"], status="active",
                                   role="lw-developer", isolation="fork_turns=none", created=self.creation(opened))
        if report:
            self.threads[actor].update(status="completed", answer={**opened["template"], "report": report})
        self.dispatch("T1", "develop", request=request, action="created", more=("--thread", actor))
        return self.threads[actor]

    def part_ack(self, request):
        report = self.threads["writer-" + request]["answer"]["report"]
        self.dispatch("T1", "develop", request=request, action="receipt", data=report)
        ack = self.dispatch("T1", "develop", request=request, action="ack")
        self.assertEqual(ack["effect"], "collected")
        return ack.get("summary")

    def part_summary(self, original, request="front"):
        self.events["writer-" + request] = [("summary", {"type": "agentMessage", "phase": "final_answer",
                                            "id": "summary", "text": json.dumps(original, ensure_ascii=False)})]
        result = self.dispatch("T1", "develop", request=request, action="summarize", data=original)
        self.assertEqual(result["effect"], "advance")
        return result

    def worktree_round(self):
        def git(path, *arguments):
            return subprocess.check_output(
                ["git", "-c", "user.name=LW tests", "-c", "user.email=lw@example.invalid",
                 "-c", "commit.gpgsign=false", "-c", "core.hooksPath=" + os.devnull, *arguments],
                cwd=path, text=True).strip()

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        workers = Path(temporary.name).resolve()
        git(self.root, "init", "-q", "-b", "integration")
        _, feature = self.source_fact("orders.py")
        self.target["features"] = [feature]
        git(self.root, "add", "orders.py")
        git(self.root, "commit", "-qm", "baseline")
        base = git(self.root, "rev-parse", "HEAD")
        parts = []
        for key in ("orders", "lists", "notify"):
            path = workers / key
            git(self.root, "worktree", "add", "-q", "-b", key, str(path))
            parts.append(dict(id=key, branch=key, scope=["PC"], files=[key + ".py"], worktree=str(path)))
        parts[-1]["after"] = ["orders"]
        self.params.update(files=[p["files"][0] for p in parts], baseline=[base])
        self.start_intent("--feature", feature + "@1", "--baseline", "pc@123")
        self.plan_round()
        initial = dict(parts=parts, lead="orders", part="orders", git=dict(branch="integration", base=base))

        def issue(key, data=None):
            return self.dispatch("T1", "develop", request=key, data=data or {"part": key})

        def submit(key, opened):
            path = workers / key
            name = key + ".py"
            content = "value = 1"
            (path / name).write_text(content)
            git(path, "add", name)
            git(path, "commit", "-qm", key)
            tip = git(path, "rev-parse", "HEAD")
            report = dict(candidate=tip, before="缺少", after="可用", methods="本地检查", interface="无变化",
                          data="本地数据", choices="沿用", files=[dict(source=name, sha256=sha(content))])
            self.part_writer(opened, report)
            reply = self.dispatch("T1", "develop", request=key, action="collect")
            self.assertEqual(reply["effect"], "collected")
            self.assertEqual(reply["merge"], dict(lead="orders", branch="integration", commit=tip))
            self.assertNotIn("summary", reply)
            return tip

        return workers, initial, git, issue, submit

    def test_worktrees_reject_invalid_assignments_and_unmerged_prerequisites(self):
        workers, initial, git, issue, submit = self.worktree_round()
        parts = initial["parts"]
        for changes in (dict(branch="lists"), dict(worktree=str(workers / "lists")),
                        dict(after=["notify"]), dict(after=["unknown"]), dict(files=["lists.py"])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                issue("orders", dict(initial, parts=[dict(parts[0], **changes), *parts[1:]]))
        with self.assertRaisesRegex(ValueError, "未登记"):
            issue("orders", dict(initial, parts=[dict(parts[0], worktree=str(workers / "absent")), *parts[1:]]))

        repo = self.tools["life"]["dispatcher"]()["worktrees"]()
        with self.assertRaisesRegex(ValueError, "分支"):
            issue("orders", dict(initial, git=dict(initial["git"], branch="unknown")))
        work = workers / "orders"
        (work / "orders.py").write_text("work in progress")
        with self.assertRaisesRegex(ValueError, "未核实"):
            issue("orders", initial)
        self.assertEqual(repo["check_writer"](self.root, initial, parts[0], retry=True), work)
        (work / "outside.py").write_text("other work")
        with self.assertRaisesRegex(ValueError, "未核实"):
            repo["check_writer"](self.root, initial, parts[0], retry=True)
        (work / "outside.py").unlink()
        git(work, "restore", "--", "orders.py")
        orders = issue("orders", initial)
        self.assertEqual(orders["launch"]["worktree"], str(workers / "orders"))
        with self.assertRaisesRegex(ValueError, "尚未交稿"):
            issue("notify")
        tip = submit("orders", orders)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["merge"]["commit"], tip)
        with self.assertRaises(ValueError):
            issue("notify")
        # Equal bytes from a different commit cannot replace the pinned proof.
        self.file("orders.py", "value = 1")
        git(self.root, "commit", "-qm", "copy without merging", "--", "orders.py")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        git(self.root, "merge", "--no-ff", "-qm", "merge orders", tip)
        with self.assertRaisesRegex(ValueError, "worktree"):
            issue("notify")
        git(workers / "notify", "merge", "--ff-only", "-q", git(self.root, "rev-parse", "HEAD"))
        self.assertEqual(issue("notify")["launch"]["worktree"], str(workers / "notify"))

    def test_worktrees_unlock_only_merged_slices_then_verify_exact_integration(self):
        workers, initial, git, issue, submit = self.worktree_round()
        orders = issue("orders", initial)
        lists = issue("lists")
        tip = submit("orders", orders)
        git(self.root, "merge", "--no-ff", "-qm", "merge orders", tip)
        git(workers / "notify", "merge", "--ff-only", "-q", git(self.root, "rev-parse", "HEAD"))
        notify = issue("notify")
        remaining = [submit("lists", lists), submit("notify", notify)]

        def inspect():
            return self.dispatch("T1", "develop", request="orders", action="inspect")

        gate = self.cmd("resume", "T1")["gate"]
        self.assertEqual(gate["merge"]["commit"], remaining[0])
        self.assertIn("合入", gate["next"])
        with self.assertRaisesRegex(ValueError, "尚未合入"):
            self.dispatch("T1", "develop", request="orders", action="summarize", data={})
        for commit in remaining:
            pending = inspect()
            self.assertEqual(pending["merge"]["commit"], commit)
            self.assertNotIn("summary", pending)
            git(self.root, "merge", "--no-ff", "-qm", "merge next", commit)
        integrated = inspect()
        self.assertNotIn("merge", integrated)
        gate = self.cmd("resume", "T1")["gate"]
        self.assertNotIn("merge", gate)
        self.assertIn("汇总", gate["next"])
        summary = integrated["summary"]
        self.assertEqual(summary["summary"]["commit"], git(self.root, "rev-parse", "HEAD"))
        self.assertEqual(len(summary["summary"]["parts"]), 3)
        git(self.root, "commit", "-qm", "different integration", "--allow-empty")
        with self.assertRaisesRegex(ValueError, "汇总"):
            self.part_summary(summary, "orders")
        self.part_summary(inspect()["summary"], "orders")
        for part in initial["parts"]:
            git(self.root, "worktree", "remove", part["worktree"])
        self.stage("pre", self.defect("B1"))

        def repair():
            result = self.code("orders", "fixed")
            result["files"].extend(dict(source=k + ".py", sha256=sha("value = 1")) for k in ("lists", "notify"))
            git(self.root, "commit", "-qm", "fix B1", "--", "orders.py")
            return {**result, "candidate": git(self.root, "rev-parse", "HEAD"), "rootCause": "状态错误", "fixedAt": AT}

        opened = self.stage("fix", repair, more=("--bug", "B1"))
        self.assertEqual(opened["integrationBranch"], "integration")
        git(self.root, "switch", "-qc", "other")
        with self.assertRaisesRegex(ValueError, "分支"):
            self.dispatch("T1", "pre", request="wrong-branch")
        git(self.root, "switch", "-q", "integration")
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "同店撤回", "retested": ["B1"]})
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_split_is_a_complete_frozen_partition_of_the_authorized_files_and_scope(self):
        self.split_round(authorize=False)
        command = ("dispatch", "T1", "develop", "--round", 1, "--action", "open", "--request")
        start = {**SPLIT, "part": "front"}
        self.reject(*command, "front", data=start, message="人工决定")
        self.approved("approve", "T1", "both", "--round", 1)
        front, back = SPLIT["parts"]
        for bad in ({"parts": [front]}, {"parts": [front, front]}, {"lead": "other"}, {"part": "other"},
                    {"parts": [front, dict(back, files=["front.py"])]}, {"parts": [front, dict(back, files=[])]},
                    {"parts": [front, dict(back, scope=["PC"])]}, {"parts": [front, dict(back, files=["x.py"])]}):
            self.reject(*command, "front", data={**start, **bad})
        self.assertEqual(self.cmd(*command, "front", "--preview", data=start)["selected"]["effect"], "preview")
        self.assertNotIn("split", self.model()["tasks"][0]["rounds"][0])
        first = self.cmd(*command, "front", data=start)
        self.reject(*command, "single", message="单人")
        self.reject(*command, "front", data={"part": "back"})
        self.reject(*command, "more", data={**start, "lead": "back"})
        other_files = [dict(front, files=back["files"]), dict(back, files=front["files"])]
        self.reject(*command, "more", data={**start, "parts": other_files})
        duplicate = self.cmd(*command, "duplicate", data={**start, "parts": [back, front]})
        self.assertEqual((duplicate["effect"], duplicate["request"]["id"]), ("lookup", "front"))
        second = self.cmd(*command, "back", data={"part": "back"})
        self.assertNotEqual(first["template"]["version"], second["template"]["version"])
        self.assertEqual(first["split"], second["split"])
        report = self.code("front")
        self.part_writer(first, report)
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "back", "--action", "created",
                    "--thread", "writer-front")
        receipt = ("dispatch", "T1", "develop", "--round", 1, "--request", "front", "--action", "receipt")
        for files in ([], self.code("back")["files"], [*report["files"], *self.code("back")["files"]]):
            self.reject(*receipt, data={**report, "files": files})
        self.reject(*receipt, data={**report, "candidate": "other"})
        self.assertIsNone(self.part_ack("front"))
        self.assertNotIn("candidate", self.model()["tasks"][0]["rounds"][0])
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "front", "--action", "summarize",
                    data={}, message="未收齐")
        self.reject("dispatch", "T1", "pre", "--round", 1, "--request", "early", "--action", "open")

    def test_split_lead_first_aggregates_only_its_verified_peers_and_owns_review_after_fix(self):
        self.use_prefix(LifecycleTest.split_round)
        first = self.dispatch("T1", "develop", request="front", data={**SPLIT, "part": "front"})
        second = self.dispatch("T1", "develop", request="back", data={"part": "back"})
        front = {**self.code("front", "web-1"), "interface": "status"}
        back = {**self.code("back", "api-1"), "interface": "state"}
        self.part_writer(first, front)
        self.part_writer(second, back)
        self.assertIsNone(self.part_ack("front"))
        original = self.part_ack("back")
        self.assertEqual(original, self.dispatch("T1", "develop", request="front", action="inspect")["summary"])
        self.assertNotIn("candidate", self.model()["tasks"][0]["rounds"][0])
        summarize = ("dispatch", "T1", "develop", "--round", 1, "--action", "summarize", "--request")
        self.reject(*summarize, "back", data=original, message="指定汇总人")
        self.reject(*summarize, "front", data=original, message="回执失效")
        for name in ("candidate", "request", "version", "receiptSha256", "interface"):
            forged = deepcopy(original)
            forged["summary"]["parts"][0][name] = "other"
            self.reject(*summarize, "front", data=forged, message="核对双方版本")
        self.file("front.py", "drift")
        self.reject(*summarize, "front", data=original, message="front.py")
        self.code("front", "web-1")
        result = self.part_summary(original)
        replay = self.cmd(*summarize, "front", data=original)
        self.assertEqual((replay["effect"], replay["projectRevision"]), ("ignore", result["projectRevision"]))
        candidate = self.model()["tasks"][0]["rounds"][0]["candidate"]
        self.assertEqual(candidate["files"], back["files"] + front["files"])
        for name in ("state", "status"):
            self.assertIn(name, candidate["interface"])
        pre = ("dispatch", "T1", "pre", "--round", 1, "--action", "open", "--request", "early",
               "--owner-role", "lw-developer", "--owner")
        self.reject(*pre, "writer-back", message="发起人")
        for actor in ("front", "back"):
            answer = self.threads["writer-" + actor].pop("answer")
            self.reject(*pre, "writer-front", message="回执失效")
            self.threads["writer-" + actor]["answer"] = answer
        evidence = self.events.pop("writer-front")
        self.reject(*pre, "writer-front", message="回执失效")
        self.events["writer-front"] = evidence
        self.stage("pre", {**self.defect("B1"), "issues": ["status 与 state 不一致"]})
        self.reject("dispatch", "T1", "integration", "--round", 1, "--request", "blocked", "--action", "open")

        def fix():
            result = self.code("front", "web-2")
            return {**result, "interface": "state", "files": result["files"] + back["files"],
                    "rootCause": "前端字段错误", "fixedAt": AT}

        self.stage("fix", fix, more=("--bug", "B1"))
        self.assertEqual(self.cmd(*summarize, "front", data=original)["effect"], "ignore")
        self.stage("pre", PASS)
        self.stage("integration", self.observations())
        self.stage("post", PASS)
        self.stage("test", {**self.observations(), "regression": "跨店", "retested": ["B1"]})
        task = self.model()["tasks"][0]
        self.assertEqual([r["owner"] for r in task["dispatches"].values() if r["stage"] == "pre"],
                         ["writer-front", "writer-front"])
        self.assertEqual(task["rounds"][0]["delivery"]["candidate"], "web-2")
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 1)

    def split_failure(self, dependency=False):
        if dependency:
            self.split_round(dependency=True)
        else:
            self.use_prefix(LifecycleTest.split_round)
        for part in ("back", "front"):
            opened = self.dispatch("T1", "develop", request=part, data={**SPLIT, "part": part})
            self.part_writer(opened, self.code(part, part))
            original = self.part_ack(part)
        self.part_summary(original)
        self.stage("pre", self.split_defects())

    def split_defects(self):
        failed = self.defect("B1")
        failed["bugs"].append(dict(self.defect("B2")["bugs"][0], scope="服务端"))
        failed["issues"].append("遗漏 B2")
        return failed

    def split_fix(self, value="fixed"):
        front, back = (self.code(part, value) for part in ("front", "back"))
        return {**front, "files": front["files"] + back["files"], "rootCause": "统一接口", "fixedAt": datetime.now(timezone.utc).isoformat()}

    def reject_split_alias(self, *args, data=None):
        front, back = self.root / "front.py", self.root / "back.py"
        self.assertEqual(front.read_bytes(), back.read_bytes())
        back.unlink()
        os.link(front, back)
        self.reject(*args, data=data, message="同一文件")
        back.unlink()
        back.write_bytes(front.read_bytes())

    def test_split_repair_compares_the_combined_original_for_repeated_failures(self):
        self.use_prefix(LifecycleTest.split_failure)
        flags = ("--bug", "B1", "--bug", "B2")
        self.stage("fix", self.split_fix, more=flags)
        self.stage("pre", self.split_defects())

        def original():
            front, back = (self.code(part, part) for part in ("front", "back"))
            return {**front, "files": back["files"] + front["files"], "rootCause": "接口回退", "fixedAt": AT}

        self.stage("fix", original, more=flags)
        self.stage("pre", self.split_defects())
        self.reject("dispatch", "T1", "fix", "--round", 1, "--action", "open", "--request", "cycle",
                    *flags, message="同一候选")

    def test_split_repair_limits_writes_through_interruption_and_takeover(self):
        self.use_prefix(LifecycleTest.split_failure)
        opened = self.create("T1", "fix", {}, more=("--bug", "B1"))
        old = opened["request"]
        self.assertEqual(old["batch"]["files"], ["front.py"])
        self.assertEqual(old["batch"]["candidateFiles"], ["back.py", "front.py"])
        original = self.model()["tasks"][0]["rounds"][0]["candidate"]["files"]
        back = self.code("back", "unauthorized")
        wrong = dict(back, rootCause="应改前端", files=[original[1], *back["files"]],
                     fixedAt=datetime.now(timezone.utc).isoformat())
        writer = self.threads["t" + str(self.n)]
        writer["answer"]["report"] = wrong
        cmd = ("dispatch", "T1", "fix", "--round", 1, "--request", old["id"], "--action")
        self.reject(*cmd, "receipt", data=wrong, message="对应端")
        writer["status"] = "failed"
        progress = dict(task="T1", request=old["id"], version=old["version"], detail="改入口", remaining="补读回")
        self.file("progress.json", json.dumps(dict(progress, files=wrong["files"])))
        self.reject(*cmd, "stopped", "--progress", "progress.json", message="对应端")
        self.code("back", "back")
        front = self.code("front", "partial")
        self.file("progress.json", json.dumps(dict(progress, files=[*front["files"], original[0]])))
        self.cmd(*cmd, "stopped", "--progress", "progress.json")
        retry = self.dispatch("T1", "fix", request="next", action="retry", more=("--previous", old["id"]))
        self.assertEqual(retry["request"]["batch"], old["batch"])
        actor = self.threads["resume"] = dict(thread="resume", parent="main", role="lw-bugfix", status="completed",
                                              isolation="fork_turns=none", created=self.creation(retry))
        self.dispatch("T1", "fix", action="created", request="next", more=("--thread", "resume"))
        changed = self.split_fix()
        actor["answer"] = {**retry["template"], "report": changed}
        next_cmd = ("dispatch", "T1", "fix", "--round", 1, "--request", "next", "--action")
        self.reject(*next_cmd, "receipt", data=changed, message="对应端")
        self.code("back", "back")
        changed["files"][-1] = original[0]
        changed["fixedAt"] = wrong["fixedAt"]
        self.reject(*next_cmd, "receipt", data=changed, message="修复时间")
        changed["fixedAt"] = datetime.now(timezone.utc).isoformat()
        self.assertEqual(self.cmd(*next_cmd, "receipt", data=changed)["effect"], "relay")
        self.assertEqual(self.cmd(*next_cmd, "ack")["effect"], "advance")
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 1)

    def test_split_repair_requires_distinct_files_through_receipt_ack_and_review(self):
        self.use_prefix(LifecycleTest.split_failure)
        self.check_split_repair("writer-front")

    def split_conflict(self):
        conflict = deepcopy(DUAL)
        conflict["logic"].update(verdict="fail", issues=["缺少越权处理"])
        self.stage("requirements", conflict, "R17")

    def test_split_repair_after_original_is_resubmitted_keeps_files_and_new_author(self):
        self.use_prefix(LifecycleTest.split_failure)
        self.split_conflict()
        self.round = 2
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "限本店待审"})
        self.stage("requirements", DUAL)
        self.plan_round()
        self.stage("develop", self.model()["tasks"][0]["rounds"][0]["candidate"])
        author = "t" + str(self.n)
        self.stage("pre", self.split_defects())
        self.check_split_repair(author)

    def check_split_repair(self, author):
        opened = self.create("T1", "fix", self.split_fix, more=("--bug", "B1", "--bug", "B2"))
        self.assertEqual(opened["request"]["batch"]["files"], ["back.py", "front.py"])
        report = self.threads["t" + str(self.n)]["answer"]["report"]
        command = ("dispatch", "T1", "fix", "--round", self.round, "--request", opened["request"]["id"], "--action")
        pre = ("dispatch", "T1", "pre", "--round", self.round, "--request", "again", "--action", "open",
               "--owner", author, "--owner-role", "lw-developer")
        for args, data, effect in (((*command, "receipt"), report, "relay"), ((*command, "ack"), None, "advance"),
                                   (pre, None, "create")):
            self.reject_split_alias(*args, data=data)
            self.assertEqual(self.cmd(*args, data=data)["effect"], effect)
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 1)

    def test_split_repair_after_corrected_rule(self):
        self.check_split_takeover(dependency=False)

    def test_split_repair_after_changed_prerequisite(self):
        self.check_split_takeover(dependency=True)

        # T2 supersedes the prerequisite's file, leaving T1's repaired parts untouched.
        self.round = 1
        self.add("T2")
        del self.params["dependencies"]
        self.params["files"] = ["T0.py"]
        history = self.reopen_deferred()
        self.plan_round("T2")
        self.deliver("T2", candidate=self.code("T0", "3"))
        review = ("dispatch", "R17", "archive-requirement", "--action", "open", "--request", "later", "--round")
        self.reject_split_alias(*review, 2)
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 2)

        # A later writer replaces only one split path, with the same bytes as its peer.
        self.approved("open", "--key", "T3", "--title", "补前端", "--source", "spec.md", "--requirement", "R17@2")
        self.cmd("draft", "R17", "--revision", 2, data={**self.target, "detail": "补前端"})
        self.round = 1
        self.stage("requirements", DUAL, "T3")
        self.params["files"] = ["front.py"]
        self.plan_round("T3")
        self.deliver("T3", candidate=self.code("front", "fixed"))
        self.reject_split_alias(*review, 1)
        self.stage("archive-requirement", DUAL, "R17")
        self.reject_split_alias("archive", "R17", "requirement", "--revision", 3, "--preview")
        self.assertEqual(self.model()["tasks"][:2], history["tasks"][:2])
        self.assertEqual(self.model()["requirements"][0]["versions"][0], history["requirements"][0]["versions"][0])

    def test_cancelled_takeover_can_cross_a_rule_correction(self):
        self.check_stopped_takeover(dependency=False)

    def test_uncreated_takeover_can_cross_a_changed_prerequisite(self):
        self.check_stopped_takeover(dependency=True)

    def check_stopped_takeover(self, dependency):
        request, new, original = self.split_takeover(dependency, no_start=True)
        self.assertEqual(new["request"]["replaces"], "missed")
        self.assertEqual(new["request"]["progressSource"]["source"], "progress.json")
        self.finish_split_takeover(request, new, original, "resume")
        self.file("recovery.json", "替换恢复依据")
        self.assertNotEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def split_takeover(self, dependency, *, no_start=False):
        parent = self.params
        if dependency:
            self.split_failure(dependency)
        else:
            self.use_prefix(LifecycleTest.split_failure)
        old = self.create("T1", "fix", {}, more=("--bug", "B1", "--bug", "B2"))["request"]
        self.threads["t" + str(self.n)]["status"] = "failed"
        partial = self.split_fix("partial")
        if not dependency and not no_start:
            self.split_conflict()
        self.file("progress.json", json.dumps(dict(task="T1", request=old["id"], version=old["version"],
                  files=partial["files"], detail="已改入口", remaining="补读回")))
        stop = ("dispatch", "T1", "fix", "--round", 1, "--request", old["id"], "--action", "stopped",
                "--progress", "progress.json")
        self.reject_split_alias(*stop)
        self.cmd(*stop)
        if no_start:
            opened = self.dispatch("T1", "fix", request="missed", action="retry", more=("--previous", old["id"]))
            if dependency:
                event = dict(type="collabAgentToolCall", tool="spawnAgent", id="missed", senderThreadId="main",
                             prompt=opened["marker"], status="failed", receiverThreadIds=[], agentsStates={})
                self.events.setdefault("main", []).append(("spawn-missed", event))
                self.dispatch("T1", "fix", request="missed", action="uncreated")
            else:
                self.threads["inactive"] = dict(thread="inactive", parent="main", role="lw-bugfix", status="cancelled",
                                                isolation="fork_turns=none", created=self.creation(opened))
                self.dispatch("T1", "fix", request="missed", action="stopped", more=("--thread", "inactive"))
                self.split_conflict()
                with patch.dict(self.threads["inactive"], status="active"):
                    self.reject("draft", "R17", "--revision", 1, data={**self.target, "detail": "限本店待审"})
        original = self.model()["tasks"][0]["rounds"][0]
        self.round = 2
        if dependency:
            child, self.params = self.params, parent
            self.plan_round("T0")
            self.deliver("T0")
            self.params = child
        else:
            self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "限本店待审"})
            self.stage("requirements", DUAL)
        self.plan_round()
        request = ("dispatch", "T1", "fix", "--round", 2, "--request", "takeover", "--action")
        retry = (*request, "retry", "--previous", old["id"])
        if no_start:
            self.assertIn("retry --previous missed", self.cmd("resume", "T1")["gate"]["next"])
            self.reject(*retry)
            retry = (*request, "retry", "--previous", "missed", "--progress", "recovery.json")
            self.file("recovery.json", json.dumps(dict(task="T1", request="missed", version=old["version"],
                                                       detail="核对宿主恢复")))
            with patch.dict(self.auth, clear=True):
                self.reject(*retry)
        self.reject_split_alias(*retry)
        new = self.cmd(*retry)
        self.assertEqual(new["request"]["batch"], old["batch"])
        self.threads["resume"] = dict(thread="resume", role="lw-bugfix", parent="main", isolation="fork_turns=none",
                                      created=self.creation(new), status="completed")
        self.cmd(*request, "created", "--thread", "resume")
        return request, new, original

    def test_split_repair_stopped_again_keeps_current_progress_through_two_rule_changes(self):
        request, new, original = self.split_takeover(dependency=False)
        self.threads["resume"]["status"] = "failed"
        latest = self.split_fix("second")
        self.file("latest.json", json.dumps(dict(task="T1", request="takeover", version=new["template"]["version"],
                  files=latest["files"], detail="补读回", remaining="未实测")))
        stop = (*request, "stopped", "--progress", "latest.json")
        self.reject_split_alias(*stop)
        self.assertEqual(self.cmd(*stop)["request"]["written"]["source"], "latest.json")
        result = self.cmd("resume", "T1")
        self.assertIn("已核实最新进展", result["gate"]["reason"])
        self.assertIn("retry --previous takeover", result["gate"]["next"])
        self.assertEqual(result["task"]["rounds"][0], original)
        self.assertEqual(len(result["task"]["batches"]), 1)
        self.assertEqual(result["status"]["used"], 1)
        third = ("dispatch", "T1", "fix", "--round", 2, "--request", "third", "--action")
        retry = (*third, "retry", "--previous", "takeover")
        self.reject_split_alias(*retry)
        self.reject(*retry, "--progress", "progress.json")
        resumed = self.cmd(*retry)
        self.assertEqual(resumed["request"]["batch"], new["request"]["batch"])
        self.threads["third"] = dict(thread="third", parent="main", role="lw-bugfix", status="failed",
                                     isolation="fork_turns=none", created=self.creation(resumed))
        self.cmd(*third, "created", "--thread", "third")
        self.split_conflict()
        self.file("third.json", json.dumps(dict(task="T1", request="third", version=new["template"]["version"],
                  files=self.split_fix("third")["files"], detail="前后端读回", remaining="补齐拒绝处理")))
        self.cmd(*third, "stopped", "--progress", "third.json")
        self.reject(*third[:6], "unapproved", "--action", "retry", "--previous", "third", message="业务规则")
        self.cmd("draft", "R17", "--revision", 2, data={**self.target, "detail": "仅本人、本店待审"})
        self.round = 3
        self.stage("requirements", DUAL)
        self.plan_round(authorize=False)
        current = self.model()["tasks"][0]["rounds"][-1]
        self.assertEqual(current["priorFix"], {"round": 2, "request": "third"})
        last = ("dispatch", "T1", "fix", "--round", 3, "--request", "last", "--action")
        retry = (*last, "retry", "--previous", "third")
        self.reject(*retry, message="人工决定")
        self.approved("approve", "T1", "both", "--round", 3)
        self.reject(*last, "retry", "--previous", "takeover")
        self.reject(*last, "retry", "--previous", result["task"]["batches"][0]["request"])
        final = self.cmd(*retry)
        self.assertEqual(final["request"]["batch"], new["request"]["batch"])
        self.threads["last"] = dict(thread="last", parent="main", role="lw-bugfix", status="completed",
                                    isolation="fork_turns=none", created=self.creation(final))
        self.cmd(*last, "created", "--thread", "last")
        self.finish_split_takeover(last, final, original, "last")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 3)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def check_split_takeover(self, dependency):
        request, new, original = self.split_takeover(dependency)
        self.finish_split_takeover(request, new, original, "resume")

    def finish_split_takeover(self, request, new, original, thread):
        fixed = self.split_fix()
        self.threads[thread]["answer"] = {**new["template"], "report": fixed}
        for action, data, effect in (("receipt", fixed, "relay"), ("ack", None, "advance")):
            self.reject_split_alias(*request, action, data=data)
            self.assertEqual(self.cmd(*request, action, data=data)["effect"], effect)
        pre = ("dispatch", "T1", "pre", "--round", self.round, "--request", "again", "--action", "open")
        owner = ("--owner-role", "lw-developer", "--owner", "writer-front")
        self.reject_split_alias(*pre, *owner)
        self.reject(*pre, *owner[:-1], "writer-back", message="发起人")
        with patch.dict(self.events, {"writer-front": []}):
            self.reject(*pre, *owner, message="回执失效")
        progress = (self.root / "progress.json").read_text()
        self.file("progress.json", progress + " ")
        self.reject(*pre, *owner, message="原件已变化")
        self.file("progress.json", progress)
        self.stage("pre", PASS, more=owner)
        self.stage("integration", self.observations())
        self.stage("post", PASS)
        test = self.create("T1", "test", {**self.observations(), "regression": "跨店", "retested": ["B1", "B2"]})
        self.dispatch("T1", "test", action="receipt", data=self.threads["t" + str(self.n)]["answer"]["report"])
        ack = ("dispatch", "T1", "test", "--round", self.round, "--request", test["request"]["id"], "--action", "ack")
        self.reject_split_alias(*ack)
        self.assertEqual(self.cmd(*ack)["effect"], "advance")
        task = self.model()["tasks"][0]
        self.assertEqual(task["rounds"][0], original)
        self.assertEqual(task["rounds"][-1]["delivery"]["candidate"], "fixed")
        self.assertEqual([b["resumedBy"] for b in task["batches"]], [new["request"]["id"]])
        resumed = self.cmd("resume", "T1")
        self.assertEqual((resumed["gate"]["status"], resumed["status"]["used"]), ("verified", 1))

    def test_split_interruption_preserves_other_original_and_late_lead_cannot_resume(self):
        self.use_prefix(LifecycleTest.split_round)
        peer = self.dispatch("T1", "develop", request="back", data={**SPLIT, "part": "back"})
        lead = self.dispatch("T1", "develop", request="front", data={"part": "front"})
        self.part_writer(peer, self.code("back", "api-1"))
        actor = self.part_writer(lead)
        self.assertIsNone(self.part_ack("back"))
        partial = self.code("front", "partial")
        stop = ("dispatch", "T1", "develop", "--round", 1, "--request", "front", "--action", "stopped")
        retry = ("dispatch", "T1", "develop", "--round", 1, "--request", "again", "--action", "retry",
                 "--previous", "front", "--progress", "progress.json")
        self.assertEqual(self.dispatch("T1", "develop", request="front", action="unknown")["effect"], "lookup")
        self.reject(*stop, message="终态不明")
        self.reject(*retry, message="终结")
        actor["status"] = "cancelled"
        actor["answer"] = {**lead["template"], "report": partial}
        self.reject(*stop, message="已有匹配")
        actor["answer"]["version"] = peer["template"]["version"]
        stopped = self.cmd(*stop)
        self.assertEqual(set(stopped["request"]["written"]["files"]), {"front.py"})
        self.assertIn("retry", self.cmd("resume", "T1")["gate"]["next"])
        progress = {"task": "T1", "request": "front", "version": lead["template"]["version"],
                    "files": partial["files"], "detail": "已补列表", "remaining": "尚缺读回"}
        for e in (dict(request="back"), dict(version=peer["template"]["version"]), dict(files=[]),
                  dict(files=[*partial["files"], self.doc]), dict(remaining="")):
            self.file("progress.json", json.dumps({**progress, **e}))
            self.reject(*retry)
        self.file("progress.json", json.dumps(progress))
        self.reject(*retry, data={"part": "back"}, message="沿用原分工")
        self.file("front.py", "drift")
        self.reject(*retry, message="front.py")
        self.code("front", "partial")
        decisions, self.auth = self.auth, {}
        self.reject(*retry, message="决定")
        self.auth = decisions
        self.host["main_thread"] = lambda p: "next-main"
        self.reject(*retry, message="主会话决定")
        self.auth.clear()
        self.approved("approve", "T1", "both", "--round", 1)
        continued = self.cmd(*retry)
        self.assertEqual(continued["effect"], "create")
        self.assertEqual(continued["request"]["version"], lead["template"]["version"])
        self.assertEqual(self.cmd(*retry)["effect"], "lookup")
        final = self.code("front", "web-2")
        self.part_writer(continued, final)
        self.events["writer-front"] = [("late", {"type": "agentMessage", "phase": "final_answer", "id": "late",
                                        "text": json.dumps({**lead["template"], "report": final})})]
        late = self.dispatch("T1", "develop", request="front", action="receipt", data=final)
        self.assertEqual(late["effect"], "ignore")
        original = self.part_ack("again")
        self.assertEqual([p["request"] for p in original["summary"]["parts"]], ["back", "again"])
        self.part_summary(original, request="again")
        self.stage("pre", PASS)
        self.stage("integration", self.observations())
        self.stage("post", PASS)
        self.stage("test", {**self.observations(), "milestones": [
            dict(kind="deployment", environment="隔离发布", actual="已部署 v1", verdict="pass")]})
        resumed = self.cmd("resume", "T1")
        self.assertEqual(resumed["gate"]["deployment"], "已通过")
        self.assertEqual(resumed["status"]["used"], 0)
        self.assertEqual(resumed["task"]["rounds"][0]["summary"]["receipt"]["thread"], "writer-again")

    def test_split_retry_without_executor_protects_original_files_on_revise_and_prepare(self):
        for part in ("front", "back"):
            for state in ("uncreated", "unloaded"):
                with self.subTest(part=part, state=state):
                    case = LifecycleTest()
                    try:
                        case.setUp()
                        case.check_split_retry_without_writer(part, state)
                    finally:
                        case.doCleanups()

    def check_split_retry_without_writer(self, part, state):
        self.use_prefix(LifecycleTest.split_round)
        peer = "back" if part == "front" else "front"
        other = self.dispatch("T1", "develop", request=peer, data={**SPLIT, "part": peer})
        self.part_writer(other, self.code(peer, "done"))
        self.assertIsNone(self.part_ack(peer))
        original = self.model()["tasks"][0]["dispatches"][peer]
        opened = self.dispatch("T1", "develop", request=part, data={"part": part})
        actor = self.part_writer(opened)
        partial = self.code(part, "partial")
        actor["status"] = "failed"
        self.dispatch("T1", "develop", request=part, action="stopped")
        self.file("progress.json", json.dumps(dict(task="T1", request=part, version=opened["template"]["version"],
                  files=partial["files"], detail="已改接口", remaining="待核对回读")))
        retry = ("dispatch", "T1", "develop", "--round", 1, "--action", "retry", "--previous", part,
                 "--progress", "progress.json", "--request", "again")
        child = self.cmd(*retry)
        self.assertEqual(child["effect"], "create")
        if state == "uncreated":
            event = dict(type="collabAgentToolCall", tool="spawnAgent", id="none", senderThreadId="main",
                         prompt=child["marker"], status="failed", receiverThreadIds=[], agentsStates={})
            self.events["main"] = [("spawn-again", event)]
            self.dispatch("T1", "develop", request="again", action="uncreated")
        else:
            self.threads["aborted"] = dict(thread="aborted", parent="main", status="failed", role="lw-developer",
                                           isolation="fork_turns=none", created=self.creation(child))
            self.dispatch("T1", "develop", request="again", action="stopped", more=("--thread", "aborted"))
        before = self.snapshot()
        self.assertEqual(self.cmd(*retry)["effect"], "blocked")
        self.assertEqual(self.snapshot(), before)
        page = self.card / "handbook.html"
        prior = self.tools["view"]()["render"](self.model(), legacy="lw05").encode()
        self.assertNotEqual(page.read_bytes(), prior)
        page.write_bytes(prior)
        gate = self.cmd("resume", "T1")["gate"]
        self.assertEqual(gate["status"], "paused")
        self.assertIn("未启动的续单 again", gate["next"])
        self.code(part, "drift")
        prepare = ("prepare", "T1", "--round", 2)
        revise = ("revise", "T1", "plan", "--round", 1)
        self.reject(*prepare, data=self.params, message="已变化")
        self.reject(*revise, message="已变化")
        self.code(part, "partial")
        if state == "uncreated":
            self.assertEqual(self.cmd(*prepare, data=self.params)["round"], 2)
        else:
            self.assertEqual(self.cmd(*revise)["generation"], 2)
        task = self.model()["tasks"][0]
        self.assertEqual(task["dispatches"][peer], original)
        self.assertEqual([r["id"] for r in task["dispatches"].values() if r.get("previous") == part], ["again"])
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 0)

    def test_split_protects_every_stopped_part_and_single_developer_is_unchanged(self):
        self.use_prefix(LifecycleTest.split_round)
        for part in ("front", "back"):
            opened = self.dispatch("T1", "develop", request=part, data={**SPLIT, "part": part})
            actor = self.part_writer(opened)
            self.code(part, "partial")
            actor["status"] = "failed"
            self.dispatch("T1", "develop", request=part, action="stopped")
        for part in ("front", "back"):
            self.code(part, "drift")
            self.reject("prepare", "T1", "--round", 2, data=self.params, message="已变化")
            self.code(part, "partial")
        self.round = 2
        self.plan_round()
        self.create("T1", "develop", self.code("front"))
        self.reject("dispatch", "T1", "develop", "--round", 2, "--request", "other", "--action", "open",
                    data={**SPLIT, "part": "front"}, message="单人")
        report = self.threads["t" + str(self.n)]["answer"]["report"]
        self.dispatch("T1", "develop", action="receipt", data=report)
        self.assertEqual(self.dispatch("T1", "develop", action="ack")["effect"], "advance")
        self.stage("pre", PASS)
        self.stage("integration", self.observations())
        self.stage("post", PASS)
        self.stage("test", self.observations())
        self.assertNotIn("split", self.model()["tasks"][0]["rounds"][1])

    def test_assignment_candidates_no_write_without_real_decision(self):
        args = ("open", "--title", "申请", "--source", "文档")
        first = self.cmd(*args, "--preview")
        self.assertFalse((self.root / ".requirements").exists())
        self.reject(*args, message="本人决定")
        self.assertFalse((self.root / ".requirements").exists())
        self.register()
        self.register("R18")
        selected = (*args, "--requirement", "R17@0")
        self.assertNotEqual(first["decisions"], self.permit(*selected)["decisions"])
        self.reject(*args, "--requirement", "R18@0", message="本人决定")
        self.assertEqual(self.cmd(*selected), self.cmd(*selected))
        self.assertEqual([t["requirement"] for t in self.model()["tasks"]], ["R17"])
        self.approved(*args, "--new-requirement", "补件")
        self.approved(*args)
        self.assertEqual(len(self.model()["requirements"]), 3)
        self.assertIsNone(self.model()["tasks"][-1]["requirement"])

    def test_two_rounds_and_separate_archives(self):
        self.use_prefix(LifecycleTest.start)
        for self.round in (1, 2):
            self.plan_round()
            self.deliver()
        self.assertEqual(self.model()["requirements"][0]["versions"], [])
        args = ("archive", "T1", "task", "--round", 2)
        self.permit(*args)
        self.reject("archive", "T1", "task", "--round", 1)
        original = self.cmd(*args)
        self.assertEqual(self.cmd(*args), original)
        self.assertEqual(self.model()["requirements"][0]["versions"], [])
        self.assertEqual(self.cmd("resume", "T1")["status"]["status"], "archived")
        self.reject("archive", "R17", "requirement", "--revision", 1)
        self.stage("archive-requirement", DUAL)
        whole = ("archive", "R17", "requirement", "--revision", 1)
        self.reject(*whole, message="本人决定")
        accepted = self.approved(*whole)
        self.assertEqual(self.cmd(*whole), accepted)
        self.assertEqual(len(self.model()["requirements"][0]["versions"]), 1)
        self.assertEqual(len(self.model()["tasks"][0]["rounds"]), 2)
        self.cmd("check")

    def test_separate_design_reviews_and_conditional_authorization(self):
        self.use_prefix(LifecycleTest.start)
        command = ("archive", "R17", "prd", "--revision", 1)
        self.reject(*command)
        self.stage("archive-prd", DUAL)
        self.stage("archive-ui", DUAL)
        self.approved(*command)
        self.reject("archive", "R17", "ui", "--revision", 1, message="本人决定")
        self.assertEqual(self.model()["requirements"][0]["versions"], [])
        self.plan_round()
        command = ("archive", "T1", "task", "--round", 1, "--when-passed")
        preview = self.permit(*command)
        self.assertEqual(len(preview["decisions"]), 1)
        self.reject(*command)
        self.deliver()
        line = preview["decisions"][0]
        proof = self.auth.pop(line)
        self.reject(*command, message="本人决定")
        self.auth[line] = proof
        self.cmd(*command)
        self.assertEqual([r["action"] for r in self.model()["receipts"] if r["action"] in ("prd", "ui", "task")],
                         ["prd", "task"])

    def test_changed_basis_stale_independent_review_and_scope(self):
        self.start(req=None)
        self.plan_round(authorize=False)
        approval = ("approve", "T1", "both", "--round", 1)
        prompts = self.permit(*approval)["decisions"]
        saved = self.auth.pop(prompts[1])
        self.reject(*approval, message="本人决定")
        self.approved("approve", "T1", "cases", "--round", 1)
        with self.assertRaisesRegex(ValueError, "尚缺人工"):
            self.dispatch("T1", "develop", request="out")
        self.auth[prompts[1]] = saved
        self.cmd(*approval)
        self.file("page.html", "新版原型")
        with self.assertRaisesRegex(ValueError, "原件已变化.*补正草案.*重新独立审核.*page.html"):
            self.dispatch("T1", "develop", request="out")
        self.file("page.html", "<button>撤回</button>")
        self.threads["t1"]["answer"]["report"]["logic"]["basis"] = "变更结论"
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        with self.assertRaisesRegex(ValueError, "回执失效"):
            self.dispatch("T1", "develop", request="out")
        self.cmd("draft", "T1", "--revision", 1, data={**self.target, "scope": ["PC", "手机"]})
        self.reject(*approval)
        self.assertEqual(len(self.model()["tasks"][0]["drafts"]), 2)

    def sibling_prefix(self):
        self.use_prefix(LifecycleTest.start)
        self.add("T2")
        self.plan_round()

    def two_candidates_prefix(self):
        self.use_prefix(LifecycleTest.sibling_prefix)
        self.stage("develop", self.code("T1"), "T1")
        self.plan_round("T2")
        self.stage("develop", self.code("T2"), "T2")

    def downstream_plan_prefix(self):
        self.use_prefix(LifecycleTest.sibling_prefix)
        self.deliver()
        self.params["dependencies"] = ["T1"]
        self.plan_round("T2")

    def test_dependency_changes_between_preview_and_approval_require_fresh_decisions(self):
        self.use_prefix(LifecycleTest.delivered_prefix)
        self.add("T2")
        self.params["dependencies"] = ["T1"]
        self.plan_round("T2", authorize=False)
        args = ("approve", "T2", "both", "--round", 1)
        old = self.permit(*args)["decisions"]
        self.assertNotIn("dependencyProof", self.model()["tasks"][1]["rounds"][0])
        self.replace_developer_dependency()
        self.round = 1
        self.reject(*args, message="缺本人决定")
        fresh = self.permit(*args)["decisions"]
        self.assertTrue(all(a != b for a, b in zip(old, fresh)))
        self.cmd("approve", "T2", "cases", "--round", 1)
        parent, child = self.model()["tasks"]
        self.assertEqual(child["rounds"][0]["dependencyProof"], {"T1": parent["rounds"][1]["delivery"]["sha256"]})
        self.cmd("approve", "T2", "start", "--round", 1)
        before = self.snapshot()
        self.cmd(*args)
        self.assertEqual(before, self.snapshot())
        archive = ("archive", "T2", "task", "--round", 1, "--when-passed")
        self.permit(*archive)
        self.deliver("T2")
        self.cmd(*archive)
        self.assertEqual(self.cmd("resume", "T2")["gate"]["status"], "verified")

    def test_dependency_replacement_with_identical_files_blocks_dispatch_and_conditional_archive(self):
        self.use_prefix(LifecycleTest.downstream_plan_prefix)
        archive = ("archive", "T2", "task", "--round", 1, "--when-passed")
        self.permit(*archive)
        old = self.model()["tasks"][1]["rounds"][0]
        first = self.model()["tasks"][0]["rounds"][0]
        self.assertEqual(old["dependencyProof"], {"T1": first["delivery"]["sha256"]})
        del self.params["dependencies"]
        self.round = 2
        self.plan_round()
        self.deliver(candidate=self.code("T1", "1"))
        second = self.model()["tasks"][0]["rounds"][1]
        self.assertEqual(first["candidate"]["files"], second["candidate"]["files"])
        self.assertNotEqual(first["delivery"]["sha256"], second["delivery"]["sha256"])
        self.assertEqual(self.cmd("resume", "T2")["gate"]["status"], "paused")
        for command in (("dispatch", "T2", "develop", "--round", 1, "--request", "late", "--action", "open"),
                        ("approve", "T2", "start", "--round", 1, "--preview"), archive, (*archive, "--preview")):
            self.reject(*command, message="前置交付已变化")
        self.assertEqual(old, self.model()["tasks"][1]["rounds"][0])
        self.params["dependencies"] = ["T1"]
        self.plan_round("T2")
        self.deliver("T2")
        self.reject("archive", "T2", "task", "--round", 2, "--when-passed", message="缺本人决定")

    def test_legacy_dependency_approvals_only_verify_an_existing_delivery(self):
        from test_atlas import atlas
        self.use_prefix(LifecycleTest.delivered_prefix)
        self.add("T2")
        self.params["dependencies"] = ["T1"]
        self.plan_round("T2", authorize=False)
        life = self.tools["life"]
        def legacy():
            return patch.dict(life["approval_binding"].__globals__, approval_scope=life["scope_key"])
        with legacy():
            self.approved("approve", "T2", "both", "--round", 1)
        self.reject("dispatch", "T2", "develop", "--round", 1, "--request", "late",
                    "--action", "open", message="版本有变")
        with legacy():
            old = self.permit("archive", "T2", "task", "--round", 1, "--when-passed")["decisions"]
            self.deliver("T2")
        self.assertEqual(self.cmd("resume", "T2")["gate"]["status"], "verified")
        changed = ("archive", "T2", "task", "--round", 1, "--when-passed")
        self.assertNotEqual(self.cmd(*changed, "--preview")["decisions"], old)
        self.reject(*changed, message="缺本人决定")
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                 "code": "T1.py", "code2": "T2.py", "plan": "plan.md", "cases": "cases.md"}
        for i, task in enumerate(self.model()["tasks"]):
            scope[f"proof{i}"] = task["rounds"][0]["reviews"][-1]["report"]["observations"][0]["source"]
        info = atlas.Atlas(self.root, scope, {}).data["tasks"]
        self.assertEqual([item["rounds"][0]["verified"] for item in info], [True, True])
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        self.assertEqual(self.cmd("resume", "T2")["gate"]["release"], 1)

    def downstream_prefix(self):
        self.use_prefix(LifecycleTest.downstream_plan_prefix)
        candidate = self.code("T2")
        self.stage("develop", candidate, "T2")
        return candidate

    def test_requirement_failure_blocks_before_ack_and_survives_late_pass_on_another_task(self):
        self.use_prefix(LifecycleTest.sibling_prefix)
        failed = deepcopy(DUAL)
        failed["logic"]["issues"] = ["跨店撤回后能覆盖原审批"]
        original = self.create("T2", "requirements", failed)["request"]["id"]
        self.create("R17", "requirements", DUAL)
        pending = self.dispatch("T2", "requirements", request=original, action="receipt", data=failed)
        corrected = {**self.target, "detail": "本店待审，按当前状态拒绝迟到的请求"}
        develop = ("dispatch", "T1", "develop", "--request", "dev", "--round", 1, "--action", "open")
        self.reject(*develop, message="规则有矛盾")
        self.reject("draft", "R17", "--revision", 1, data=corrected, message="收讫")
        self.assertEqual(self.cmd("resume", "T1")["status"]["logic"], "fail")
        self.receive(pending)
        self.dispatch("T2", "requirements", request=original, action="ack")
        self.receive(self.dispatch("R17", "requirements", action="receipt", data=DUAL))
        self.dispatch("R17", "requirements", action="ack")
        self.assertEqual(self.model()["requirements"][0]["drafts"][0]["reviews"][-1]["report"], DUAL)
        self.reject(*develop, message="规则有矛盾")
        page = self.card / "handbook.html"
        old = self.tools["view"]()["render"](self.model(), legacy="lw05").encode()
        self.assertNotEqual(page.read_bytes(), old)
        page.write_bytes(old)
        status = self.cmd("resume", "T1")["status"]
        self.assertEqual((status["state"], status["logic"], status["status"]), ("pass", "fail", "blocked"))
        self.assertEqual(page.read_bytes(), old)
        self.reject("draft", "R17", "--revision", 1, data=self.target, message="补正原稿")
        self.cmd("draft", "R17", "--revision", 1, data=corrected)
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="缺少当前版本")
        self.round = 2
        self.stage("requirements", DUAL)
        self.reject(*develop, message="目标或采用版")
        self.plan_round()
        self.assertEqual(self.dispatch("T1", "develop", request="dev")["effect"], "create")

    def test_prototype_blocks_scope_change_in_flight_and_execution_until_the_actual_revision_passes(self):
        self.register()
        self.add()
        self.add("T2")
        prd = {k: v for k, v in self.target.items() if k != "ui"}
        self.cmd("draft", "T1", "--revision", 0, data=prd)
        self.stage("requirements", DUAL)
        report = {"version": "u1", "detail": "仅申请人可操作", **self.ui}
        self.create("T1", "ui", report)
        prepare = ("prepare", "T2", "--round", 1)
        self.reject(*prepare, data=self.params, message="原型")
        self.reject("draft", "T2", "--revision", 1, data=self.target, message="原单")
        self.reject("dispatch", "T2", "ui", "--request", "other", "--round", 1, "--action", "open",
                    message="设计在途")
        self.dispatch("T1", "ui", action="receipt", data=report)
        self.reject("draft", "T2", "--revision", 1, data=self.target, message="原单")
        self.dispatch("T1", "ui", action="ack")
        designer = "t" + str(self.n)
        self.reject(*prepare, data=self.params, message="原型")
        self.cmd("draft", "R17", "--revision", 1, data=self.target)
        failed = deepcopy(DUAL)
        failed["state"].update(verdict="fail", issues=["确认框缺取消操作"])
        self.stage("requirements", failed, more=("--owner", designer, "--owner-role", "lw-ui"))
        self.reject(*prepare, data=self.params, message="规则有矛盾")
        self.cmd("draft", "R17", "--revision", 2, data={**prd, "detail": "取消不写入"})
        self.stage("requirements", DUAL)
        self.reject(*prepare, data=self.params, message="原型")
        changed = self.file("v2.html", "<button>取消</button><button>确认</button>")
        self.stage("ui", {"version": "u2", "detail": "补充取消操作", **changed})
        designer = "t" + str(self.n)
        self.cmd("draft", "R17", "--revision", 3,
                 data={**prd, "detail": "取消不写入", "ui": {"version": "u2", "source": changed["source"]}})
        self.reject(*prepare, data=self.params, message="原型")
        self.stage("requirements", DUAL, more=("--owner", designer, "--owner-role", "lw-ui"))
        self.cmd(*prepare, data=self.params)

    def test_submitted_prototype_allows_existing_reviews_to_settle_without_reusing_results(self):
        ui = self.target.pop("ui")
        self.start()
        self.add("T2")
        requests = {}
        for key, result in (("T1", dict(PASS, risks=[])), ("T2", self.defect("B1"))):
            self.plan_round(key)
            self.stage("develop", self.code(key), key)
            requests[key] = self.create(key, "pre", result)["request"]["id"], result
        self.stage("ui", {"version": "u1", "detail": "明确撤回条件", **self.ui})
        author = "t" + str(self.n)
        for key, (request, report) in requests.items():
            with self.assertRaisesRegex(ValueError, "已有匹配"):
                self.dispatch(key, "pre", request=request, action="stopped")
            self.receive(self.dispatch(key, "pre", request=request, action="receipt", data=report))
            self.dispatch(key, "pre", request=request, action="ack")
            self.reject("dispatch", key, "test", "--request", "early", "--round", 1, "--action", "open",
                        message="原型")
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "ui": ui})
        self.stage("requirements", DUAL, more=("--owner", author, "--owner-role", "lw-ui"))
        self.reject("dispatch", "T1", "test", "--request", "late", "--round", 1, "--action", "open",
                    message="目标或采用版")
        self.cmd("prepare", "T2", "--round", 2, data=self.params)
        self.assertEqual(self.model()["tasks"][1]["rounds"][-1]["priorDefects"]["bugs"], ["B1"])

    def test_rule_conflict_blocks_shared_target_until_corrected_and_independently_reviewed(self):
        self.use_prefix(LifecycleTest.start)
        self.add("T2")
        self.plan_round("T2")
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.stage("design", self.design)
        failed = {"verdict": "fail", "kind": "rule", "basis": "跨店规则冲突", "issues": ["跨店"]}
        self.create("T1", "cases", failed)
        pending = self.dispatch("T1", "cases", action="receipt", data=failed)
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="规则有矛盾")
        self.reject("draft", "R17", "--revision", 1, data={**self.target, "detail": "待复核"}, message="收讫")
        self.assertIn("收讫", self.cmd("resume", "T2")["status"]["next"])
        self.receive(pending)
        self.assertEqual(self.dispatch("T1", "cases", action="ack")["effect"], "advance")
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="规则有矛盾")
        self.reject("prepare", "T2", "--round", 2, data=self.params, message="规则有矛盾")
        self.reject("dispatch", "T2", "develop", "--request", "out", "--action", "open", "--round", 1,
                    message="规则有矛盾")
        self.reject("draft", "R17", "--revision", 1, data=self.target, message="补正原稿")
        self.assertIn("规则有矛盾", self.cmd("resume", "T2")["status"]["next"])
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "仅本店待审核订单可撤回"})
        self.reject("prepare", "T2", "--round", 2, data=self.params, message="缺少当前版本")
        self.stage("requirements", DUAL)
        self.round = 2
        self.plan_round()
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.assertEqual(self.cmd("resume", "T2")["gate"]["status"], "paused")
        self.assertEqual(self.model()["tasks"][0]["rounds"][0]["reviews"][-1]["report"], failed)

    def test_archive_disagreement_stops_all_execution_until_corrected_and_reviewed(self):
        self.use_prefix(LifecycleTest.sibling_prefix)
        failed = deepcopy(DUAL)
        failed["logic"].update(verdict="fail", issues=["跨店撤回规则冲突"])
        opened = self.create("R17", "archive-prd", failed)
        self.dispatch("R17", "archive-prd", action="receipt", data=failed)
        corrected = {**self.target, "detail": "仅本店待审可撤回"}
        self.reject("draft", "R17", "--revision", 1, data=corrected, message="收讫")
        self.reject("prepare", "T2", "--round", 1, data=self.params, message="规则有矛盾")
        self.assertEqual(self.dispatch("R17", "archive-prd", action="ack")["effect"], "advance")
        self.assertEqual(self.dispatch("R17", "archive-prd", action="ack")["effect"], "ignore")
        for action in (("dispatch", "T1", "develop", "--round", 1, "--action", "open", "--request", "skip"),
                       ("approve", "T1", "both", "--round", 1, "--preview"),
                       ("archive", "R17", "prd", "--revision", 1, "--preview")):
            self.reject(*action, message="规则有矛盾")
        self.reject("prepare", "T2", "--round", 1, data=self.params, message="规则有矛盾")
        self.reject("draft", "R17", "--revision", 1, data=self.target, message="补正原稿")
        status = self.cmd("resume", "T1")["status"]
        self.assertEqual((status["status"], status["state"], status["logic"]), ("blocked", "pass", "fail"))
        page = self.card / "handbook.html"
        old_page = self.tools["view"]()["render"](self.model(), legacy="lw03").encode()
        self.assertNotEqual(page.read_bytes(), old_page)
        page.write_bytes(old_page)
        self.assertEqual(self.cmd("resume", "T1")["status"], status)
        self.assertEqual(page.read_bytes(), old_page)
        self.cmd("draft", "R17", "--revision", 1, data=corrected)
        self.reject("prepare", "T2", "--round", 1, data=self.params, message="缺少当前版本")
        self.stage("requirements", DUAL)
        self.reject("approve", "T1", "both", "--round", 1, "--preview", message="目标或采用版")
        self.plan_round("T2")
        self.deliver("T2")
        self.round = 2
        self.plan_round()
        self.deliver()
        disagree = deepcopy(DUAL)
        disagree["state"].update(issues=["审核后状态未明确"])
        self.stage("archive-requirement", disagree, "T1")
        self.reject("archive", "R17", "requirement", "--revision", 2, "--preview", message="规则有矛盾")
        old, current = self.model()["requirements"][0]["drafts"]
        self.assertEqual(old["reviews"][-1]["request"], opened["request"]["id"])
        self.assertEqual(current["reviews"][-1]["report"], disagree)

    def test_parallel_archive_reviews_settle_and_only_the_corrected_draft_recovers(self):
        self.use_prefix(LifecycleTest.start)
        old = self.create("R17", "archive-prd", DUAL)["request"]["id"]
        failed = deepcopy(DUAL)
        failed["state"].update(verdict="fail", issues=["撤回后仍可审核"])
        self.stage("archive-ui", failed, "T1")
        self.reject("prepare", "T1", "--round", 1, data=self.params, message="规则有矛盾")
        self.dispatch("R17", "archive-prd", request=old, action="receipt", data=DUAL)
        self.dispatch("R17", "archive-prd", request=old, action="ack")
        self.reject("archive", "R17", "prd", "--revision", 1, "--preview", message="规则有矛盾")
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "撤回后不可审核"})
        self.stage("requirements", DUAL)
        self.stage("archive-ui", DUAL)
        self.approved("archive", "R17", "ui", "--revision", 2)
        self.plan_round()
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_parallel_originals_can_be_settled_during_a_rule_conflict(self):
        self.use_prefix(LifecycleTest.start)
        saved = {}
        for key in ("T1", "T2", "T3", "T4"):
            if key != "T1":
                self.add(key)
            self.plan_round(key)
            self.stage("develop", self.code(key), key)
            if key in ("T2", "T3"):
                saved[key] = self.create(key, "pre", PASS)["request"]["id"]
            if key == "T4":
                self.stage("pre", PASS, key)
                test = self.observations()
                saved[key] = self.create(key, "test", test)["request"]["id"]
                self.dispatch(key, "test", action="receipt", data=test)
        failed = {"verdict": "fail", "kind": "rule", "basis": "跨店规则冲突", "issues": ["跨店撤回"]}
        self.stage("pre", failed)
        self.reject("dispatch", "T2", "test", "--request", "skip", "--action", "open", "--round", 1,
                    message="规则有矛盾")
        self.reject("draft", "R17", "--revision", 1, data={**self.target, "detail": "本店"}, message="收讫")
        pending = self.dispatch("T2", "pre", request=saved["T2"], action="receipt", data=dict(PASS, risks=[]))
        self.receive(pending)
        self.dispatch("T2", "pre", request=saved["T2"], action="ack")
        self.assertEqual(self.dispatch("T2", "pre", request=saved["T2"], action="ack")["effect"], "ignore")
        self.dispatch("T4", "test", request=saved["T4"], action="ack")
        self.assertNotIn("delivery", self.model()["tasks"][3]["rounds"][0])
        saved_actor = self.model()["tasks"][2]["dispatches"][saved["T3"]]["executor"]
        self.threads[saved_actor].update(status="active")
        self.reject("dispatch", "T3", "pre", "--request", saved["T3"], "--action", "stopped", "--round", 1,
                    message="终态不明")
        self.threads[saved_actor].update(status="cancelled")
        self.threads[saved_actor].pop("answer")
        self.assertEqual(self.dispatch("T3", "pre", request=saved["T3"], action="stopped")["effect"], "blocked")
        self.reject("dispatch", "T3", "pre", "--request", "r3", "--action", "retry", "--round", 1,
                    "--previous", saved["T3"], "--progress", "spec.md", message="规则有矛盾")
        self.reject("dispatch", "T2", "test", "--request", "skip", "--action", "open", "--round", 1,
                    message="规则有矛盾")
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "仅本店待审"})
        self.reject("prepare", "T2", "--round", 2, data=self.params, message="缺少当前版本")
        self.stage("requirements", DUAL)
        self.round = 2
        self.plan_round("T2")
        self.deliver("T2")
        task = self.model()["tasks"][1]
        self.assertEqual(task["dispatches"][saved["T2"]]["state"], "done")
        self.assertEqual(task["rounds"][0]["reviews"][-1]["report"], dict(PASS, risks=[]))
        self.assertEqual(self.cmd("resume", "T2")["status"]["status"], "delivered")
        self.cmd("check")

    def test_parallel_rule_and_code_failures_keep_the_defect_and_original_candidate(self):
        self.use_prefix(LifecycleTest.two_candidates_prefix)
        issue = self.defect("B1")
        request = self.create("T2", "pre", issue)["request"]["id"]
        self.stage("pre", {"verdict": "fail", "kind": "rule", "basis": "跨店未明确", "issues": ["跨店"]})
        self.receive(self.dispatch("T2", "pre", request=request, action="receipt", data=issue))
        self.dispatch("T2", "pre", request=request, action="ack")
        self.reject("dispatch", "T2", "fix", "--round", 1, "--request", "fix-early", "--action", "open",
                    "--bug", "B1", message="规则有矛盾")
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "只允许同店撤回"})
        self.reject("prepare", "T2", "--round", 2, data=self.params, message="缺少当前版本")
        self.cmd("draft", "R17", "--revision", 2, data={**self.target, "detail": "仅同店待审可撤回"})
        self.round = 2
        self.stage("requirements", DUAL)
        self.reject("prepare", "T2", "--round", 2, data={**self.params, "baseline": ["other"]}, message="原范围")
        self.plan_round("T2", authorize=False)
        self.reject("dispatch", "T2", "develop", "--round", 2, "--request", "no-start", "--action", "open",
                    message="尚缺人工")
        self.approved("approve", "T2", "both", "--round", 2)
        self.reject("defer", "T2", "--round", 2, "--reason", "延期", "--next", "补交", "--preview", message="未修复")
        original = self.code("T2")
        self.create("T2", "develop", original)
        with self.assertRaisesRegex(ValueError, "原候选"):
            self.dispatch("T2", "develop", action="receipt", data={**original, "candidate": "changed"})
        self.dispatch("T2", "develop", action="receipt", data=original)
        self.dispatch("T2", "develop", action="ack")
        self.reject("dispatch", "T2", "fix", "--round", 2, "--request", "fix-old", "--action", "open",
                    "--bug", "B1", message="不属本轮")
        self.stage("pre", self.defect("B1"), "T2")
        self.stage("fix", lambda: {**self.code("T2", "fixed"), "rootCause": "缺二次确认", "fixedAt": AT},
                   key="T2", more=("--bug", "B1"))
        self.stage("pre", PASS, "T2")
        self.stage("test", {**self.observations(), "regression": "跨店回归", "retested": ["B1"]}, "T2")
        task = self.model()["tasks"][1]
        self.assertEqual(task["bugs"][0]["status"], "closed")
        self.assertEqual(len(task["bugs"][0]["findings"]), 2)
        self.assertEqual(len(task["batches"]), 1)
        self.assertEqual(self.cmd("resume", "T2")["status"]["used"], 1)
        self.approved("archive", "T2", "task", "--round", 2)

    def test_develop_in_flight_must_settle_before_changing_any_input(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        self.create("T1", "develop", self.code())
        revise = ("revise", "T1", "plan", "--round", 1)
        for args, data in ((revise, None), (("revise", "T1", "cases", "--round", 1), None),
                           (("link", "T1", "--baseline", "pc@456", "--preview"), None),
                           (("prepare", "T1", "--round", 2), self.params),
                           (("draft", "R17", "--revision", 1), {**self.target, "detail": "扩大范围"}),
                           (("defer", "T1", "--round", 1, "--reason", "设备", "--next", "恢复", "--preview"), None)):
            self.reject(*args, data=data, message="收讫")
        self.dispatch("T1", "develop", action="receipt", data=self.threads["t" + str(self.n)]["answer"]["report"])
        self.reject(*revise, message="收讫")
        self.assertEqual(self.dispatch("T1", "develop", action="ack")["effect"], "advance")
        self.reject(*revise, message="已有实现")
        self.assertEqual(self.dispatch("T1", "develop", action="ack")["effect"], "ignore")
        self.round = 2
        self.plan_round()
        self.deliver()
        self.assertEqual(len(self.model()["tasks"][0]["rounds"]), 2)

    def test_interrupted_development_verifies_terminal_and_bound_progress_before_replacement(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        waiting = self.dispatch("T1", "develop", request="pending")
        actor = "interrupted"
        self.threads[actor] = dict(thread=actor, parent="main", status="active", role="lw-developer",
                                   isolation="fork_turns=none", created=self.creation(waiting))
        command = ("dispatch", "T1", "develop", "--round", 1, "--request", "pending")
        revise = ("revise", "T1", "plan", "--round", 1)
        self.reject(*revise, message="收讫")
        self.cmd(*command, "--action", "created", "--thread", actor)
        stop = (*command, "--action", "stopped")
        self.reject(*stop, message="终态不明")
        self.threads[actor]["status"] = "cancelled"
        self.assertEqual(self.cmd(*stop)["effect"], "blocked")
        self.reject(*revise, message="已写范围")
        self.assertIn("已写范围", self.cmd("resume", "T1")["status"]["next"])
        progress = {"task": "T1", "request": "pending", "version": waiting["template"]["version"],
                    "files": [], "detail": "任务取消，尚未写入"}
        self.file("progress.json", json.dumps({**progress, "request": "other"}))
        self.reject(*stop, "--progress", "progress.json", message="原开发单")
        self.file("progress.json", json.dumps(progress))
        result = self.cmd(*stop, "--progress", "progress.json")
        self.assertEqual(result["request"]["written"]["files"], {})
        self.assertEqual(self.cmd(*stop, "--progress", "progress.json"), result)
        self.file("progress.json", json.dumps({**progress, "detail": "已变"}))
        self.reject(*revise, message="已变化")
        self.file("progress.json", json.dumps(progress))
        self.cmd(*revise)
        self.stage("plan", {**self.plan, "version": "p2"})
        self.assertEqual(self.cmd(*stop)["effect"], "ignore")
        self.assertEqual(self.cmd(*command, "--action", "receipt", data={})["effect"], "ignore")
        self.approved("approve", "T1", "start", "--round", 1)
        self.deliver()
        self.assertEqual(self.model()["tasks"][0]["dispatches"]["pending"]["state"], "failed")

    def test_interrupted_development_rechecks_all_approved_paths_including_missing_files(self):
        self.params["files"] = ["T1.py", "new.py"]
        self.start()
        self.plan_round()
        row = self.create("T1", "develop", self.code())
        actor = "t" + str(self.n)
        self.threads[actor].pop("answer")
        self.threads[actor]["status"] = "failed"
        progress = {"task": "T1", "request": row["request"]["id"], "version": row["template"]["version"],
                    "files": [self.doc], "detail": "越界写入"}
        self.file("progress.json", json.dumps(progress))
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", row["request"]["id"],
                    "--action", "stopped", "--progress", "progress.json", message="超出")
        stopped = self.dispatch("T1", "develop", action="stopped")
        written = stopped["request"]["written"]["files"]
        self.assertEqual(written["new.py"]["status"], "missing")
        self.assertEqual(written["T1.py"]["sha256"], sha("withdraw = 'orig'"))
        self.file("new.py", "unexpected = True")
        self.reject("link", "T1", "--baseline", "new", "--preview", message="已变化")
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="已变化")
        (self.root / "new.py").unlink()
        self.file("T1.py", "unexpected = True")
        self.reject("revise", "T1", "cases", "--round", 1, message="已变化")
        self.code()
        self.cmd("revise", "T1", "cases", "--round", 1)
        self.stage("design", self.design)
        self.stage("cases", PASS)
        self.approved("approve", "T1", "cases", "--round", 1)
        self.deliver()
        self.cmd("check")

    def test_indirect_dependency_blocks_execution_and_cycle_fails_closed(self):
        for i in (1, 2, 3):
            key = "T" + str(i)
            self.add(key, req=None)
            self.cmd("draft", key, "--revision", 0, data=self.target)
            self.stage("requirements", DUAL, key)
            self.params["dependencies"] = ["T" + str(i - 1)] if i > 1 else []
            self.plan_round(key)
            if i < 3:
                self.deliver(key)
        self.assertEqual(self.cmd("resume", "T3")["gate"]["status"], "verified")
        model = self.model()
        life = self.tools["life"]
        first, second = model["tasks"][:2]
        first["rounds"][0]["dependencies"] = ["T2"]
        with self.assertRaisesRegex(ValueError, "循环依赖"):
            list(life["dependencies"](model, second, second["rounds"][0]))
        self.cmd("draft", "T1", "--revision", 1, data={**self.target, "detail": "扩大适用范围"})
        for key in ("T2", "T3"):
            resume = self.cmd("resume", key)
            self.assertEqual(resume["gate"]["status"], "paused")
            self.assertEqual(resume["status"]["status"], "blocked")
            self.assertIn("T1", resume["gate"]["reason"])
        self.reject("dispatch", "T3", "develop", "--request", "late", "--action", "open", "--round", 1,
                    message="前置任务 T1")
        self.reject("approve", "T3", "both", "--round", 1, message="前置任务 T1")
        self.stage("requirements", DUAL, "T1")
        self.assertEqual(self.cmd("resume", "T3")["gate"]["status"], "paused")

    def test_failed_review_must_be_received_and_assigned_before_changing_round(self):
        self.use_prefix(LifecycleTest.review_prefix)
        failed = self.defect("B1")
        opened = self.create("T1", "pre", failed)
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="收讫")
        pending = self.dispatch("T1", "pre", action="receipt", data=failed)
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="收讫")
        self.reject("link", "T1", "--baseline", "pc@456", "--preview", message="收讫")
        self.reject("defer", "T1", "--round", 1, "--reason", "设备", "--next", "恢复", "--preview", message="收讫")
        self.reject("draft", "R17", "--revision", 1, data={**self.target, "detail": "规则变更"}, message="收讫")
        self.assertEqual(self.dispatch("T1", "pre", action="ack")["effect"], "relay")
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="收讫")
        self.receive(pending)
        self.assertEqual(self.dispatch("T1", "pre", action="inspect")["effect"], "advance")
        self.assertEqual(self.dispatch("T1", "pre", action="ack")["effect"], "ignore")
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="未修复")
        task = self.model()["tasks"][0]
        self.assertEqual([(b["id"], b["status"]) for b in task["bugs"]], [("B1", "open")])
        self.assertEqual([b["request"] for b in task["bugs"][0]["findings"]], [opened["request"]["id"]])
        self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "缺确认", "fixedAt": AT},
                   more=("--bug", "B1"))
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "跨店", "retested": ["B1"]})
        self.assertEqual(self.cmd("prepare", "T1", "--round", 2, data=self.params)["round"], 2)

    def test_successor_collects_rule_failure_without_renewing_start_and_only_then_corrects(self):
        self.use_prefix(LifecycleTest.review_prefix)
        failed = {"verdict": "fail", "kind": "rule", "basis": "跨店规则冲突", "issues": ["跨店"]}
        opened = self.create("T1", "pre", failed)
        pending = self.dispatch("T1", "pre", action="receipt", data=failed)
        old = self.model()["receipts"]
        self.host["main_thread"] = lambda p: "next-main"
        self.auth.clear()
        self.reject("approve", "T1", "both", "--round", 1, "--preview", message="规则有矛盾")
        self.reject("dispatch", "T1", "test", "--round", 1, "--request", "skip", "--action", "open",
                    message="规则有矛盾")
        with patch.dict(self.threads["t" + str(self.n)], answer={}), self.assertRaisesRegex(ValueError, "回执失效"):
            self.dispatch("T1", "pre", action="inspect")
        replay = self.dispatch("T1", "pre", action="inspect")
        self.assertEqual(replay["targets"], [opened["request"]["owner"], "next-main"])
        self.assertEqual(replay["ack"], pending["ack"])
        self.receive(replay)
        self.assertEqual(self.dispatch("T1", "pre", action="ack")["effect"], "advance")
        self.assertEqual(self.dispatch("T1", "pre", action="ack")["effect"], "ignore")
        self.assertEqual(self.model()["receipts"], old)
        self.assertEqual(self.model()["tasks"][0]["rounds"][0]["reviews"][-1]["report"], failed)
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="规则有矛盾")
        self.reject("draft", "R17", "--revision", 1, data=self.target, message="补正原稿")
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "仅本店"})
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="缺少当前版本")
        self.threads["pm2"] = {**self.threads["pm"], "thread": "pm2", "parent": "next-main"}
        self.stage("requirements", DUAL, more=("--owner", "pm2", "--owner-role", "lw-pm"))
        self.round = 2
        self.plan_round(authorize=False)
        self.reject("dispatch", "T1", "develop", "--round", 2, "--request", "skip", "--action", "open",
                    message="尚缺人工")
        self.approved("approve", "T1", "both", "--round", 2)
        self.assertEqual(self.dispatch("T1", "develop", request="new")["effect"], "create")

    def test_defect_times_follow_dispatch_and_record_observed_retest_separately(self):
        self.use_prefix(LifecycleTest.review_prefix)
        issue = self.defect("B1")
        review = self.create("T1", "pre", issue)
        original = self.threads["t" + str(self.n)]["answer"]["report"]
        cmd = ("dispatch", "T1", "pre", "--round", 1, "--request", review["request"]["id"], "--action")
        for invalid in ("2099-01-01T00:00:00+00:00", "2000-01-01T00:00:00Z", "2026-01-01T12:00:00"):
            original["bugs"][0]["foundAt"] = invalid
            self.reject(*cmd, "receipt", data=original, message="时间")
        tz = timezone(timedelta(hours=8))
        found = datetime.now(tz).isoformat()
        original["bugs"][0]["foundAt"] = found
        self.receive(self.cmd(*cmd, "receipt", data=original))
        self.cmd(*cmd, "ack")
        fix = self.create("T1", "fix", lambda: dict(self.code(value="fixed"), rootCause="遗漏校验"), more=("--bug", "B1"))
        answer = self.threads["t" + str(self.n)]["answer"]["report"]
        cmd = ("dispatch", "T1", "fix", "--round", 1, "--request", fix["request"]["id"], "--action")
        for invalid in (found, "2099-01-01T00:00:00+00:00", "2000-01-01T00:00:00+00:00"):
            answer["fixedAt"] = invalid
            self.reject(*cmd, "receipt", data=answer, message="修复时间")
        answer["fixedAt"] = datetime.now(tz).isoformat()
        self.cmd(*cmd, "receipt", data=answer)
        self.cmd(*cmd, "ack")
        self.stage("pre", PASS)
        test = {**self.observations(), "regression": "跨店", "retested": ["B1"]}
        self.stage("test", test)
        observed = test["observations"][0]["at"]
        task = self.model()["tasks"][0]
        bug, batch = task["bugs"][0], task["batches"][0]
        for record in (bug, batch):
            self.assertEqual(record["verifiedAt"], observed)
            self.assertEqual(record["verificationReceivedAt"], task["rounds"][0]["reviews"][-1]["recordedAt"])
            self.assertLess(observed, record["verificationReceivedAt"])
        self.assertLessEqual(datetime.fromisoformat(found), datetime.fromisoformat(batch["startedAt"]))
        self.assertLessEqual(datetime.fromisoformat(batch["fixedAt"]), datetime.fromisoformat(observed))

    def test_defect_batch_and_independent_retest(self):
        self.use_prefix(LifecycleTest.review_prefix)
        issue = {"id": "B1", "title": "没有二次确认", "scope": "PC", "foundAt": AT, **self.proof}
        failed = {"verdict": "fail", "kind": "code", "basis": "发现缺少确认", "issues": ["缺少确认"],
                  "bugs": [issue]}
        self.stage("pre", failed)
        self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "没有等待确认", "fixedAt": AT},
                   more=("--bug", "B1"))
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 1)
        self.reject("archive", "T1", "task", "--round", 1)
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "跨店仍拒绝", "retested": ["B1"]})
        task = self.model()["tasks"][0]
        self.assertEqual(task["bugs"][0]["owner"], "未指定")
        self.assertEqual(task["bugs"][0]["status"], "closed")
        self.assertEqual(task["batches"][0]["status"], "verified")
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 1)

    def legacy_split_repair(self, changed):
        self.use_prefix(LifecycleTest.split_round)
        for part in ("front", "back"):
            opened = self.dispatch("T1", "develop", request=part, data=dict(SPLIT, part=part))
            self.part_writer(opened, self.code(part, part))
            summary = self.part_ack(part)
        self.part_summary(summary)
        self.stage("pre", self.defect("B1"))
        prior = self.model()["tasks"][0]["rounds"][0]["candidate"]["files"]
        dispatch = self.tools["life"]["dispatcher"]()
        original = dispatch["fix_batch"]

        def legacy_batch(*args):
            batch = original(*args)
            batch["files"] = batch.pop("candidateFiles")
            return batch

        def update():
            report = self.code(changed, "修改" + changed)
            unchanged = [f for f in prior if f["source"] != changed + ".py"]
            return dict(report, files=unchanged + report["files"], rootCause="前端校验", fixedAt=AT)

        # Earlier writers issued a complete inventory and accepted changes on either end.
        with patch.dict(original.__globals__, fix_batch=legacy_batch, check_repair_scope=lambda *args: None):
            self.stage("fix", update, more=("--bug", "B1"))

    def test_legacy_repair_outside_the_reported_part_stays_readable_without_new_credit(self):
        self.legacy_split_repair("back")
        before = self.snapshot()
        self.cmd("check")
        self.assertIn("对应端", self.cmd("resume", "T1")["gate"]["reason"])
        self.reject("dispatch", "T1", "pre", "--round", 1, "--request", "again", "--action", "open",
                    "--owner", "writer-front", "--owner-role", "lw-developer", message="对应端")
        self.assertEqual(self.snapshot(), before)

    def test_legacy_same_part_repair_and_second_resolution_timestamps_can_be_archived(self):
        self.legacy_split_repair("front")
        self.stage("pre", PASS)
        self.stage("integration", self.observations())
        self.stage("post", PASS)
        self.stage("test", dict(self.observations(), regression="跨店", retested=["B1"]))
        model = self.model()
        task = model["tasks"][0]
        batch = task["batches"][0]
        first = task["dispatches"][batch["request"]]
        created = next(h["at"] for h in first["history"] if h["action"] == "created")
        batch["startedAt"] = datetime.fromisoformat(created).isoformat(timespec="seconds")
        for status in (batch, task["bugs"][0]):
            status["verifiedAt"] = status.pop("verificationReceivedAt")
        self.file(".requirements/panorama/model.json", json.dumps(model))
        self.file(".requirements/panorama/handbook.html", self.tools["view"]()["render"](model))
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        self.assertEqual(self.model()["tasks"][0], task)

    def test_legacy_inverted_fix_time_in_a_closed_delivery_prevents_first_archive(self):
        self.use_prefix(LifecycleTest.review_prefix)
        self.stage("pre", self.defect("B1"))
        dispatch = self.tools["life"]["dispatcher"]()
        event = dispatch["event_time"]

        def legacy_time(row, value, label):
            return datetime.now(timezone.utc) if label == "修复" else event(row, value, label)

        with patch.dict(event.__globals__, event_time=legacy_time):
            self.stage("fix", lambda: dict(self.code(value="修复"), rootCause="漏校验",
                                           fixedAt="2000-01-01T00:00:00Z"), more=("--bug", "B1"))
            self.stage("pre", PASS)
            self.stage("test", dict(self.observations(), regression="跨店", retested=["B1"]))
            self.stage("archive-requirement", DUAL, "R17")
            self.permit("archive", "R17", "requirement", "--revision", 1)
        before = self.snapshot()
        self.cmd("check")
        self.assertIn("修复时间", self.cmd("resume", "T1")["gate"]["reason"])
        self.reject("archive", "T1", "task", "--round", 1, "--preview", message="修复时间")
        self.reject("archive", "R17", "requirement", "--revision", 1, message="修复时间")
        self.assertEqual(self.snapshot(), before)

    def test_legacy_future_finding_cannot_launch_a_repair(self):
        self.use_prefix(LifecycleTest.review_prefix)
        issue = self.defect("B1")
        issue["bugs"][0]["foundAt"] = "2099-01-01T00:00:00Z"
        dispatch = self.tools["life"]["dispatcher"]()
        with patch.dict(dispatch["finding_time"].__globals__, finding_time=lambda *args: None):
            self.stage("pre", issue)
        self.assertIn("发现时间", self.cmd("resume", "T1")["gate"]["reason"])
        self.reject("dispatch", "T1", "fix", "--round", 1, "--request", "repair", "--action", "open",
                    "--bug", "B1", message="发现时间")

    def test_cross_round_retest_binds_original_case_input_and_expected_business_result(self):
        case = {**CASE, "precondition": "他店待审单", "steps": "跨店确认撤回", "expected": brief(DENIED)}
        self.design["cases"] = [case]
        self.start()
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", PASS)
        original = {**self.observations()["observations"][0], "input": "跨店撤回", **outcome(DENIED)}
        failure = {**original, "verdict": "fail", **outcome(DENIED, WITHDRAWN)}
        self.stage("test", {**self.defect("B1"), "observations": [failure]})
        failed_test = "t" + str(self.n)
        self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "遗漏店号", "fixedAt": AT},
                   more=("--bug", "B1", "--owner", failed_test, "--owner-role", "lw-tester"))
        self.stage("pre", {"verdict": "fail", "kind": "environment", "issues": ["断网"], "basis": "连接中断"})
        self.round = 2
        self.cmd("prepare", "T1", "--round", 2, data=self.params)
        self.stage("plan", self.plan)
        for generation, edit in enumerate(({"precondition": "本店已审核"}, {"steps": "同店确认撤回"}), 1):
            self.stage("design", {**self.design, "cases": [{**case, **edit}]})
            with self.assertRaisesRegex(ValueError, "跨轮"):
                self.dispatch("T1", "cases", request="substitute-" + str(generation))
            self.cmd("revise", "T1", "cases", "--round", 2, "--generation", generation)
        self.stage("design", self.design)
        self.stage("cases", PASS)
        self.approved("approve", "T1", "both", "--round", 2)
        self.stage("develop", self.code(value="revalidated"))
        self.stage("pre", PASS)
        valid = {**PASS, "regression": "跨店仍拒绝", "retested": ["B1"], "observations": [original]}
        row = self.create("T1", "test", valid)
        doc = self.tools["life"]["dispatcher"]()["observation_document"]
        task = self.model()["tasks"][0]
        for edit, reason in (({"input": "同店已审核"}, "原失败"),
                             ({"assertion": outcome(WITHDRAWN)["assertion"]}, "业务"),
                             ({"write": "写入：待审改撤回"}, "业务"),
                             ({"feedback": "界面提示：列表显示撤回"}, "业务")):
            substitute = {**original, **edit}
            payload = doc(task, task["rounds"][-1], row["template"], substitute)
            substitute.update(self.file("substitute.json", json.dumps(payload)))
            with self.assertRaisesRegex(ValueError, reason):
                self.dispatch("T1", "test", action="receipt", data={**valid, "observations": [substitute]})
            self.assertEqual(self.model()["tasks"][0]["bugs"][0]["status"], "recheck")
        self.dispatch("T1", "test", action="receipt", data=valid)
        self.assertEqual(self.dispatch("T1", "test", action="ack")["effect"], "advance")
        self.assertEqual(self.dispatch("T1", "test", action="ack")["effect"], "ignore")
        closed = self.model()["tasks"][0]
        self.assertEqual(closed["bugs"][0]["status"], "closed")
        self.assertEqual(closed["bugs"][0]["verification"], row["request"]["id"])
        self.assertEqual(len(closed["batches"]), 1)
        self.approved("archive", "T1", "task", "--round", 2)

    def test_interrupted_fix_rechecks_written_files_and_resumes_same_last_charged_batch(self):
        self.use_prefix(LifecycleTest.start)
        link = ("link", "T1", "--baseline", "pc@456")
        self.permit(*link)
        self.plan_round()
        candidate = self.code()
        self.stage("develop", candidate)
        failure = self.defect("B1")
        failure["bugs"][0].update(candidate["files"][0])
        self.stage("pre", failure)
        self.code(value="unplanned")
        self.reject("dispatch", "T1", "fix", "--round", 1, "--request", "wrong", "--action", "open",
                    "--bug", "B1", message="T1.py")
        self.assertEqual(self.code(), candidate)
        opened = self.create("T1", "fix", {}, more=("--bug", "B1"))
        original = opened["request"]
        partial = self.code(value="partial")
        self.reject(*link, message="在途修复")
        self.reject(*link, "--preview", message="在途修复")
        self.reject("draft", "R17", "--revision", 1, data={**self.target, "detail": "新规则"}, message="在途修复")
        self.reject("defer", "T1", "--round", 1, "--reason", "设备", "--next", "恢复", "--preview", message="在途修复")
        self.threads["t" + str(self.n)]["status"] = "failed"
        self.assertEqual(self.dispatch("T1", "fix", action="stopped")["effect"], "blocked")
        self.reject(*link, "--preview", message="在途修复")
        self.host["main_thread"] = lambda p: "next-main"
        self.auth.clear()
        self.approved("approve", "T1", "both", "--round", 1)
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 1)
        with self.assertRaises(ValueError):
            self.dispatch("T1", "fix", request="new-batch", more=("--bug", "B1"))
        continuation = ("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--request", "takeover",
                        "--previous", original["id"], "--progress", "progress.json")
        progress = {"task": "T1", "request": original["id"], "version": original["version"],
                    "files": partial["files"], "detail": "已修改入口", "remaining": "完成读回"}
        for invalid in ({"task": "other"}, {"files": []}, {"files": [*partial["files"], self.proof]},
                        {"files": [{"source": "T1.py", "sha256": "0" * 64}]}):
            self.file("progress.json", json.dumps({**progress, **invalid}))
            self.reject(*continuation)
        self.file("progress.json", json.dumps(progress))
        self.reject(*continuation, "--bug", "B2", message="不得变更")
        resumed = self.cmd(*continuation)
        self.assertEqual(resumed["effect"], "create")
        self.assertEqual(resumed["request"]["batch"], original["batch"])
        self.assertEqual(self.cmd(*continuation)["effect"], "lookup")
        self.threads["fixer2"] = {"thread": "fixer2", "role": "lw-bugfix", "isolation": "fork_turns=none",
                                  "status": "completed", "created": self.creation(resumed), "parent": "next-main"}
        fixed = {**self.code(value="done"), "rootCause": "中断", "fixedAt": datetime.now(timezone.utc).isoformat()}
        self.threads["fixer2"]["answer"] = {**resumed["template"], "report": fixed}
        self.file("progress.json", json.dumps(progress) + " ")
        with self.assertRaisesRegex(ValueError, "原件已变化"):
            self.dispatch("T1", "fix", request="takeover", action="created", more=("--thread", "fixer2"))
        self.file("progress.json", json.dumps(progress))
        self.dispatch("T1", "fix", request="takeover", action="created", more=("--thread", "fixer2"))
        self.assertEqual(self.dispatch("T1", "fix", request=original["id"], action="receipt", data={})["effect"],
                         "ignore")
        self.dispatch("T1", "fix", action="receipt", request="takeover", data=fixed)
        self.reject(*link, "--preview", message="在途修复")
        self.assertEqual(self.dispatch("T1", "fix", action="ack", request="takeover")["effect"], "advance")
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "跨店", "retested": ["B1"]})
        task = self.model()["tasks"][0]
        self.assertEqual(len(task["batches"]), 1)
        self.assertEqual(task["batches"][0]["request"], original["id"])
        self.assertEqual(task["batches"][0]["resumedBy"], "takeover")
        self.assertEqual(task["batches"][0]["status"], "verified")
        self.assertNotIn("budget", task)
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 1)
        self.file("other.py", "rule='独立事实'")
        fact = ("requirement", "--title", "无关规则", "--source", "spec.md", "--detail", "独立事实",
                "--proof", "other.py:1", "--quote", "rule='独立事实'")
        self.approved(*fact)
        self.reject("requirement", "--title", "在途规则", "--source", "spec.md", "--detail", "done",
                    "--proof", "T1.py:1", "--quote", "withdraw = 'done'", "--preview", message="未归档")
        self.assertEqual(self.approved(*link)["context"], 1)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")

    def consecutive_repair(self):
        self.use_prefix(LifecycleTest.start)
        self.params["files"] = ["T1.py", "extra.py"]
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", self.defect("B1"))
        first = self.create("T1", "fix", {}, more=("--bug", "B1"))["request"]
        old, thread = first, "t" + str(self.n)
        for name in ("second", "third"):
            self.threads[thread].update(status="failed")
            progress = dict(task="T1", request=old["id"], version=old["version"], detail="补校验", remaining="补读回",
                            files=[*self.code(value=name)["files"], self.file("extra.py", "校验门店")])
            path = name + ".json"
            self.file(path, json.dumps(progress))
            stop = ("dispatch", "T1", "fix", "--round", 1, "--request", old["id"], "--action", "stopped",
                    "--progress", path)
            self.assertEqual(self.cmd(*stop)["effect"], "blocked")
            before = self.snapshot()
            self.assertEqual(self.cmd(*stop)["effect"], "ignore")
            self.assertEqual(self.snapshot(), before)
            retry = ("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--previous", old["id"], "--request")
            self.reject(*retry, name, "--bug", "B2", message="不得变更")
            with patch.dict(self.auth, clear=True):
                self.reject(*retry, name, message="本人决定")
            opened = self.cmd(*retry, name)
            self.assertEqual((opened["effect"], opened["request"]["batch"]), ("create", first["batch"]))
            before = self.snapshot()
            for alias in (name, "duplicate"):
                replayed = self.cmd(*retry, alias)
                self.assertEqual((replayed["effect"], replayed["request"]["id"]), ("lookup", name))
            self.assertEqual(self.snapshot(), before)
            old, thread = opened["request"], "fix-" + name
            self.threads[thread] = dict(thread=thread, parent="main", status="completed", role="lw-bugfix",
                                        isolation="fork_turns=none", created=self.creation(opened))
            self.dispatch("T1", "fix", request=name, action="created", more=("--thread", thread))
        return opened

    def finish_consecutive_repair(self):
        opened = self.use_prefix(LifecycleTest.consecutive_repair)
        fixed = dict(self.code(value="done"), rootCause="缺少读回", fixedAt=datetime.now(timezone.utc).isoformat())
        fixed["files"].append(self.file("extra.py", "核对校验结果"))
        self.threads["fix-third"]["answer"] = {**opened["template"], "report": fixed}
        args = ("dispatch", "T1", "fix", "--round", 1, "--request", "third", "--action")
        self.assertEqual(self.cmd(*args, "receipt", data=fixed)["effect"], "relay")
        self.assertEqual(self.cmd(*args, "ack")["effect"], "advance")
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "补测跨店", "retested": ["B1"]})

    def finish_cancelled_takeovers(self):
        self.use_prefix(LifecycleTest.review_prefix)
        self.stage("pre", self.defect("B1"))
        first = self.create("T1", "fix", {}, more=("--bug", "B1"))["request"]
        self.threads["t" + str(self.n)]["status"] = "failed"
        original = dict(task="T1", request=first["id"], version=first["version"], detail="已写入", remaining="补读回",
                        files=self.code(value="partial")["files"])
        self.file("partial.json", json.dumps(original))
        self.dispatch("T1", "fix", request=first["id"], action="stopped", more=("--progress", "partial.json"))
        paused = self.model()["tasks"][0]
        self.approved("defer", "T1", "--round", 1, "--reason", "设备", "--next", "按原批次补读回")
        self.file("partial.json", json.dumps(original) + " ")
        self.reject("reopen", "T1", "--round", 1, "--preview", message="原件已变化")
        self.file("partial.json", json.dumps(original))
        self.approved("reopen", "T1", "--round", 1)
        self.assertEqual(self.model()["tasks"][0], paused)
        opened = self.dispatch("T1", "fix", request="a1", action="retry", more=("--previous", first["id"]))
        for index in range(1, 4):
            old, name = "a" + str(index), "a" + str(index + 1)
            thread = "cancel-" + old
            self.threads[thread] = dict(thread=thread, parent="main", role="lw-bugfix", status="cancelled",
                                        isolation="fork_turns=none", created=self.creation(opened))
            self.dispatch("T1", "fix", request=old, action="stopped", more=("--thread", thread))
            args = ("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--previous", old, "--request", name)
            path = old + "-recovery.json"
            proof = dict(task="T1", request=old, version=first["version"], detail="已验证宿主恢复 " + old)
            self.file(path, json.dumps(dict(proof, request="other")))
            self.reject(*args, "--progress", path)
            self.file(path, json.dumps(proof))
            opened = self.cmd(*args, "--progress", path)
            self.assertEqual(opened["effect"], "create")
            self.assertNotEqual(self.cmd(*args, "--progress", path)["effect"], "create")
            self.assertEqual(len(self.model()["tasks"][0]["batches"]), 1)
        thread = "fix-restored"
        self.threads[thread] = dict(thread=thread, parent="main", role="lw-bugfix", status="completed",
                                    isolation="fork_turns=none", created=self.creation(opened))
        self.dispatch("T1", "fix", request=name, action="created", more=("--thread", thread))
        fixed = dict(self.code(value="done"), rootCause="未读回", fixedAt=datetime.now(timezone.utc).isoformat())
        self.threads[thread]["answer"] = {**opened["template"], "report": fixed}
        self.dispatch("T1", "fix", request=name, action="receipt", data=fixed)
        self.dispatch("T1", "fix", request=name, action="ack")
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "跨店", "retested": ["B1"]})
        self.stage("archive-requirement", DUAL, "R17")
        archive = ("archive", "R17", "requirement", "--revision", 1)
        self.permit(*archive)
        batch, = self.model()["tasks"][0]["batches"]
        self.assertEqual((batch["resumedBy"], batch["executor"], batch["status"]), (name, thread, "verified"))
        return archive

    def test_cancelled_takeovers_recheck_recovery_and_preserve_one_charged_batch(self):
        archive = self.finish_cancelled_takeovers()
        for path in ("partial.json", "a1-recovery.json", "a2-recovery.json", "a3-recovery.json"):
            text = (self.root / path).read_text()
            self.file(path, text + " ")
            self.reject(*archive)
            self.file(path, text)
        with patch.dict(self.threads["cancel-a1"], status="active"):
            self.reject(*archive)
        self.cmd(*archive)

    def test_uncreated_repair_needs_its_own_recovery_before_another_attempt(self):
        self.use_prefix(LifecycleTest.review_prefix)
        self.stage("pre", self.defect("B1"))
        args = ("dispatch", "T1", "fix", "--round", 1)
        opened = self.cmd(*args, "--request", "launch1", "--action", "open", "--bug", "B1")
        for i in (1, 2, 3):
            key = "launch" + str(i)
            event = dict(type="collabAgentToolCall", tool="spawnAgent", id="failed" + key, senderThreadId="main",
                         prompt=opened["marker"], status="failed", receiverThreadIds=[], agentsStates={})
            self.events.setdefault("main", []).append(("spawn-" + key, event))
            self.cmd(*args, "--request", key, "--action", "uncreated")
            action = (*args, "--request", "launch" + str(i + 1), "--action", "retry", "--previous", key)
            if i == 1:
                progress = "plan.md"
            else:
                progress = key + ".json"
                proof = dict(task="T1", request=key, version=opened["request"]["version"], detail="已核对可用会话")
                self.file(progress, json.dumps(proof))
                self.reject(*action, "--progress", "plan.md")
                with patch.dict(self.auth, clear=True):
                    self.reject(*action, "--progress", progress, message="本人决定")
            opened = self.cmd(*action, "--progress", progress)
            self.assertEqual(opened["effect"], "create")
            self.assertFalse(self.model()["tasks"][0].get("batches"))
        thread = "finally-loaded"
        self.threads[thread] = dict(thread=thread, parent="main", role="lw-bugfix", status="active",
                                    isolation="fork_turns=none", created=self.creation(opened))
        self.dispatch("T1", "fix", request="launch4", action="created", more=("--thread", thread))
        batch, = self.model()["tasks"][0]["batches"]
        self.assertEqual((batch["request"], batch["executor"]), ("launch4", thread))

    def test_repair_chain_blocks_stalled_reverted_or_detached_writes(self):
        opened = self.use_prefix(LifecycleTest.consecutive_repair)
        self.threads["fix-third"]["status"] = "failed"
        stopped = ("dispatch", "T1", "fix", "--round", 1, "--request", "third", "--action", "stopped")
        self.cmd(*stopped)
        retry = ("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--previous", "third",
                 "--progress", "again.json", "--request")
        for value in ("third", "second", "fourth"):
            files = [self.file("extra.py", "校验门店"), *self.code(value=value)["files"]]
            progress = dict(task="T1", request="third", version=opened["request"]["version"],
                            files=files, detail="改描述与清单顺序", remaining="复核")
            self.file("again.json", json.dumps(progress))
            if value in ("third", "second"):
                self.reject(*stopped, "--progress", "again.json", message="可核实进展")
                self.reject(*retry, "fourth", message="可核实进展")
                continue
            self.reject(*retry, "second", message="新.*请求号")
            self.file("again.json", json.dumps(dict(progress, files=files[1:])))
            self.reject(*retry, "fourth", message="遗漏")
            self.file("again.json", json.dumps(progress))
            self.reject(*retry, "fourth", "--bug", "B2", message="不得变更")
            self.assertEqual(self.cmd(*retry, "fourth")["effect"], "create")
        model = self.model()
        task = model["tasks"][0]
        rows = task["dispatches"]
        first = task["batches"][0]["request"]
        self.assertEqual(len(task["batches"]), 1)
        with patch.dict(rows["third"], previous="third", next="third"), self.assertRaisesRegex(ValueError, "回环"):
            self.tools["validate"](model)
        for row, edit in ((rows["second"], {"previous": "third"}), (rows["third"], {"previous": first}),
                          (rows[first], {"next": "third"}), (rows["fourth"], {"progress": "wrong"}),
                          (rows["second"]["batch"], {"bugs": ["B2"]}), (task["batches"][0], {"resumedBy": first})):
            with patch.dict(row, edit), self.assertRaises(ValueError):
                self.tools["validate"](model)

    def test_consecutive_repair_rechecks_all_progress_and_terminal_proofs_at_archive(self):
        self.finish_consecutive_repair()
        task = self.model()["tasks"][0]
        batch, = task["batches"]
        self.assertEqual((batch["resumedBy"], batch["executor"], batch["status"]), ("third", "fix-third", "verified"))
        self.stage("archive-requirement", DUAL, "R17")
        archive = ("archive", "R17", "requirement", "--revision", 1)
        self.permit(*archive)
        for path in ("second.json", "third.json"):
            old = (self.root / path).read_text()
            self.file(path, old + " ")
            gate = self.cmd("resume", "T1")["gate"]
            self.assertEqual(gate["status"], "paused")
            self.assertIn("原件已变化", gate["reason"])
            self.assertIn("恢复记录时的版本", gate["reason"])
            self.assertNotIn("草案", gate["reason"])
            self.assertIn(path, gate["reason"])
            self.reject(*archive, message=path)
            self.file(path, old)
            self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        for key in (batch["request"], "second"):
            with patch.dict(self.threads[task["dispatches"][key]["executor"]], status="active"):
                self.reject(*archive, message="终态不明")
        self.cmd(*archive)
        self.cmd("check")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_fix_proxy_and_replacement_recheck_approval_and_overlapping_batches(self):
        self.use_prefix(LifecycleTest.review_prefix)
        self.stage("pre", self.defect("B0"))
        self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "漏校验", "fixedAt": AT},
                   more=("--bug", "B0"))
        self.stage("pre", PASS)
        failed = {**self.observations(), **self.defect("B1")}
        failed["observations"][0].update(verdict="fail", **outcome(WITHDRAWN, DENIED))
        failed["bugs"].extend(self.defect("B2")["bugs"])
        self.stage("test", failed)
        owner = "t" + str(self.n)
        args = ("dispatch", "T1", "fix", "--round", 1)
        direct = ("--owner", owner, "--owner-role", "lw-tester")
        first = self.cmd(*args, "--request", "fix", "--action", "open", "--bug", "B1", *direct)

        def failed_create(dispatcher, opened):
            event = dict(type="collabAgentToolCall", tool="spawnAgent", id="none", senderThreadId=dispatcher,
                         prompt=opened["marker"], status="failed", receiverThreadIds=[], agentsStates={})
            self.events.setdefault(dispatcher, []).append(("spawn-" + opened["request"]["id"], event))
            self.cmd(*args, "--request", opened["request"]["id"], "--action", "uncreated")

        failed_create(owner, first)
        proxy = (*args, "--request", "fix", "--action", "proxy")
        self.reject(*proxy, "--bug", "B2")
        start = next(s for s in self.auth if s.startswith("确认按方案开工"))
        approval = self.auth.pop(start)
        self.reject(*proxy, message="本人决定")
        self.auth[start] = approval
        second = self.cmd(*args, "--request", "other", "--action", "open", "--bug", "B2", *direct)
        self.reject(*proxy, message="在途修复")
        failed_create(owner, second)
        proxied = self.cmd(*proxy)
        self.assertEqual(proxied["effect"], "create")
        failed_create("main", proxied)
        retry = (*args, "--request", "replacement", "--action", "retry", "--previous", "fix",
                 "--progress", "plan.md")
        self.reject(*retry, "--bug", "B2")
        replacement = self.cmd(*retry)
        self.assertEqual((replacement["effect"], replacement["request"]["batch"]),
                         ("create", first["request"]["batch"]))
        self.assertEqual(self.cmd(*retry)["effect"], "lookup")
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 1)

    def test_repair_crosses_corrected_target_only_with_its_progress_and_fresh_approvals(self):
        self.use_prefix(LifecycleTest.two_candidates_prefix)
        developer = self.model()["tasks"][0]["rounds"][0]["reviews"][-1]["receipt"]["thread"]
        self.stage("pre", self.defect("B1"))
        original = self.create("T1", "fix", {}, more=("--bug", "B1"))["request"]
        writer = self.threads["t" + str(self.n)]
        writer.pop("answer")
        writer.update(status="failed")
        partial = self.code(value="partial")
        self.stage("pre", dict(verdict="fail", kind="rule", basis="规则矛盾", issues=["跨店冲突"]), "T2")
        stopped = ("dispatch", "T1", "fix", "--round", 1, "--request", original["id"], "--action", "stopped")
        self.cmd(*stopped)
        progress = {"task": "T1", "request": original["id"], "version": original["version"],
                    "files": partial["files"], "detail": "已修改入口", "remaining": "完成读回"}
        self.file("progress.json", json.dumps(progress))
        saved = self.cmd(*stopped, "--progress", "progress.json")
        self.assertEqual(saved["request"]["written"]["source"], "progress.json")
        self.assertEqual(self.cmd(*stopped, "--progress", "progress.json"), saved)
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "限本店待审"})
        self.round = 2
        self.stage("requirements", DUAL)
        self.plan_round(authorize=False)
        resume = ("dispatch", "T1", "fix", "--round", 2, "--request", "resume", "--action", "retry",
                  "--previous", original["id"], "--progress", "progress.json")
        self.reject(*resume, message="人工决定")
        self.approved("approve", "T1", "both", "--round", 2)
        self.reject("dispatch", "T1", "develop", "--round", 2, "--action", "open", "--request", "start",
                    message="原批次")
        self.code(value="unplanned")
        self.reject(*resume, message="原件已变化")
        self.code(value="partial")
        restart = self.cmd(*resume)
        self.assertEqual((restart["effect"], restart["request"]["batch"]), ("create", original["batch"]))
        self.assertEqual(self.cmd(*resume)["effect"], "lookup")
        self.threads["new"] = dict(thread="new", role="lw-bugfix", parent="main", isolation="fork_turns=none",
                                   created=self.creation(restart), status="completed")
        self.dispatch("T1", "fix", action="created", request="resume", more=("--thread", "new"))
        fixed = {**self.code(value="done"), "rootCause": "缺少读回", "fixedAt": datetime.now(timezone.utc).isoformat()}
        self.threads["new"]["answer"] = {**restart["template"], "report": fixed}
        self.dispatch("T1", "fix", action="receipt", request="resume", data=fixed)
        self.assertEqual(self.dispatch("T1", "fix", action="ack", request="resume")["effect"], "advance")
        self.stage("pre", PASS, more=("--owner", developer, "--owner-role", "lw-developer"))
        self.stage("test", {**self.observations(), "regression": "跨店", "retested": ["B1"]})
        task = self.model()["tasks"][0]
        self.assertEqual(len(task["batches"]), 1)
        self.assertEqual(task["batches"][0]["status"], "verified")
        self.assertEqual(task["batches"][0]["resumedBy"], "resume")
        self.assertEqual(task["bugs"][0]["status"], "closed")
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 1)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def prerequisite_prefix(self):
        self.use_prefix(LifecycleTest.start)
        self.add("T0")
        self.plan_round("T0")
        self.deliver("T0")

    def test_repair_resumes_against_reconfirmed_dependency_without_reusing_its_old_proof(self):
        self.use_prefix(LifecycleTest.prerequisite_prefix)
        self.params["dependencies"] = ["T0"]
        self.plan_round()
        self.stage("develop", self.code())
        developer = "t" + str(self.n)
        self.stage("pre", self.defect("B1"))
        original = self.create("T1", "fix", {}, more=("--bug", "B1"))["request"]
        writer = self.threads["t" + str(self.n)]
        writer.pop("answer")
        writer["status"] = "failed"
        partial = self.code(value="partial")
        problem = deepcopy(DUAL)
        problem["logic"].update(verdict="fail", issues=["缺少越权处理"])
        self.stage("requirements", problem, "R17")
        stop = ("dispatch", "T1", "fix", "--round", 1, "--request", original["id"], "--action", "stopped")
        self.cmd(*stop)
        edit = ("draft", "R17", "--revision", 1)
        corrected = {**self.target, "detail": "限本店待审", "acceptance": [CASE["rule"], "已审拒绝"]}
        self.reject(*edit, data=corrected, message="进展|已写范围")
        self.file("progress.json", json.dumps(dict(task="T1", request=original["id"], version=original["version"],
                                                   files=partial["files"], detail="已改入口", remaining="补读回")))
        self.cmd(*stop, "--progress", "progress.json")
        self.cmd(*edit, data=corrected)
        self.round = 2
        self.stage("requirements", DUAL)
        self.reject("prepare", "T1", "--round", 2, data={**self.params, "acceptance": ["已审拒绝"]},
                    message="验收条件")
        self.params["acceptance"] = [CASE["rule"]]
        self.plan_round(authorize=False)
        self.reject("approve", "T1", "both", "--round", 2, "--preview", message="前置任务")
        del self.params["dependencies"]
        self.plan_round("T0")
        self.deliver("T0")
        self.approved("approve", "T1", "both", "--round", 2)
        args = ("dispatch", "T1", "fix", "--round", 2, "--request", "resume")
        retry = (*args, "--action", "retry", "--previous", original["id"])
        with patch.dict(writer, status="active"):
            self.reject(*retry, message="终态不明")
        self.reject(*retry, "--bug", "B2")
        new = self.cmd(*retry)
        self.assertEqual(new["request"]["version"], original["version"])
        self.threads["resume"] = dict(thread="resume", role="lw-bugfix", parent="main", isolation="fork_turns=none",
                                      created=self.creation(new), status="completed")
        created = (*args, "--action", "created", "--thread", "resume")
        start = next(s for s in self.auth if s.startswith("确认按方案开工 ") and " T1 " in s and "目标2" in s)
        saved = self.auth.pop(start)
        self.reject(*created, message="本人决定")
        self.auth[start] = saved
        self.cmd(*created)
        fixed = {**self.code(value="fixed"), "rootCause": "缺少读回", "fixedAt": datetime.now(timezone.utc).isoformat()}
        self.threads["resume"]["answer"] = {**new["template"], "report": fixed}
        self.cmd(*args, "--action", "receipt", data=fixed)
        self.cmd(*args, "--action", "ack")
        self.stage("pre", PASS, more=("--owner", developer, "--owner-role", "lw-developer"))
        self.stage("test", {**self.observations(), "regression": "重验关联项", "retested": ["B1"]})
        task, dependency = self.model()["tasks"]
        for index, rd in enumerate(task["rounds"]):
            self.assertEqual(rd["dependencyProof"]["T0"], dependency["rounds"][index]["delivery"]["sha256"])
        self.assertEqual(len(task["batches"]), 1)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_changed_dependency_settles_loaded_repair_once_in_either_creation_order(self):
        check_repair_orders(self, takeover=False, stopped=False, swap=True)

    def test_unchanged_dependency_settles_loaded_continuation_in_either_creation_order(self):
        check_repair_orders(self, takeover=True, stopped=False, swap=False)

    def test_previous_draft_cannot_become_valid_when_the_successor_writes_its_claimed_bytes(self):
        check_repair_orders(self, takeover=True, stopped=False, swap=True, old_draft=True)

    def loaded_repair_prefix(self):
        self.use_prefix(LifecycleTest.prerequisite_prefix)
        self.params = dict(self.params, dependencies=["T0"], files=["T1.py", "new.py"])
        self.plan_round()
        self.stage("develop", self.code())
        failure = self.defect("B1")
        failure["bugs"][0].update(self.file("bug-source.txt", "缺少读回"))
        self.stage("pre", failure)

    def check_loaded_repair(self, takeover, early, stopped, *, swap=True, old_draft=False):
        base = self.params
        self.use_prefix(LifecycleTest.loaded_repair_prefix)
        if takeover:
            original = self.create("T1", "fix", {}, more=("--bug", "B1"))["request"]
            prior_writer = self.threads["t" + str(self.n)]
            prior_writer["status"] = "completed" if old_draft else "failed"
            partial = self.code(value="partial")
            first = [*partial["files"], self.file("new.py", "partial")]
            if old_draft:
                # The old draft claims C while the only actual progress is B.
                # C first appears on disk when the authorized successor writes it.
                claimed = [dict(source="T1.py", sha256=sha("withdraw = 'latest'")),
                           dict(source="new.py", sha256=sha("latest"))]
                prior_writer["answer"]["report"] = dict(partial, candidate="latest", files=claimed,
                                                         rootCause="缺少读回", fixedAt=datetime.now(timezone.utc).isoformat())
            prior = json.dumps(dict(task="T1", request=original["id"], version=original["version"],
                                    detail="增加文件", remaining="读回", files=first))
            self.file("first.json", prior)
            closed = self.dispatch("T1", "fix", action="stopped", more=("--progress", "first.json"))["request"]
            before = self.cmd("resume", "T1")
            self.assertEqual(before["gate"]["status"], "paused")
            self.assertIn("原批次", before["gate"]["next"])
            self.file("bug-source.txt", "记录已变")
            self.assertIn("bug-source.txt", self.cmd("resume", "T1")["gate"]["reason"])
            self.reject("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--request", "writer",
                        "--previous", original["id"], message="bug-source.txt")
            self.file("bug-source.txt", "缺少读回")
            self.assertEqual(self.cmd("resume", "T1"), before)
            opened = self.dispatch("T1", "fix", request="writer", action="retry", more=("--previous", original["id"]))
        else:
            opened = self.dispatch("T1", "fix", request="writer", more=("--bug", "B1"))
            original = opened["request"]
        self.assertEqual(opened["effect"], "create")
        writer = self.threads["child"] = dict(thread="child", parent="main", role="lw-bugfix",
                                               created=self.creation(opened), isolation="fork_turns=none",
                                               status="cancelled" if stopped else "completed")
        request = ("dispatch", "T1", "fix", "--round", 1, "--request", "writer")
        created = (*request, "--action", "created", "--thread", "child")
        if early:
            self.cmd(*created)
        changed = dict(self.code(value="latest"), rootCause="缺少读回", fixedAt=datetime.now(timezone.utc).isoformat())
        changed["files"].append(self.file("new.py", "latest"))
        if not stopped:
            writer["answer"] = {**opened["template"], "report": changed}
        if takeover:
            if old_draft:
                old_report = prior_writer["answer"]["report"]
                self.assertEqual(dict(old_report, fixedAt=changed["fixedAt"]), changed)
                self.assertLess(old_report["fixedAt"], changed["fixedAt"])
            retry = (*request, "--action", "retry", "--previous", original["id"])
            self.assertEqual(self.cmd(*retry)["effect"], "lookup")
            self.assertEqual(self.dispatch("T1", "fix", request=original["id"], action="receipt",
                                           data=changed)["effect"], "ignore")
            current = self.cmd("resume", "T1")["gate"]
            self.assertEqual(current["status"], "paused")
            self.assertIn("续单 writer", current["reason"])
            self.assertNotIn("原件已变化", current["reason"])
            self.assertIn("最新交稿", current["next"])
        child = self.params
        if swap:
            self.round = 2
            self.params = base
            self.plan_round("T0")
            self.deliver("T0")
            self.params = child
        if not early:
            self.reject(*request, "--action", "created", "--thread", "wrong", message="未知独立会话")
            start = next(s for s in self.auth if s.startswith("确认按方案开工 ") and " T1 " in s)
            auth = self.auth.pop(start)
            self.reject(*created, message="本人决定")
            self.auth[start] = auth
            if takeover:
                self.file("first.json", "{}")
                self.reject(*created, message="原件已变化")
                self.file("first.json", prior)
            self.assertEqual(self.cmd(*created)["request"].get("stale", False), swap)
        self.assertEqual(self.cmd(*created)["effect"], "lookup")
        registered = self.model()["tasks"][0]
        self.assertEqual(len(registered["batches"]), 1)
        batch = registered["batches"][0]
        self.assertEqual((batch["request"], batch["executor"]), (original["id"], "child"))
        self.assertEqual(batch.get("resumedBy"), "writer" if takeover else None)
        if takeover:
            self.assertEqual(registered["dispatches"][original["id"]]["written"],
                             registered["dispatches"]["writer"]["progressSource"])
            self.assertEqual(registered["dispatches"][original["id"]], dict(closed, next="writer"))
            self.assertEqual((self.root / "first.json").read_text(), prior)
        self.assertEqual((self.root / "new.py").read_text(), "latest")
        self.assertEqual(self.cmd(*created)["request"]["state"], "running")
        self.assertEqual(self.model()["tasks"][0], registered)
        self.reject("prepare", "T1", "--round", 2, data=child, message="在途修复")
        if stopped:
            progress = dict(task="T1", request="writer", version=original["version"],
                            detail="补读回", remaining="复核", files=changed["files"])
            stop = (*request, "--action", "stopped", "--progress", "last.json")
            if takeover:
                self.file("last.json", json.dumps(dict(progress, files=changed["files"][:1])))
                self.reject(*stop, message="遗漏")
                self.file("last.json", json.dumps(dict(progress, files=first)))
                self.reject(*stop, message="原件已变化")
                self.file("last.json", json.dumps(dict(progress, files=[*changed["files"], self.proof])))
                self.reject(*stop, message="越界")
            self.file("last.json", json.dumps(progress))
            failed = self.cmd(*stop)
            self.assertEqual((failed["request"]["state"], failed["effect"]), ("failed", "blocked"))
            self.assertEqual(failed["request"]["written"]["source"], "last.json")
            if takeover:
                gate = self.cmd("resume", "T1")["gate"]
                self.assertEqual(gate["status"], "paused")
                if not swap:
                    self.reject("prepare", "T1", "--round", 2, data=child, message="在途修复")
                    self.assertIn("已核实最新进展", gate["reason"])
                    self.assertIn("retry --previous writer", gate["next"])
                    self.file("last.json", "{}")
                    self.assertIn("last.json", self.cmd("resume", "T1")["gate"]["reason"])
                    self.file("last.json", json.dumps(progress))
                    self.file("new.py", "tampered")
                    self.assertIn("new.py", self.cmd("resume", "T1")["gate"]["reason"])
                    self.file("new.py", "latest")
                    self.assertEqual(self.cmd("resume", "T1")["gate"], gate)
                    retry = ("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--request", "another",
                             "--previous", "writer")
                    self.assertEqual(self.cmd(*retry)["effect"], "create")
                    self.assertEqual(self.cmd(*retry)["effect"], "lookup")
                else:
                    self.reject("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--request", "another",
                                "--previous", "writer", message="前置交付")
            if swap:
                self.plan_round(authorize=False)
                retry = ("dispatch", "T1", "fix", "--round", 2, "--request", "next",
                         "--action", "retry", "--previous", "writer")
                self.reject(*retry, message="人工决定")
                self.approved("approve", "T1", "both", "--round", 2)
                before = self.cmd("resume", "T1")
                self.assertEqual(before["gate"]["status"], "verified")
                self.file("last.json", "{}")
                invalid = self.cmd("resume", "T1")
                self.assertEqual(invalid["status"], before["status"])
                self.assertEqual(invalid["gate"]["status"], "paused")
                self.assertIn("last.json", invalid["gate"]["reason"])
                self.reject(*retry, message="已写进展")
                self.file("last.json", json.dumps(progress))
                self.assertEqual(self.cmd("resume", "T1"), before)
                self.assertEqual(self.cmd(*retry)["request"]["batch"], original["batch"])
                self.assertEqual(self.cmd(*retry)["effect"], "lookup")
                self.assertIn("续单", self.cmd("resume", "T1")["gate"]["reason"])
        else:
            self.reject(*request, "--action", "stopped", message="已有匹配")
            self.reject(*request, "--action", "receipt", data=dict(changed, files=[*changed["files"], self.proof]),
                        message="批准范围")
            self.assertEqual(self.cmd(*request, "--action", "receipt", data=changed)["effect"], "relay")
            if not swap:
                self.assertIn("收讫", self.cmd("resume", "T1")["gate"]["next"])
            self.file("new.py", "tampered")
            if not swap:
                self.assertIn("new.py", self.cmd("resume", "T1")["gate"]["reason"])
            self.reject(*request, "--action", "ack", message="原件已变化")
            self.file("new.py", "latest")
            done = self.cmd(*request, "--action", "ack")
            self.assertEqual((done["request"]["state"], done["effect"]), ("done", "blocked" if swap else "advance"))
            self.assertEqual(self.model()["tasks"][0]["batches"][0]["status"], "recheck")
            self.assertEqual(self.cmd(*request, "--action", "ack")["effect"], "ignore")
            if swap:
                self.assertEqual(done["request"]["answer"], changed)
                self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
                self.plan_round()
                self.stage("develop", changed)
            else:
                self.assertEqual(self.model()["tasks"][0]["rounds"][0]["candidate"], changed)
                self.assertIn("独立复审", self.cmd("resume", "T1")["gate"]["next"])
                self.reject("dispatch", "T1", "test", "--round", 1, "--request", "skip", "--action", "open")
            self.stage("pre", PASS)
            self.stage("test", {**self.observations(), "regression": "核前置", "retested": ["B1"]})
            self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 1)
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 1)
        if takeover:
            self.assertEqual(self.model()["tasks"][0]["dispatches"][original["id"]], dict(closed, next="writer"))

    def test_resumed_fix_preserves_new_files_in_same_round(self):
        self.check_resumed_files(swap=False)

    def test_changed_prerequisite_alone_requires_a_fresh_round_for_the_same_charged_fix(self):
        self.check_resumed_files(swap=True)

    def check_resumed_files(self, *, swap):
        self.use_prefix(LifecycleTest.prerequisite_prefix if swap else LifecycleTest.start)
        parent = self.params
        self.params = dict(parent, files=["T1.py", "extra.py"], dependencies=["T0"] if swap else [])
        self.plan_round()
        self.stage("develop", self.code())
        developer = "t" + str(self.n)
        self.stage("pre", self.defect("B1"))
        old = self.create("T1", "fix", {}, more=("--bug", "B1"))["request"]
        previous = self.threads["t" + str(self.n)]
        previous["status"] = "failed"
        partial = self.code(value="partial")
        files = [*partial["files"], self.file("extra.py", "before takeover")]
        draft = dict(partial, rootCause="缺少读回", fixedAt=datetime.now(timezone.utc).isoformat(),
                     files=[files[0], dict(source="extra.py", sha256=sha("finished by successor"))])
        previous["answer"]["report"] = draft
        progress = json.dumps(dict(task="T1", request=old["id"], version=old["version"], files=files,
                                   detail="已加文件", remaining="补读回"))
        self.file("progress.json", progress)
        self.dispatch("T1", "fix", action="stopped", more=("--progress", "progress.json"))
        run = ("dispatch", "T1", "fix")
        resume = ("--action", "retry", "--previous", old["id"], "--request", "takeover")
        if swap:
            prepare = ("prepare", "T1", "--round", 2)
            self.reject(*prepare, data=self.params, message="在途修复|前置")
            self.round = 2
            child, self.params = self.params, parent
            self.plan_round("T0")
            self.reject(*prepare, data=child, message="前置|在途修复")
            self.deliver("T0")
            self.params = child
            self.reject(*run, "--round", 1, *resume, message="前置交付已变化")
            for change in (dict(files=["T1.py"]), dict(dependencies=[]), dict(environment="线上")):
                self.reject(*prepare, data={**self.params, **change})
            self.plan_round(authorize=False)
            self.reject(*run, "--round", 2, *resume, message="人工决定")
            self.approved("approve", "T1", "cases", "--round", 2)
            self.reject(*run, "--round", 2, *resume, message="人工决定")
            self.approved("approve", "T1", "start", "--round", 2)
            self.reject(*run, "--round", 2, "--action", "open", "--request", "new", "--bug", "B1")
            self.reject("dispatch", "T1", "develop", "--round", 2, "--action", "open", "--request", "new")
        args = (*run, "--round", self.round)
        # A valid result visible before retry must prevent issuing a successor.
        late = dict(type="agentMessage", phase="final_answer", id="late",
                    text=json.dumps(dict(previous["answer"], report=dict(draft, files=files))))
        with patch.dict(self.events, {previous["thread"]: [("late", late)]}):
            self.reject(*args, *resume, message="已有匹配")
        self.file("extra.py", "changed before retry")
        self.reject(*args, *resume, message="原件已变化")
        self.file("extra.py", "before takeover")
        new = self.cmd(*args, *resume)
        self.assertEqual((new["effect"], new["request"]["batch"]), ("create", old["batch"]))
        self.assertEqual(self.cmd(*args, *resume)["effect"], "lookup")
        self.assertEqual(self.cmd(*args, *resume[:-1], "duplicate")["request"]["id"], "takeover")
        child = self.threads["resume"] = dict(thread="resume", role="lw-bugfix", parent="main",
                                             isolation="fork_turns=none", created=self.creation(new), status="completed")
        request = (*args, "--request", "takeover")
        created = (*request, "--action", "created", "--thread", "resume")
        updated = self.file("extra.py", "finished by successor")
        with patch.dict(previous, status="cancelled"):
            self.reject(*created, message="原请求状态已变化")
            self.reject(*args, *resume, message="原请求状态已变化")
            self.assertIn("原请求状态已变化", self.cmd("resume", "T1")["gate"]["reason"])
        with patch.dict(previous["answer"], report={}):
            self.reject(*created, message="回执已变化")
            self.assertIn("回执已变化", self.cmd("resume", "T1")["gate"]["reason"])
        # A new turn after retry is historical only, even if it matches the new bytes.
        late["text"] = json.dumps(dict(previous["answer"], report=dict(draft, rootCause="迟到补充")))
        self.events[previous["thread"]] = [("late", late)]
        self.assertEqual(self.cmd(*args, *resume)["effect"], "lookup")
        self.file("progress.json", progress + " ")
        self.reject(*created, message="原件已变化")
        self.reject(*args, *resume, message="原件已变化")
        self.assertIn("progress.json", self.cmd("resume", "T1")["gate"]["reason"])
        self.file("progress.json", progress)
        self.cmd(*created)
        self.assertEqual(self.cmd(*created)["effect"], "lookup")
        fixed = dict(self.code(value="done"), rootCause="缺少读回", fixedAt=datetime.now(timezone.utc).isoformat())
        child["answer"] = {**new["template"], "report": fixed}
        receipt = (*request, "--action", "receipt")
        self.reject(*receipt, data=fixed, message="遗漏|进展")
        fixed["files"].append(files[-1])
        self.reject(*receipt, data=fixed, message="原件已变化")
        fixed["files"][-1] = updated
        self.file("progress.json", progress + " ")
        self.reject(*receipt, data=fixed, message="原件已变化")
        self.file("progress.json", progress)
        with patch.dict(previous, status="active"):
            self.reject(*receipt, data=fixed, message="终态不明")
        self.assertEqual(self.cmd(*receipt, data=fixed)["effect"], "relay")
        self.file("extra.py", "changed between receipt and ack")
        self.assertIn("extra.py", self.cmd("resume", "T1")["gate"]["reason"])
        self.reject(*request, "--action", "inspect", message="原件已变化")
        self.reject(*created, message="原件已变化")
        self.reject(*request, "--action", "ack", message="原件已变化")
        self.file("extra.py", "finished by successor")
        with patch.dict(previous["answer"], report={}):
            self.reject(*request, "--action", "ack", message="回执已变化")
        self.assertEqual(self.cmd(*request, "--action", "ack")["effect"], "advance")
        self.assertEqual(self.cmd(*args, *resume)["effect"], "ignore")
        self.stage("pre", PASS, more=("--owner", developer, "--owner-role", "lw-developer"))
        self.stage("test", {**self.observations(), "regression": "核新增文件", "retested": ["B1"]})
        task = self.model()["tasks"][0]
        self.assertEqual(len(task["batches"]), 1)
        self.assertEqual(task["batches"][0]["resumedBy"], "takeover")
        self.assertEqual(task["rounds"][-1]["candidate"]["files"], fixed["files"])
        if swap:
            original, replacement = task["rounds"]
            self.assertEqual(original["target"], replacement["target"])
            self.assertNotEqual(original["dependencyProof"], replacement["dependencyProof"])
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 1)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_no_command_or_preview_can_set_a_repair_limit(self):
        self.assertNotIn("budget", self.parser.format_help())
        before = self.snapshot()
        for args in (("budget", "T1", "--limit", 2), ("budget", "T1", "--limit", 3, "--preview")):
            with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                self.cmd(*args)
            self.assertEqual(self.snapshot(), before)

    def test_legacy_limit_and_receipt_stay_readable_but_do_not_control_work(self):
        self.use_prefix(LifecycleTest.review_prefix)
        self.stage("pre", self.defect("B1"))
        model = self.model()
        task = model["tasks"][0]
        old = dict(id="receipt-legacy", action="budget", object=task["id"], version="0", round=0,
                   decision=dict(thread="old", turn="t", item="u", sha256=sha("old")),
                   result={"from": 2, "to": 0, "used": 0, "index": 1}, recordedAt=AT)
        task.update(limit=0, budget=[{**old["result"], "receipt": old["id"]}])
        model["receipts"].append(old)
        page = self.tools["view"]()["render"](model, old_repairs=True)
        self.assertIn("修复额度已用尽", page)
        self.assertIn("剩余 0 轮", page)
        self.file(".requirements/panorama/model.json", json.dumps(model))
        self.file(".requirements/panorama/handbook.html", page)
        before = self.snapshot()
        result = self.cmd("resume", "T1")["status"]
        self.assertNotIn("remaining", result)
        self.assertEqual(result["next"], "核对缺陷范围与修复授权")
        self.assertEqual(self.snapshot(), before)
        start = next(s for s in self.auth if s.startswith("确认按方案开工 "))
        saved = self.auth.pop(start)
        self.reject("dispatch", "T1", "fix", "--round", 1, "--action", "open", "--request", "fix",
                    "--bug", "B1", message="本人决定")
        self.auth[start] = saved
        self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "漏判", "fixedAt": AT},
                   more=("--bug", "B1"))
        current = self.model()
        self.assertEqual(current["tasks"][0]["budget"], task["budget"])
        self.assertEqual(current["tasks"][0]["limit"], 0)
        self.assertIn(old, current["receipts"])
        self.assertIn("累计修复 1 批", (self.card / "handbook.html").read_text(encoding="utf8"))
        self.assertNotIn("剩余", (self.card / "handbook.html").read_text(encoding="utf8"))

    def two_fixes_prefix(self):
        self.use_prefix(LifecycleTest.review_prefix)
        for issue in ("B1", "B2"):
            self.stage("pre", self.defect(issue))
            self.stage("fix", lambda: {**self.code(value=issue), "rootCause": "漏判状态", "fixedAt": AT},
                       more=("--bug", issue))

    def test_third_main_requires_current_approval_for_third_batch(self):
        self.use_prefix(LifecycleTest.two_fixes_prefix)
        self.stage("pre", self.defect("B3"))
        for main in ("next-main", "third-main"):
            self.host["main_thread"] = lambda p, thread=main: thread
            self.auth.clear()
            self.reject("dispatch", "T1", "fix", "--round", 1, "--action", "open", "--request", "third",
                        "--bug", "B3", message="本人决定")
            self.approved("approve", "T1", "both", "--round", 1)
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 2)
        request = self.dispatch("T1", "fix", request="third", more=("--bug", "B3"))
        self.assertEqual((request["effect"], request["request"]["batch"]["index"]), ("create", 3))

    def test_uncreated_only_successor_is_checked_before_proxy(self):
        self.check_settlement_main("uncreated")

    def test_stopped_only_successor_is_checked_before_charged_takeover(self):
        self.check_settlement_main("stopped")

    def check_settlement_main(self, action):
        self.use_prefix(LifecycleTest.two_fixes_prefix)
        args = ("dispatch", "T1", "fix", "--round", 1)
        if action == "uncreated":
            self.stage("pre", PASS)
            report = {**self.observations(), **self.defect("B3")}
            report["observations"][0].update(verdict="fail", **outcome(WITHDRAWN, DENIED))
            self.stage("test", report)
            owner = "t" + str(self.n)
            original = self.cmd(*args, "--request", "third", "--action", "open", "--bug", "B3",
                                "--owner", owner, "--owner-role", "lw-tester")
            failed = dict(type="collabAgentToolCall", tool="spawnAgent", id="none", senderThreadId=owner,
                          prompt=original["marker"], status="failed", receiverThreadIds=[], agentsStates={})
            self.events[owner] = [("failed", failed)]
            retry = (*args, "--request", "third", "--action", "proxy")
            used = 2
        else:
            self.stage("pre", self.defect("B3"))
            original = self.create("T1", "fix", {}, more=("--bug", "B3"))
            self.threads["t" + str(self.n)]["status"] = "cancelled"
            row = original["request"]
            self.file("progress.json", json.dumps(dict(task="T1", request=row["id"], version=row["version"],
                                                       files=self.code(value="partial")["files"],
                                                       detail="已改入口", remaining="待回读")))
            retry = (*args, "--request", "takeover", "--action", "retry", "--previous", row["id"],
                     "--progress", "progress.json")
            used = 3
        self.host["main_thread"] = lambda p: "next-main"
        self.auth.clear()
        self.assertEqual(self.cmd(*args, "--request", original["request"]["id"], "--action", action)["effect"],
                         "blocked")
        self.host["main_thread"] = lambda p: "third-main"
        event = self.model()["tasks"][0]["dispatches"][original["request"]["id"]]["history"][-1]
        self.assertEqual(event["main"], "next-main")
        self.reject(*retry, message="本人决定")
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), used)
        self.approved("approve", "T1", "both", "--round", 1)
        self.assertEqual(self.cmd(*retry)["effect"], "create")
        self.assertEqual(self.cmd(*retry)["effect"], "lookup")
        task = self.model()["tasks"][0]
        self.assertEqual(len(task["batches"]), used)
        self.assertNotIn("budget", task)

    def test_successor_may_verify_fix_termination_but_cannot_resume_without_authorization(self):
        self.use_prefix(LifecycleTest.review_prefix)
        self.stage("pre", self.defect("B1"))
        opened = self.create("T1", "fix", {}, more=("--bug", "B1"))
        row = opened["request"]
        partial = self.code(value="partial")
        self.host["main_thread"] = lambda p: "next-main"
        self.auth.clear()
        child = self.threads["t" + str(self.n)]
        child["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "终态不明"):
            self.dispatch("T1", "fix", action="stopped")
        child["status"] = "failed"
        self.assertEqual(self.dispatch("T1", "fix", action="stopped")["effect"], "blocked")
        self.file("progress.json", json.dumps({"task": "T1", "request": row["id"], "version": row["version"],
                                               "files": partial["files"], "detail": "已改入口", "remaining": "待回读"}))
        self.reject("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--request", "new",
                    "--previous", row["id"], "--progress", "progress.json", message="本人决定")
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 1)

    def test_retest_covers_pending_defects_across_batches_and_preserves_failed_candidate(self):
        self.use_prefix(LifecycleTest.review_prefix)
        for issue in ("B1", "B2"):
            self.stage("pre", self.defect(issue))
            self.stage("fix", lambda: {**self.code(value=issue), "rootCause": "遗漏" + issue, "fixedAt": AT},
                       more=("--bug", issue))
        self.stage("pre", PASS)
        data = {**self.observations(), "regression": "双端与跨店", "retested": ["B1", "B2"]}
        self.create("T1", "test", data)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "各批缺陷"):
            self.dispatch("T1", "test", action="receipt", data={**data, "retested": ["B2"]})
        self.assertEqual(self.snapshot(), before)
        self.dispatch("T1", "test", action="receipt", data=data)
        self.dispatch("T1", "test", action="ack")
        task = self.model()["tasks"][0]
        self.assertEqual([b["status"] for b in task["batches"]], ["failed", "verified"])
        self.assertNotEqual(task["batches"][0]["verification"], task["batches"][1]["verification"])
        self.assertEqual([(b["status"], b["verification"]) for b in task["bugs"]],
                         [("closed", task["rounds"][0]["delivery"]["test"])] * 2)
        self.approved("archive", "T1", "task", "--round", 1)

    def test_failed_stage_stops_at_actual_blocker_and_old_handbook_remains_readable(self):
        self.params.update(scope=["PC", "手机"], integration="required")
        self.target.update(scope=self.params["scope"])
        self.start()
        for self.round, stage in ((1, "pre"), (2, "integration"), (3, "post"), (4, "test")):
            self.plan_round()
            self.stage("develop", self.code(value=str(self.round)))
            order = ("pre", "integration", "post", "test")
            for prior in order[:order.index(stage)]:
                self.stage(prior, self.observations() if prior == "integration" else PASS)
            failed = {"verdict": "fail", "kind": "environment", "issues": ["网络中断"], "basis": "服务不可达"}
            if stage in ("integration", "test"):
                failed["observations"] = [{**o, "verdict": "untested"} for o in self.observations()["observations"]]
            self.stage(stage, failed)
            current = self.cmd("resume", "T1")
            self.assertEqual(current["status"]["status"], "blocked")
            self.assertEqual(current["gate"]["status"], "paused")
            self.assertIn("网络中断", current["status"]["next"])
            self.assertIn("恢复环境", current["status"]["next"])
            page = self.card / "handbook.html"
            self.assertIn(current["status"]["next"], page.read_text(encoding="utf8"))
            old = self.tools["view"]()["render"](self.model(), legacy=True)
            page.write_text(old, encoding="utf8")
            self.cmd("check")
            self.assertEqual(self.cmd("resume", "T1")["status"]["next"], current["status"]["next"])
            self.assertEqual(page.read_text(encoding="utf8"), old)
            self.cmd("repair", "--revision", current["projectRevision"])
            self.assertIn(current["status"]["next"], page.read_text(encoding="utf8"))

    def source_fact(self, name="source.py"):
        self.file("fact.md", "禁止跨店撤回")
        self.file(name, "rule='禁止跨店撤回'")
        args = ("feature", "--title", "既有权限", "--source", "fact.md", "--role", "申请人",
                "--environment", "本地隔离", "--baseline", "pc@123")
        key = self.approved(*args, "--detail", "禁止跨店撤回", "--proof", name + ":1",
                            "--quote", "rule='禁止跨店撤回'")["id"]
        return args, key

    def proposed_fact(self, task):
        args, key = self.source_fact()
        change = dict(id=key, base=1, title="既有权限", detail="允许跨店撤回", source="spec.md", scope="PC",
                      role="申请人", baseline="pc@123", environment="本地隔离", task=task)
        self.target.update(detail="改为允许跨店撤回", changes=[change])
        self.start()
        return (*args, "--id", key, "--revision", 1)

    def fact_receipt(self, source, detail, name="test.json"):
        quote = json.dumps(dict(environment="本地隔离", version="pc@123", input="跨店", expected=detail, actual=detail))
        subprocess.run([sys.executable, "-B", str(SCRIPT.with_name("evidence.py")), "run", "--project", str(self.root),
                        "--output", name, "--input", source, "--", sys.executable, "-B", "-c",
                        "print(" + repr(quote) + ")"], check=True, capture_output=True)
        return ("--proof", name + ":1", "--quote", quote)

    def test_unreleased_rules_and_candidates_cannot_be_recorded_as_existing_facts(self):
        args = self.proposed_fact("T1")
        proposed = "允许跨店撤回"
        self.params["files"] = ["T1.py"]
        self.plan_round()
        fact = (*args, "--detail", proposed)
        quote = "withdraw = '允许跨店撤回'"
        self.file("draft.py", quote)
        self.reject(*fact, "--proof", "draft.py:1", "--quote", quote, "--preview", message="未归档")
        self.stage("develop", lambda: self.code("T1", proposed))
        code = ("--proof", "T1.py:1", "--quote", quote)
        assertion = self.fact_receipt("T1.py", proposed)
        for proof in (code, assertion):
            self.reject(*fact, *proof, "--preview", message="未归档")
            self.reject(*fact, *proof, message="未归档")
            self.reject("requirement", "--title", "另名条款", "--detail", proposed, "--source", "spec.md",
                        *proof, "--preview", message="未归档")
        self.assertEqual([len(f["versions"]) for f in self.model()["features"]], [1])
        self.stage("pre", PASS)
        self.stage("test", self.observations())
        self.reject(*fact, *code, "--preview", message="未归档")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        self.assertEqual(self.model()["features"][0]["versions"][-1]["detail"], proposed)
        self.approved("requirement", "--title", "另名条款", "--detail", proposed, "--source", "spec.md", *assertion)

    def test_partial_release_cannot_publish_the_deferred_rule_as_a_fact(self):
        args = self.proposed_fact("T2")
        self.add("T2")
        self.plan_round()
        self.deliver()
        self.cmd("prepare", "T2", "--round", 1, data=self.params)
        self.approved("defer", "T2", "--round", 1, "--reason", "待设计", "--next", "核对详情")
        quote = "rule='允许跨店撤回'"
        self.file("draft.py", quote)
        command = (*args, "--proof", "draft.py:1", "--quote", quote, "--detail")
        self.reject(*command, "允许跨店撤回", "--preview", message="未归档")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        for detail in (quote, "允许跨店撤回"):
            self.reject(*command, detail, "--preview", message="未归档")
            self.reject(*command, detail, message="未归档")
        self.assertEqual(len(self.model()["features"][0]["versions"]), 1)
        self.approved("reopen", "T2", "--round", 1)
        self.cmd("draft", "R17", "--revision", 1, data=dict(self.target, changes=[], detail="继续补交"))
        self.reject(*command, quote, "--preview", message="未归档")

    def test_unlisted_writer_cannot_publish_a_proposed_rule_as_a_literal_statement(self):
        args = self.proposed_fact("T1")
        self.plan_round()
        self.create("T1", "develop", lambda: self.code("T1", "允许跨店撤回"))
        quote = "withdraw = '允许跨店撤回'"
        command = (*args, "--proof", "T1.py:1", "--quote", quote, "--detail", quote)
        self.reject(*command, "--preview", message="未归档")
        self.reject(*command, message="未归档")
        unrelated = ("requirement", "--title", "另一条款", "--source", "spec.md", "--detail", quote,
                     "--quote", quote, "--proof")
        self.reject(*unrelated, "T1.py:1", "--preview", message="未归档")
        self.file("unrelated.py", quote)
        self.approved(*unrelated, "unrelated.py:1")

    def test_followup_cannot_hide_an_uncollected_delivery_from_fact_checks(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        row = self.create("T1", "develop", lambda: self.code("T1", "禁止跨店撤回"))["request"]
        thread = "t" + str(self.n)
        actor = self.threads[thread]
        args = ("requirement", "--title", "当前撤回实现", "--source", "spec.md", "--detail", "禁止跨店撤回")
        quote = ("--quote", "withdraw = '禁止跨店撤回'")
        proof = ("--proof", "T1.py:1", *quote)
        self.reject(*args, *proof, "--preview", message="未归档")
        actor["status"] = "active"
        self.reject(*args, *proof, "--preview", message="未归档")
        original = {"type": "agentMessage", "phase": "final_answer", "id": "original",
                    "text": self.tools["life"]["canonical"](actor.pop("answer"))}
        self.events[thread] = [("out", original)]
        self.events[thread].insert(0, ("followup", {"type": "userMessage", "id": "query",
            "content": [{"type": "text", "text": "请解释变更"}]}))
        self.file("independent.py", quote[1])
        independent = ("--proof", "independent.py:1", *quote)
        for origin in (proof, self.fact_receipt("T1.py", "禁止跨店撤回"), ("--source", "T1.py", *independent)):
            self.reject(*args, *origin, "--preview", message="未归档")
            self.reject(*args, *origin, message="未归档")
        self.summaries[thread] = [self.events[thread].pop()]
        self.reject(*args, *proof, "--preview", message="未归档")
        self.approved(*args, *independent)
        self.assertEqual(self.model()["tasks"][0]["dispatches"][row["id"]]["state"], "running")

    def test_changing_unreleased_file_bytes_cannot_turn_draft_into_a_fact(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        detail = "禁止跨店撤回"
        quote = "withdraw = '禁止跨店撤回'"
        args = ("requirement", "--title", "另名规则", "--detail", detail, "--source", "spec.md")
        self.file("independent.py", quote)
        independent = ("--proof", "independent.py:1", "--quote", quote)
        opened = self.create("T1", "develop", lambda: self.code("T1", detail))
        actor = self.threads["t" + str(self.n)]
        initial = (self.root / "T1.py").read_bytes()

        def check(state):
            # An editor may replace the inode, leaving the cited line unchanged.
            self.file("edit.py", quote + "\n# " + state + "\n")
            os.replace(self.root / "edit.py", self.root / "T1.py")
            proof = ("--proof", "./T1.py:1", "--quote", quote)
            for material in (proof, self.fact_receipt("T1.py", detail, state + ".json"),
                             ("--source", "T1.py", *independent)):
                with self.subTest(state=state, proof=material[1]):
                    self.reject(*args, *material, "--preview", message="未归档")
                    self.reject(*args, *material, message="未归档")
            (self.root / "T1.py").write_bytes(initial)
            self.permit(*args, *independent)

        check("已完成未核收")
        with patch.dict(actor, status="active"):
            check("追问中")
        pending = self.dispatch("T1", "develop", action="receipt", data=actor["answer"]["report"])
        check("已交稿待收讫")
        self.receive(pending)
        self.dispatch("T1", "develop", action="ack")
        self.assertEqual(self.model()["tasks"][0]["dispatches"][opened["request"]["id"]]["state"], "done")
        check("未归档")
        self.approved(*args, *independent)

    def test_later_released_change_supersedes_prior_draft_only_at_published_digest(self):
        self.start()
        for self.round in (1, 2):
            self.plan_round()
            self.deliver(candidate=self.code("T1", "旧规则" if self.round == 1 else "正式规则"))
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        args = ("requirement", "--title", "另名规则", "--source", "spec.md", "--proof", "T1.py:1")
        self.approved(*args, "--detail", "正式规则", "--quote", "withdraw = '正式规则'")
        quote = "withdraw = '旧规则'"
        self.file("T1.py", quote + "\n# 改了注释\n")
        self.reject(*args, "--title", "复用旧稿", "--detail", "旧规则", "--quote", quote,
                    "--preview", message="未归档")

    def test_fact_must_match_the_latest_formal_replacement_after_a_revised_submission(self):
        self.start()
        self.params["files"] = ["T1.py"]
        for self.round in (1, 2):
            self.plan_round()
            self.deliver(candidate=self.code("T1", "早期草稿" if self.round == 1 else "初版"))
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        self.approved("open", "--key", "T2", "--title", "修订", "--source", "spec.md", "--requirement", "R17@1")
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "正式修订"})
        self.round = 1
        self.stage("requirements", DUAL, "T2")
        self.plan_round("T2")
        self.deliver("T2", candidate=self.code("T1", "新版"))
        args = ("requirement", "--title", "另行补录", "--source", "spec.md", "--proof", "T1.py:1")
        latest = (*args, "--detail", "新版", "--quote", "withdraw = '新版'")
        self.reject(*latest, "--preview", message="未归档")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 2)
        self.approved(*latest)
        for detail in ("初版", "早期草稿"):
            self.code("T1", detail)
            self.reject(*args, "--title", "回退补录", "--detail", detail, "--quote", f"withdraw = '{detail}'",
                        "--preview", message="未归档")

    def stopped_proposal(self, stage, planned):
        self.start()
        if planned:
            self.params["files"] = ["T1.py", "rule.py"]
        self.plan_round()
        if stage == "fix":
            self.stage("develop", self.code())
            self.stage("pre", self.defect("B1"))
        self.create("T1", stage, {}, more=("--bug", "B1") if stage == "fix" else ())
        actor = self.threads["t" + str(self.n)]
        actor["status"] = "cancelled"
        del actor["answer"]
        self.code("rule", "允许跨店撤回")
        args = ("requirement", "--title", "撤回权限", "--source", "spec.md", "--detail", "允许跨店撤回",
                "--proof", "rule.py:1", "--quote", "withdraw = '允许跨店撤回'")
        self.reject(*args, "--preview", message="未归档")
        self.dispatch("T1", stage, action="stopped")
        self.reject(*args, "--preview", message="未归档")
        self.reject(*args, message="未归档")
        self.file("other.py", "rule='独立事实'")
        independent = ("requirement", "--title", "无关规则", "--source", "spec.md", "--detail", "独立事实",
                       "--proof", "other.py:1", "--quote", "rule='独立事实'")
        if planned:
            self.approved(*independent)
        else:
            self.reject(*independent, "--preview", message="写入范围")

    def test_stopped_development_needs_inventory_before_fact_registration(self):
        self.stopped_proposal("develop", False)

    def test_stopped_fix_needs_inventory_before_fact_registration(self):
        self.stopped_proposal("fix", False)

    def test_stopped_fix_blocks_its_planned_files_without_blocking_other_facts(self):
        self.stopped_proposal("fix", True)

    def test_standalone_archive_and_link_do_not_release_a_rule(self):
        feature, key = self.source_fact()
        self.file("spec.md", "允许跨店撤回")
        self.target.update(title="既有权限", detail="允许跨店撤回", acceptance=["允许跨店撤回"])
        self.design["cases"] = [{**CASE, "rule": "允许跨店撤回", "precondition": "他店待审"}]
        self.start(req=None)
        self.plan_round()
        self.deliver(candidate=dict(self.code("T1", "允许跨店撤回"), before="禁止跨店撤回", after="允许跨店撤回"))
        update = (*feature, "--id", key, "--revision", 1, "--detail", "允许跨店撤回",
                  "--proof", "T1.py:1", "--quote", "withdraw = '允许跨店撤回'")
        self.reject(*update, "--preview", message="未归档")
        self.approved("archive", "T1", "task", "--round", 1)
        self.reject(*update, "--preview", message="未归档")
        self.register()
        self.approved("link", "T1", "--requirement", "R17@0")
        self.reject(*update, "--preview", message="未归档")
        self.reject(*update, message="未归档")
        self.assertEqual(len(self.model()["features"][0]["versions"]), 1)

        self.round = 2
        self.cmd("draft", "R17", "--revision", 0, data=self.target)
        self.stage("requirements", DUAL)
        self.plan_round()
        self.deliver(candidate=dict(self.code("T1", "允许跨店撤回"), before="禁止跨店撤回", after="允许跨店撤回"))
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        self.approved(*update)
        self.assertEqual(len(self.model()["features"][0]["versions"]), 2)

    def test_unknown_write_inventory_blocks_facts_before_the_first_development_reply(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        self.n += 1
        row = self.dispatch("T1", "develop")
        thread = "t" + str(self.n)
        self.threads[thread] = dict(thread=thread, parent=row["request"]["dispatcher"], status="active",
                                    isolation="fork_turns=none", role=row["template"]["role"], created=self.creation(row))
        report = self.code("T1", "在途实现")
        self.events[thread] = [("now", {"type": "userMessage", "id": "question"})]
        args = ("requirement", "--title", "另名补录", "--detail", "在途实现", "--source", "spec.md",
                "--proof", "T1.py:1", "--quote", "withdraw = '在途实现'")
        for state in ("pending", "running"):
            if state == "running":
                self.dispatch("T1", "develop", action="created", more=("--thread", thread))
            self.reject(*args, "--preview", message="未归档")
            self.reject(*args, message="未归档")
        self.threads[thread].update(status="completed", answer={**row["template"], "report": report})
        self.reject(*args, "--preview", message="未归档")
        self.dispatch("T1", "develop", action="receipt", data=report)

    def test_active_writer_needs_consistent_originals_and_cannot_invent_a_receipt(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        row = self.create("T1", "develop", lambda: self.code("T1", "未发布"))["request"]
        thread = "t" + str(self.n)
        actor = self.threads[thread]
        actor["status"] = "active"
        answer = actor.pop("answer")
        self.events[thread] = [("current", dict(type="userMessage", id="question"))]
        self.file("independent.py", "rule='独立事实'")
        args = ("requirement", "--title", "当前撤回实现", "--source", "spec.md", "--detail", "独立事实",
                "--proof", "independent.py:1", "--quote", "rule='独立事实'")
        self.reject(*args, "--preview", message="未归档")
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", row["id"], "--action", "receipt",
                    data=answer["report"], message="回执失效")
        original = dict(type="agentMessage", phase="final_answer", id="original",
                        text=self.tools["life"]["canonical"](answer))
        self.summaries[thread] = [("out", original)]
        self.events[thread].append(("out", {**original, "text": "{}"}))
        self.reject(*args, message="原始交稿无法核对")

    def test_stopped_progress_cannot_be_used_as_an_unrelated_literal_or_test_input(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        row = self.create("T1", "develop", {})["request"]
        writer = self.threads["t" + str(self.n)]
        writer.update(status="failed")
        writer.pop("answer")
        progress = dict(task="T1", request=row["id"], version=row["version"], detail="已落盘",
                        files=self.code("T1", "未发版")["files"])
        self.file("progress.json", json.dumps(progress))
        self.dispatch("T1", "develop", action="stopped", more=("--progress", "progress.json"))
        args = ("requirement", "--title", "无关名称", "--source", "spec.md", "--detail", "未发版")
        for proof in (("--proof", "./T1.py:1", "--quote", "withdraw = '未发版'"), self.fact_receipt("T1.py", "未发版")):
            self.reject(*args, *proof, "--preview", message="未归档")
            self.reject(*args, *proof, message="未归档")

    def test_released_identical_submission_supersedes_only_earlier_unarchived_bytes(self):
        self.start()
        for self.round in (1, 2):
            self.plan_round()
            self.deliver(candidate=self.code("T1", "相同规则"))
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        args = ("requirement", "--title", "核对现状", "--source", "spec.md", "--detail", "相同规则",
                "--proof", "./T1.py:1", "--quote", "withdraw = '相同规则'")
        self.approved(*args)
        self.approved("link", "T1", "--requirement", "R17@1")
        self.cmd("draft", "R17", "--revision", 1, data=dict(self.target, detail="重新核验"))
        self.round = 3
        self.stage("requirements", DUAL)
        self.plan_round()
        self.stage("develop", self.code("T1", "相同规则"))
        self.reject(*args, "--new", "--title", "另一条款", "--preview", message="未归档")

    def test_same_value_and_name_in_an_independent_feature_context(self):
        self.proposed_fact("T1")
        self.file("prod.py", "production='允许跨店撤回'")
        self.file("prod.md", "正式管理端，区域经理")
        command = ("feature", "--new", "--title", "既有权限", "--source", "prod.md",
                   "--quote", "production='允许跨店撤回'", "--detail", "允许跨店撤回", "--proof", "prod.py:1")
        self.reject(*command, "--environment", "本地隔离", "--role", "申请人", "--baseline", "pc@123",
                    "--preview", message="未归档")
        self.reject(*command, "--environment", "生产管理端", "--role", "区域经理", "--baseline", "admin@456",
                    "--source", "./spec.md", "--preview", message="未归档")
        self.approved(*command, "--environment", "生产管理端", "--role", "区域经理", "--baseline", "admin@456")
        first, second = self.model()["features"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(len(first["versions"]), 1)

    def split_with_pin(self, part):
        _, key = self.source_fact()
        self.target.update(features=[key], scope=["PC", "服务端"])
        self.start()
        self.approved("link", "T1", "--feature", key + "@1")
        split = deepcopy(SPLIT)
        self.tools["by_id"](split["parts"], part)["files"] = ["source.py"]
        self.params.update(scope=self.target["scope"], integration="required",
                           files=[p["files"][0] for p in split["parts"]])
        self.plan_round()
        return self.dispatch("T1", "develop", request="front", data=dict(split, part="front"))

    def test_issued_part_cannot_replace_a_peers_pinned_proof_or_the_original_source(self):
        opened = self.split_with_pin("back")
        actor = self.part_writer(opened, self.code("front"))
        peer = ("dispatch", "T1", "develop", "--round", 1, "--request", "back", "--action", "open")
        for path in ("source.py", "fact.md"):
            original = (self.root / path).read_bytes()
            self.file(path, "已经换版")
            self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
            self.reject(*peer, "--preview", data={"part": "back"}, message=path)
            self.reject(*peer, data={"part": "back"}, message=path)
            (self.root / path).write_bytes(original)
        self.file("fact.md", "换版")
        self.dispatch("T1", "develop", request="front", action="receipt", data=actor["answer"]["report"])
        result = self.dispatch("T1", "develop", request="front", action="ack")
        self.assertEqual(result["effect"], "blocked")
        self.assertEqual(result["request"]["answer"], actor["answer"]["report"])

    def test_issued_part_may_replace_its_own_pinned_proof(self):
        self.part_writer(self.split_with_pin("front"), self.code("source", "新版规则"))
        back = self.dispatch("T1", "develop", request="back", data={"part": "back"})
        self.part_writer(back, self.code("back"))
        self.part_ack("front")
        self.part_summary(self.part_ack("back"))
        self.stage("pre", PASS)
        self.stage("integration", self.observations())
        self.stage("post", PASS)
        self.stage("test", self.observations())
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)

    def test_prerequisite_rechecks_the_unwritten_inputs_of_a_pinned_test(self):
        (self.root / "base").mkdir()
        self.code("base/old")
        self.code("base/other")
        proof = self.fact_receipt("base", "禁止跨店撤回")
        key = self.approved("feature", "--title", "既有权限", "--source", "spec.md", "--role", "申请人",
                            "--detail", "禁止跨店撤回", "--environment", "本地隔离", "--baseline", "pc@123", *proof)["id"]
        self.start()
        self.approved("link", "T1", "--feature", key + "@1")
        self.params["files"] = ["base/old.py"]
        self.plan_round()
        self.deliver(candidate=lambda: self.code("base/old", "新版"))
        self.add("T2")
        self.params.update(files=["T2.py"], dependencies=["T1"])
        self.plan_round("T2")
        self.code("base/other", "未授权改动")
        self.assertEqual(self.cmd("resume", "T2")["gate"]["status"], "paused")
        self.reject("dispatch", "T2", "develop", "--round", 1, "--request", "stale", "--action", "open",
                    message="前置任务 T1.*实测依据已失效")
        self.code("base/other")
        self.create("T2", "develop", lambda: self.code("T2"))
        self.file("new.py", "rule = '补充现行观察'")
        self.approved("feature", "--id", key, "--revision", 1, "--title", "既有权限", "--source", "spec.md",
                      "--role", "申请人", "--environment", "本地隔离", "--baseline", "pc@123",
                      "--proof", "new.py:1", "--quote", "rule = '补充现行观察'", "--detail", "补充现行观察")
        report = self.threads["t" + str(self.n)]["answer"]["report"]
        self.dispatch("T2", "develop", action="receipt", data=report)
        self.assertEqual(self.dispatch("T2", "develop", action="ack")["effect"], "blocked")

    def test_pinned_product_and_proof_are_checked_before_dispatch_not_after_authorized_writes(self):
        _, key = self.source_fact()
        self.target["features"] = [key]
        self.start()
        self.approved("link", "T1", "--feature", key + "@1", "--baseline", "pc@123")
        self.params["files"] = ["source.py"]
        self.plan_round()
        for path in ("fact.md", "source.py"):
            original = (self.root / path).read_bytes()
            for changed in (True, False):
                if changed:
                    self.file(path, "已变更")
                else:
                    (self.root / path).unlink()
                self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
                self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "too-early",
                            "--action", "open", message=path)
            (self.root / path).write_bytes(original)
        self.stage("develop", lambda: self.code("source", "改为核对门店"))
        self.stage("pre", PASS)
        self.stage("test", self.observations())
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_pinned_execution_receipt_must_still_match_its_inputs(self):
        self.file("old.py", "current = True")
        proof = self.fact_receipt("old.py", "禁止跨店撤回")
        key = self.approved("feature", "--title", "既有权限", "--source", "spec.md", "--role", "申请人",
                            "--detail", "禁止跨店撤回", "--environment", "本地隔离", "--baseline", "pc@123", *proof)["id"]
        self.start()
        self.approved("link", "T1", "--feature", key + "@1")
        self.plan_round()
        self.file("old.py", "current = False")
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "early", "--action", "open",
                    message="实测依据已失效")
        self.file("old.py", "current = True")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.file("test.json", "{}")
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "early", "--action", "open",
                    message="test.json")

    def released_pin_prefix(self):
        _, key = self.source_fact()
        self.target.update(features=[key])
        self.start()
        self.approved("link", "T1", "--feature", key + "@1", "--baseline", "pc@123")
        self.params["files"] = ["T1.py"]
        self.plan_round()
        self.deliver()
        self.add("T2")
        self.params["files"] = ["T2.py"]

    def test_release_and_prerequisite_recheck_pinned_source_and_proof_without_rewriting_history(self):
        self.use_prefix(LifecycleTest.released_pin_prefix)
        self.params["dependencies"] = ["T1"]
        self.plan_round("T2")
        self.deliver("T2")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        before = self.snapshot()
        for path in ("source.py", "fact.md"):
            original = (self.root / path).read_bytes()
            for changed in (False, True):
                if changed:
                    self.file(path, "允许跨店撤回")
                else:
                    (self.root / path).unlink()
                self.cmd("check")
                for key in ("T1", "T2"):
                    info = self.cmd("resume", key)
                    self.assertEqual(info["status"]["testing"], "已通过")
                    self.assertEqual(info["gate"]["status"], "paused")
                    self.assertIn(path, info["gate"]["reason"])
            (self.root / path).write_bytes(original)
            for key in ("T1", "T2"):
                self.assertEqual(self.cmd("resume", key)["gate"]["status"], "verified")
        self.assertEqual(self.snapshot(), before)

    def test_later_release_of_adopted_feature_keeps_earlier_delivery_verifiable(self):
        self.use_prefix(LifecycleTest.released_pin_prefix)
        fid = self.target["features"][0]
        self.target["changes"] = [dict(id=fid, base=1, title="既有权限", detail="同店待审可撤回",
                                       source="spec.md", scope="PC", role="申请人", baseline="pc@2",
                                       environment="本地隔离", task="T2")]
        prior = self.reopen_deferred()
        self.plan_round("T2")
        self.deliver("T2")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 2)
        model = self.model()
        original = prior["tasks"][0]
        adopted = self.tools["life"]["adopted"]
        self.assertEqual(adopted(model, original, released_requirement="R17"),
                         original["rounds"][0]["adopted"])
        with self.assertRaisesRegex(ValueError, "过期"):
            adopted(model, original)
        later = model["requirements"][0]["versions"][1]["delivery"]
        for record, field in ((later, "target"), (later, "receipt"), (model["features"][0]["versions"][1], "detail")):
            saved = record[field]
            record[field] = "失配"
            with self.assertRaises(ValueError):
                adopted(model, original, released_requirement="R17")
            record[field] = saved

        self.approved("open", "--key", "T3", "--title", "新一期", "--source", "spec.md", "--requirement", "R17@2")
        self.approved("link", "T3", "--feature", fid + "@2")
        self.round = 1
        self.target.pop("changes")
        self.cmd("draft", "R17", "--revision", 2, data={**self.target, "detail": "第三期细则"})
        self.stage("requirements", DUAL, "T3")
        self.params["files"] = ["T3.py"]
        self.plan_round("T3")
        self.deliver("T3")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 3)
        final = self.model()
        self.assertEqual(final["requirements"][0]["versions"][:2], model["requirements"][0]["versions"])
        self.assertEqual(final["tasks"][0], original)

    def test_reopened_start_and_archive_recheck_unreplaced_pins_after_preview(self):
        self.use_prefix(LifecycleTest.released_pin_prefix)
        prior = self.reopen_deferred()
        self.plan_round("T2", authorize=False)
        self.approved("approve", "T2", "cases", "--round", 2)
        start = ("approve", "T2", "start", "--round", 2)
        self.permit(*start)
        proof = self.root / "source.py"
        original = proof.read_bytes()
        proof.unlink()
        self.reject(*start, "--preview", message="source.py")
        self.reject(*start, message="source.py")
        proof.write_bytes(original)
        self.cmd(*start)
        self.deliver("T2")
        review = ("dispatch", "R17", "archive-requirement", "--round", 2, "--request", "review", "--action", "open")
        proof.unlink()
        self.reject(*review, message="source.py")
        proof.write_bytes(original)
        self.stage("archive-requirement", DUAL, "R17")
        archive = ("archive", "R17", "requirement", "--revision", 2)
        self.permit(*archive)
        self.file("fact.md", "允许跨店撤回")
        self.reject(*archive, message="fact.md")
        self.assertEqual(self.model()["requirements"][0]["versions"], prior["requirements"][0]["versions"])
        self.file("fact.md", "禁止跨店撤回")
        self.cmd(*archive)

    def test_verified_later_writer_may_replace_a_pinned_test_input_only(self):
        (self.root / "base").mkdir()
        self.code("base/old")
        self.code("base/other")
        proof = self.fact_receipt("base", "禁止跨店撤回")
        key = self.approved("feature", "--title", "既有权限", "--source", "spec.md", "--role", "申请人",
                            "--detail", "禁止跨店撤回", "--environment", "本地隔离", "--baseline", "pc@123", *proof)["id"]
        self.start()
        self.approved("link", "T1", "--feature", key + "@1")
        self.params["files"] = ["base/old.py"]
        self.plan_round()
        self.deliver(candidate=lambda: self.code("base/old", "本轮改写"))
        self.add("T2")
        self.params["files"] = ["./base/other.py"]
        prior = self.reopen_deferred()
        self.plan_round("T2")
        self.deliver("T2", candidate=lambda: self.code("./base/other", "后续交付"))
        archive = ("archive", "R17", "requirement", "--revision", 2)
        self.stage("archive-requirement", DUAL, "R17")
        self.permit(*archive)
        self.code("base/extra")
        self.reject(*archive, message="实测依据已失效")
        (self.root / "base/extra.py").unlink()
        self.code("base/other", "未经授权")
        self.reject(*archive, message="原件已变化")
        self.code("base/other", "后续交付")
        self.cmd(*archive)
        self.assertEqual(self.model()["tasks"][0], prior["tasks"][0])

    def test_start_checks_only_the_writer_that_replaced_an_archived_proof(self):
        self.use_prefix(LifecycleTest.released_pin_prefix)
        self.reopen_deferred()
        self.params["files"] = ["./source.py"]
        self.plan_round("T2")
        self.deliver("T2", candidate=lambda: self.code("./source", "已核实的接续交付"))
        writer = self.model()["tasks"][1]["rounds"][-1]["reviews"][-1]
        self.round = 1
        for key in ("T3", "T4"):
            self.approved("open", "--key", key, "--title", "独立调整", "--source", "spec.md",
                          "--requirement", "R17@1")
            self.params["files"] = [key + ".py"]
            self.plan_round(key, authorize=key == "T3")
            if key == "T3":
                self.deliver(key)
        start = ("approve", "T4", "both", "--round", 1)
        self.code("T3", "独立路径尚待复核")
        self.permit(*start)
        with patch.dict(self.threads[writer["receipt"]["thread"]], status="active"):
            self.reject(*start, message="回执失效")
        self.cmd(*start)
        self.code("T3", "1")
        self.deliver("T4")
        self.round = 2
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 2)
        # The replacement remains binding when its writer moves on to a different file.
        self.approved("link", "T2", "--requirement", "R17@2")
        self.cmd("draft", "R17", "--revision", 2, data={**self.target, "detail": "继续调整"})
        self.round = 3
        self.stage("requirements", DUAL, "T2")
        self.params["files"] = ["other.py"]
        self.plan_round("T2", authorize=False)
        start = ("approve", "T2", "both", "--round", 3)
        self.permit(*start)
        self.file("source.py", "rule='禁止跨店撤回'")
        self.reject(*start, message="source.py")
        self.code("source", "已核实的接续交付")
        self.cmd(*start)
        self.deliver("T2", candidate=lambda: self.code("other", "仅修改其他路径"))
        self.stage("archive-requirement", DUAL, "R17")
        archive = ("archive", "R17", "requirement", "--revision", 3)
        self.permit(*archive)
        self.file("source.py", "rule='禁止跨店撤回'")
        self.reject(*archive, message="source.py")
        self.code("source", "已核实的接续交付")
        self.cmd(*archive)

    def test_recurring_defect_keeps_each_releases_own_retest_and_repair(self):
        self.start()
        for self.round in (1, 2, 3):
            if self.round > 1:
                self.approved("link", "T1", "--requirement", f"R17@{self.round - 1}")
                self.cmd("draft", "R17", "--revision", self.round - 1,
                         data={**self.target, "detail": f"调整第{self.round}版的撤回条件"})
                self.stage("requirements", DUAL)
            self.plan_round(authorize=False)
            self.approved("approve", "T1", "cases", "--round", self.round)
            start = ("approve", "T1", "start", "--round", self.round)
            self.permit(*start)
            if self.round == 3:
                model = self.model()
                task = model["tasks"][0]
                self.assertEqual([b["verification"] for b in task["batches"]],
                                 [r["delivery"]["test"] for r in task["rounds"][:2]])
                with patch.dict(task["batches"][0], verification="另一份复测"):
                    flow = self.tools["life"]["Workflow"](model, self.root, self.host)
                    with self.assertRaisesRegex(ValueError, "逐项复测"):
                        flow.check_release_before_start(task, task["rounds"][-1])
                original = task["rounds"][0]["reviews"][-1]
                with patch.dict(self.threads[original["receipt"]["thread"]], status="active"):
                    self.reject(*start, message="回执失效")
                self.cmd(*start)
                self.deliver()
            else:
                self.cmd(*start)
                self.stage("develop", lambda: self.code(value="待修" + str(self.round)))
                bugs = ["B1", "B2"] if self.round == 1 else ["B1"]
                failure = self.defect("B1")
                failure["bugs"] = [self.defect(b)["bugs"][0] for b in bugs]
                self.stage("pre", failure)
                self.stage("fix", lambda: {**self.code(value="已修" + str(self.round)),
                                           "rootCause": "缺少校验", "fixedAt": AT},
                           more=tuple(value for b in bugs for value in ("--bug", b)))
                self.stage("pre", PASS)
                test = {**self.observations(), "regression": "跨店复核", "retested": bugs}
                self.create("T1", "test", test)
                with self.assertRaisesRegex(ValueError, "逐项复测"):
                    self.dispatch("T1", "test", action="receipt", data={**test, "retested": ["B2"]})
                self.dispatch("T1", "test", action="receipt", data=test)
                self.dispatch("T1", "test", action="ack")
            self.stage("archive-requirement", DUAL, "R17")
            self.approved("archive", "R17", "requirement", "--revision", self.round)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["release"], 3)

    def test_fact_guard_and_single_card_collision(self):
        command = ("feature", "--title", "撤回", "--source", "spec.md", "--role", "本人",
                   "--environment", "当前代码", "--baseline", "pc@1", "--detail", "待审可撤回")
        self.reject(*command, message="直写")
        self.reject(*command, "--proof", "spec.md:1", "--quote", "申请人，审核前撤回", message="代码")
        self.assertFalse(self.card.exists())
        for quote in ("return False", "unrelated()", "return '不可撤回'", "# 待审可撤回", "return False # 待审可撤回"):
            self.file("actual.py", quote)
            self.reject(*command, "--proof", "actual.py:1", "--quote", quote, "--preview", message="补录事实")
        self.assertFalse(self.card.exists())
        self.file("actual.py", "def current():\n    return '待审可撤回'")
        command += ("--proof", "actual.py:2", "--quote", "return '待审可撤回'")
        self.reject(*command, message="本人决定")
        self.assertFalse(self.card.exists())
        self.approved(*command)
        snapshot = self.snapshot()
        with self.assertRaisesRegex(ValueError, "项目全景目录"):
            self.tools["common"]["publish"]("create", self.card, self.root / "spec.md")
        self.assertEqual(snapshot, self.snapshot())

    def test_code_like_comments_and_unexecutable_literals_are_not_existing_facts(self):
        args = ("feature", "--title", "撤回", "--source", "spec.md", "--role", "申请人",
                "--environment", "代码", "--baseline", "pc@1", "--detail", "可撤回")
        for name, text, quote in (
                ("source.js", "/*\nreturn '可撤回';\n*/\nfunction current(){return '不可撤回';}", "return '可撤回';"),
                ("source.py", "note = '''\nrule = '可撤回'\n'''\nrule = '不可撤回'", "rule = '可撤回'"),
                ("source.py", "if False:\n    rule = '可撤回'\nrule = '不可撤回'", "rule = '可撤回'"),
                ("source.py", "# no function\nreturn '可撤回'", "return '可撤回'")):
            self.file(name, text)
            self.reject(*args, "--proof", name + ":2", "--quote", quote, "--preview", message="补录事实")
        self.assertFalse(self.card.exists())
        self.file("source.py", "def current():\n    return '可撤回'")
        self.approved(*args, "--proof", "source.py:2", "--quote", "return '可撤回'")
        self.assertEqual(self.model()["features"][0]["versions"][0]["detail"], "可撤回")

    def test_rebound_literals_are_not_current_existing_facts(self):
        args = ("feature", "--title", "撤回", "--source", "spec.md", "--role", "申请人",
                "--environment", "代码", "--baseline", "pc@1", "--detail", "可撤回")
        for original, line, quote in (
                ("rule = '可撤回'", 1, "rule = '可撤回'"),
                ("def rule():\n    return '可撤回'", 2, "return '可撤回'")):
            for later in (
                    "rule = '不可撤回'",
                    "rule = other",
                    "rule = '不可撤回' if enabled else '可撤回'",
                    "rule: str = '不可撤回'",
                    "rule += '（停用）'",
                    "rule, other = values",
                    "del rule",
                    "if enabled:\n    rule = '不可撤回'",
                    "if enabled:\n    del rule",
                    "for rule in values:\n    pass",
                    "with resource() as rule:\n    pass",
                    "try:\n    work()\nexcept Exception as rule:\n    pass",
                    "if (rule := other):\n    pass",
                    "import rule",
                    "import other as rule",
                    "from other import rule",
                    "from other import value as rule",
                    "from other import *",
                    "def rule():\n    return '不可撤回'",
                    "async def rule():\n    return '不可撤回'",
                    "class rule:\n    pass",
                    "def change():\n    global rule\n    rule = '不可撤回'\nchange()"):
                with self.subTest(original=original, later=later):
                    self.file("source.py", original + "\n" + later)
                    proof = (*args, "--proof", f"source.py:{line}", "--quote", quote)
                    self.reject(*proof, "--preview", message="补录事实")
                    self.reject(*proof, message="补录事实")
                    self.assertFalse(self.card.exists())

    def test_current_literal_survives_unrelated_bindings(self):
        args = ("feature", "--title", "撤回", "--source", "spec.md", "--role", "申请人",
                "--environment", "代码", "--baseline", "pc@1", "--detail", "可撤回")
        self.file("source.py", "rule = '不可撤回'\n"
                               "rule = '可撤回'\n"
                               "other = rule\n"
                               "def unrelated():\n"
                               "    rule = '不可撤回'\n"
                               "    return rule\n"
                               "items = [rule for rule in values]")
        self.approved(*args, "--proof", "source.py:2", "--quote", "rule = '可撤回'")
        model = self.model()
        self.assertEqual(len(model["features"][0]["versions"]), 1)
        self.assertEqual(model["features"][0]["versions"][0]["detail"], "可撤回")
        self.assertEqual(len(model["receipts"]), 1)

    def test_same_authorization_concurrency_and_interrupted_publication(self):
        args = ("open", "--title", "申请", "--source", "文档")
        self.permit(*args)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            result = list(pool.map(lambda _: self.cmd(*args), range(2)))
        self.assertEqual(result[0], result[1])
        self.assertEqual(len(self.model()["receipts"]), 1)
        second = ("open", "--title", "后端", "--source", "另一项")
        self.permit(*second)
        common = self.tools["common"]
        atomic = common["atomic"]

        def crash(path, value):
            if path.name == "handbook.html":
                raise OSError("模拟中断")
            atomic(path, value)

        with patch.dict(common, atomic=crash), self.assertRaisesRegex(OSError, "模拟中断"):
            self.cmd(*second)
        self.reject("check", message="repair")
        self.cmd("repair", "--revision", 2)
        self.assertEqual(self.cmd(*second)["projectRevision"], 2)
        self.assertEqual(len(self.model()["receipts"]), 2)
        self.cmd("check")

    def test_dispatch_publication_retries_only_when_no_instruction_was_released(self):
        self.use_prefix(LifecycleTest.review_prefix)
        self.stage("pre", self.defect("B1"))
        command = ("dispatch", "T1", "fix", "--round", 1, "--request", "repair")
        issue = (*command, "--action", "open", "--bug", "B1")
        before = self.model()
        common = self.tools["common"]
        atomic = common["atomic"]

        def crash(path, value):
            if path.name == fail_on and not attempts:
                attempts.append(path.name)
                if after:
                    atomic(path, value)
                raise OSError("写入中断")
            atomic(path, value)

        for fail_on in ("handbook.html", "model.json"):
            for after in (False, True):
                attempts = []
                with patch.dict(common, atomic=crash), self.assertRaisesRegex(OSError, "写入中断"):
                    self.cmd(*issue)
                self.assertEqual(self.model(), before)
                self.cmd("repair", "--revision", before["revision"])
                self.cmd("check")
        opened = self.cmd(*issue)
        self.assertEqual(opened["effect"], "create")
        self.assertEqual(self.cmd(*issue)["effect"], "lookup")
        self.reject(*command, "--action", "uncreated", message="未创建证据")
        self.assertFalse(self.model()["tasks"][0].get("batches"))
        self.threads["writer"] = dict(thread="writer", role="lw-bugfix", parent="main", status="active",
                                      isolation="fork_turns=none", created=self.creation(opened))
        register = (*command, "--action", "created", "--thread", "writer")
        fail_on, after, attempts = "handbook.html", False, []
        with patch.dict(common, atomic=crash), self.assertRaisesRegex(OSError, "写入中断"):
            self.cmd(*register)
        charged = self.model()
        self.assertEqual(len(charged["tasks"][0]["batches"]), 1)
        self.cmd("repair", "--revision", charged["revision"])
        self.assertEqual(self.cmd(*register)["effect"], "lookup")
        self.assertEqual(self.cmd(*issue)["effect"], "lookup")
        self.assertEqual(self.model(), charged)

    def test_dismissed_cases_need_a_new_designer_reviewer_and_approval(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        prior = self.model()["tasks"][0]["rounds"][0]["approvals"]
        revise = ("revise", "T1", "cases", "--round", 1)
        original = self.cmd(*revise)
        self.assertEqual(self.cmd(*revise), original)
        self.reject("approve", "T1", "cases", "--round", 1)
        self.stage("design", self.design)
        before = self.snapshot()
        self.assertEqual(self.cmd(*revise)["generation"], 2)
        self.assertEqual(before, self.snapshot())
        failed = {"verdict": "fail", "basis": "少了跨店", "issues": ["缺反例"], "kind": "revision"}
        self.stage("cases", failed)
        self.reject("approve", "T1", "both", "--round", 1, message="用例未独立通过")
        self.cmd("revise", "T1", "cases", "--round", 1, "--generation", 2)
        self.stage("design", {**self.design, "version": "c2"})
        self.assertIn("只读审用例", self.cmd("resume", "T1")["status"]["next"])
        self.reject(*revise, "--generation", 4, message="稿次冲突")
        self.stage("cases", PASS)
        self.reject("approve", "T1", "cases", "--round", 1, message="本人决定")
        self.approved("approve", "T1", "cases", "--round", 1)
        after = self.model()["tasks"][0]["rounds"][0]["approvals"]
        self.assertNotEqual(after["cases"], prior["cases"])
        self.assertEqual(after["start"], prior["start"])
        self.deliver()

    def test_plan_revision_survives_parallel_replay_and_late_old_request(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        args = ("revise", "T1", "plan", "--round", 1, "--generation", 1)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            first, second = pool.map(lambda _: self.cmd(*args), range(2))
        self.assertEqual(first, second)
        self.stage("plan", {**self.plan, "version": "p2"})
        self.approved("approve", "T1", "start", "--round", 1)
        before = self.snapshot()
        self.cmd(*args)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.model()["tasks"][0]["rounds"][0]["plan"]["version"], "p2")

    def test_resubmitted_design_needs_review_in_either_author_order(self):
        self.use_prefix(LifecycleTest.approved_prefix)
        for generation, order in enumerate((("design", "plan"), ("plan", "design")), 1):
            for kind in ("cases", "plan"):
                self.cmd("revise", "T1", kind, "--round", 1, "--generation", generation)
            for stage in order:
                self.stage(stage, getattr(self, stage))
            before = self.snapshot()
            for kind in ("cases", "plan"):
                self.cmd("revise", "T1", kind, "--round", 1, "--generation", generation)
            self.assertEqual(before, self.snapshot())
            self.assertIn("只读审用例", self.cmd("resume", "T1")["status"]["next"])
            self.reject("approve", "T1", "both", "--round", 1, "--preview", message="缺少当前版本")
            page = self.card / "handbook.html"
            previous = self.tools["view"]()["render"](self.model(), legacy="lw01")
            page.write_text(previous, encoding="utf8")
            self.cmd("check")
            self.assertIn("只读审用例", self.cmd("resume", "T1")["status"]["next"])
            self.assertEqual(page.read_text(encoding="utf8"), previous)
            self.stage("cases", PASS)
            self.assertIn("等待本人确认", self.cmd("resume", "T1")["status"]["next"])
            self.approved("approve", "T1", "both", "--round", 1)

    def test_cross_session_recheck_keeps_history_and_requires_current_human_approval(self):
        self.use_prefix(LifecycleTest.delivered_prefix)
        approved = ("approve", "T1", "both", "--round", 1)
        self.auth.clear()
        self.host["main_thread"] = lambda p: "next-main"
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        lines = self.cmd(*approved, "--preview")["decisions"]
        for text in lines:
            self.auth[text] = {"thread": "next-main", "turn": "next-turn", "item": "next-id", "sha256": sha(text)}
        self.cmd(*approved)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.assertEqual(len([r for r in self.model()["receipts"] if r["action"] == "cases"]), 2)

    def test_new_main_tracks_running_review_requires_approval_and_receives_it_once(self):
        self.use_prefix(LifecycleTest.review_prefix)
        opened = self.create("T1", "pre", PASS)
        request = opened["request"]["id"]
        self.auth.clear()
        self.host["main_thread"] = lambda p: "next-main"
        before = self.snapshot()
        for action in ("unknown", "inspect"):
            self.assertEqual(self.dispatch("T1", "pre", action=action)["effect"], "lookup")
        with self.assertRaisesRegex(ValueError, "本人决定"):
            self.dispatch("T1", "pre", action="receipt", data=dict(PASS, risks=[]))
        self.assertEqual(before, self.snapshot())
        self.approved("approve", "T1", "both", "--round", 1)
        receipt = self.dispatch("T1", "pre", action="receipt", data=dict(PASS, risks=[]))
        author = opened["request"]["owner"]
        self.assertEqual(receipt["targets"], [author, "next-main"])
        self.receive(receipt)
        self.assertEqual(self.dispatch("T1", "pre", action="inspect")["ack"], receipt["ack"])
        self.assertEqual(self.dispatch("T1", "pre", action="ack")["effect"], "advance")
        self.assertEqual(self.dispatch("T1", "pre", action="ack")["effect"], "ignore")
        row = self.model()["tasks"][0]["dispatches"][request]
        self.assertEqual((row["main"], row["dispatcher"], row["receivedBy"]), ("main", author, "next-main"))
        self.assertEqual(set(row["acks"]), {author, "next-main"})
        self.stage("test", self.observations())
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_relay_after_main_change_preserves_owner_ack_and_original_request(self):
        self.add(req=None)
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.threads["pm"] = {"parent": "main", "role": "lw-pm", "thread": "pm", "status": "active",
                              "isolation": "fork_turns=none"}
        self.create("T1", "requirements", DUAL, more=("--owner", "pm", "--owner-role", "lw-pm"))
        pending = self.dispatch("T1", "requirements", action="receipt", data=DUAL)
        self.events["pm"] = [("owner-turn", dict(type="agentMessage", phase="final_answer",
                                                 id="received", text=pending["ack"]))]
        self.dispatch("T1", "requirements", action="ack", more=("--by", "owner"))
        self.host["main_thread"] = lambda p: "next-main"
        before = self.snapshot()
        with patch.dict(self.threads["t1"], answer={}), self.assertRaisesRegex(ValueError, "回执失效"):
            self.dispatch("T1", "requirements", action="inspect")
        replay = self.dispatch("T1", "requirements", action="inspect")
        self.assertEqual(replay["targets"], ["next-main"])
        self.assertEqual(replay["ack"], pending["ack"])
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.dispatch("T1", "requirements", action="ack")["effect"], "advance")
        self.assertEqual(self.dispatch("T1", "requirements", action="ack")["effect"], "ignore")
        self.cmd("prepare", "T1", "--round", 1, data=self.params)

    def test_proxy_owner_ack_reconciles_paginated_originals_before_and_after_handoff(self):
        self.add(req=None)
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        opened = self.dispatch("T1", "requirements")
        failed = ("spawn", dict(type="collabAgentToolCall", tool="spawnAgent", senderThreadId="pm",
                                id="failed", prompt=opened["marker"], status="failed",
                                agentsStates={}, receiverThreadIds=[]))
        self.events["pm"] = [failed]
        self.dispatch("T1", "requirements", action="uncreated")
        proxy = self.dispatch("T1", "requirements", action="proxy")
        self.threads["reviewer"] = dict(thread="reviewer", parent="main", role="lw-pm-review",
                                        isolation="fork_turns=none", status="completed", created=self.creation(proxy),
                                        answer={**proxy["template"], "report": DUAL})
        self.dispatch("T1", "requirements", action="created", more=("--thread", "reviewer"))
        pending = self.dispatch("T1", "requirements", action="receipt", data=DUAL)
        self.assertEqual(pending["targets"], ["pm", "main"])
        ack = dict(type="agentMessage", phase="final_answer", id="proof", text=pending["ack"])
        conflict = dict(ack, text=json.dumps(dict(request=opened["request"]["id"], received="b" * 64)))
        valid = ("owner", ack)
        check = ("dispatch", "T1", "requirements", "--round", 1, "--request", "q0", "--action")
        for brief, detail in (([("owner", conflict)], [valid]), ([valid], [("owner", conflict)]),
                              ([valid], [("owner", dict(ack, phase="commentary"))]),
                              ([], [("owner", {k: v for k, v in ack.items() if k != "phase"})]),
                              ([("older", conflict)], [valid]), ([], [valid, ("older", conflict)]),
                              ([("owner", conflict)], []), ([], [valid, valid])):
            with self.subTest(brief=brief, detail=detail):
                self.summaries["pm"], self.events["pm"] = brief, [*detail, failed]
                self.reject(*check, "inspect")
                self.reject(*check, "ack")
        self.summaries["pm"], self.events["pm"] = [valid], [failed]
        for status in ("inProgress", "interrupted", "unknown", None):
            with self.subTest(status=status), patch.dict(self.turn_status, {("pm", "owner"): status}):
                self.reject(*check, "inspect", message="收讫")
        # The original is summary-only and the author is now answering a separate question.
        self.events["pm"].insert(0, ("follow", dict(type="agentMessage", id="discussion",
                                                   phase="commentary", text="后续问题")))
        self.assertEqual(self.cmd(*check, "inspect")["targets"], ["main"])
        self.host["main_thread"] = lambda p: "next-main"
        repeat = ("again", dict(ack, id="copy"))
        self.events["pm"].insert(0, repeat)
        self.assertEqual(self.cmd(*check, "inspect")["targets"], ["next-main"])
        # An identical later copy cannot take the place of the saved original.
        self.summaries["pm"] = []
        self.reject(*check, "ack", message="收讫")
        self.events["pm"].append(valid)
        self.summaries["pm"] = [("older", conflict)]
        self.reject(*check, "ack", message="收讫")
        self.summaries["pm"].clear()
        self.assertEqual(self.cmd(*check, "ack")["effect"], "advance")
        self.assertEqual(self.cmd(*check, "ack")["effect"], "ignore")
        self.assertEqual(self.cmd(*check, "inspect")["effect"], "ignore")
        task = self.model()["tasks"][0]
        row = task["dispatches"]["q0"]
        self.assertEqual((row["acks"]["pm"]["proof"], row["receivedBy"]), ("owner/proof", "next-main"))
        self.assertEqual(len(task["drafts"][0]["reviews"]), 1)
        self.summaries["pm"] = [("owner", conflict)]
        self.reject("prepare", "T1", "--round", 1, data=self.params, message="收讫")

    def test_foreign_or_unrelated_executor_and_cross_task_receipt_are_rejected(self):
        self.register()
        self.add()
        self.add("T2")
        self.cmd("draft", "R17", "--revision", 0, data=self.target)
        first = self.dispatch("T1", "requirements")
        with self.assertRaisesRegex(ValueError, "其他任务"):
            self.dispatch("T2", "requirements")
        request, version, since = self.creation(first)
        self.threads["old"] = {"thread": "old", "role": "lw-pm-review", "parent": "pm", "status": "completed",
                               "isolation": "fork_turns=none"}
        for invalid in (("wrong", version, since), (request, "0" * 64, since), (request, version, AT)):
            self.threads["old"]["created"] = invalid
            with self.assertRaisesRegex(ValueError, "非本次创建"):
                self.dispatch("T1", "requirements", action="created", more=("--thread", "old"))
        self.threads["old"].update(created=self.creation(first), answer={**first["template"], "task": "T2",
                                                                       "report": DUAL})
        self.dispatch("T1", "requirements", action="created", more=("--thread", "old"))
        with self.assertRaisesRegex(ValueError, "回执失效"):
            self.dispatch("T1", "requirements", action="receipt", data=DUAL)
        self.assertFalse(self.model()["requirements"][0]["drafts"][0]["reviews"])

    def test_stopped_uses_both_native_views_and_preserves_legacy_proof(self):
        for status in ("completed", "cancelled", "failed"):
            for view in ("turn", "items", "conflict", "empty"):
                with self.subTest(status=status, view=view):
                    key = "T-" + status + "-" + view
                    self.add(key, req=None)
                    self.cmd("draft", key, "--revision", 0, data=self.target)
                    opened = self.create(key, "requirements", DUAL)
                    thread = "t" + str(self.n)
                    child = self.threads[thread]
                    child.update(status=status)
                    event = deepcopy(child["answer"])
                    if view in ("items", "empty"):
                        child.pop("answer")
                    if view == "conflict":
                        event["report"]["logic"].update(verdict="fail", issues=["缺防重"])
                    if view in ("items", "conflict"):
                        self.events[thread] = [("out", dict(type="agentMessage", phase="final_answer", id="final",
                                                           text=json.dumps(event)))]
                    if view == "empty":
                        saved = self.dispatch(key, "requirements", action="stopped")["request"]
                        legacy = {k: child[k] for k in ("parent", "role", "status", "thread", "isolation")}
                        self.assertEqual(saved["terminal"]["proof"], self.tools["life"]["digest"](legacy))
                        child["answer"] = event
                        self.reject("dispatch", key, "requirements", "--round", 1, "--action", "retry",
                                    "--previous", opened["request"]["id"], "--request", "retry-" + key,
                                    "--progress", "spec.md", message="已有匹配")
                        continue
                    before = self.snapshot()
                    with self.assertRaisesRegex(ValueError, "已有匹配|原件冲突"):
                        self.dispatch(key, "requirements", action="stopped")
                    self.assertEqual(before, self.snapshot())
                    if view == "conflict":
                        with self.assertRaisesRegex(ValueError, "原件冲突"):
                            self.dispatch(key, "requirements", action="receipt", data=DUAL)
                        self.assertEqual(before, self.snapshot())
                        continue
                    self.receive(self.dispatch(key, "requirements", action="receipt", data=DUAL))
                    self.assertEqual(self.dispatch(key, "requirements", action="ack")["effect"], "advance")
                    self.assertEqual(self.dispatch(key, "requirements", action="ack")["effect"], "ignore")

    def test_uncreated_checks_all_native_starts_again_before_proxy(self):
        self.add(req=None)
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        first = self.dispatch("T1", "requirements")
        failed = ("u1", dict(type="collabAgentToolCall", id="failed", tool="spawnAgent", senderThreadId="pm",
                             prompt=first["marker"], status="failed", receiverThreadIds=[], agentsStates={}))
        started = ("u2", dict(type="subAgentActivity", id="start", kind="started", agentThreadId="child",
                              agentPath="/root/pm/" + first["taskName"]))
        command = ("dispatch", "T1", "requirements", "--round", 1, "--request", "q0")
        for events in ([failed, started], [started, failed]):
            self.events["pm"] = events
            self.reject(*command, "--action", "uncreated", message="启动事件")
            self.reject(*command, "--action", "proxy", message="未创建")
        for detail, summary in (([failed], [started]), ([started], [failed]), ([], [failed, started]),
                                ([], [started, failed])):
            self.events["pm"], self.summaries["pm"] = detail, summary
            self.reject(*command, "--action", "uncreated", message="启动事件")
            self.reject(*command, "--action", "proxy", message="未创建")
        self.summaries["pm"] = []
        self.events["pm"] = [failed, ("u2", {**started[1], "id": "other", "agentPath": "/root/pm/other"})]
        # A plain native path needs its own first command, even after the failed call.
        version = first["request"]["version"]
        created = int(datetime.fromisoformat(first["request"]["history"][0]["at"]).timestamp()) + 1
        spawn = dict(parent_thread_id="pm", agent_path="/root/pm/other", depth=2, fork_turns="none")
        peer = dict(id="child", originator=self.host["DESKTOP"], threadSource="subagent", parentThreadId="pm",
                    source={"subAgent": {"thread_spawn": spawn}}, cwd=str(self.root), createdAt=created,
                    attachedToThreadId=None, forkedFromId=None)
        load = f'python3 -B "{self.host["ROLE_TOOL"]}" --project "$PWD" --request q0 --version {version} lw-pm-review'
        other = dict(type="commandExecution", id="cmd", cwd=str(self.root), command=load, status="completed", exitCode=0)
        self.events["child"] = [("review", other)]

        @contextmanager
        def session(project):
            with self.session(project) as read:
                def call(method, params):
                    if method == "thread/read":
                        self.assertEqual(params["threadId"], "child")
                        return {"thread": peer}
                    return read(method, params)
                yield call

        self.host["session"] = session
        self.reject(*command, "--action", "uncreated", message="同单启动事件")
        other["command"] = load.replace("--request q0", "--request q1")
        self.cmd(*command, "--action", "uncreated")
        with patch.dict(other, command=load):
            self.reject(*command, "--action", "proxy", message="同单启动事件")
        self.summaries["pm"].append(started)
        self.reject(*command, "--action", "proxy", message="启动事件")
        self.summaries["pm"].clear()
        self.events["pm"].append(started)
        self.reject(*command, "--action", "proxy", message="启动事件")
        self.events["pm"].pop()
        self.assertEqual(self.cmd(*command, "--action", "proxy")["effect"], "create")
        self.assertEqual(self.cmd(*command, "--action", "proxy")["effect"], "lookup")

    def test_stopped_can_close_cancelled_review_after_withdrawal_or_changed_source(self):
        self.use_prefix(LifecycleTest.start)
        self.add("T2")
        requests = {}
        for key in ("T1", "T2"):
            self.plan_round(key)
            self.stage("develop", self.code(key), key)
            requests[key] = self.create(key, "pre", PASS)["request"]["id"]
            child = self.threads["t" + str(self.n)]
            child.pop("answer")
            child["status"] = "unknown"
        for key, request in requests.items():
            if key == "T1":
                self.auth.pop(next(s for s in self.auth if s.startswith("确认按方案开工 ") and " T1 " in s))
            else:
                self.file("spec.md", "补正跨店操作")
            command = ("dispatch", key, "pre", "--round", 1)
            self.reject(*command, "--request", request, "--action", "stopped", message="终态不明")
            self.threads["t" + request[1:]]["status"] = "cancelled"
            closed = self.cmd(*command, "--request", request, "--action", "stopped")
            self.assertEqual(closed["effect"], "blocked")
            self.reject(*command, "--request", "again", "--action", "retry", "--previous", request,
                        "--progress", "plan.md", message="本人决定|原件已变化")
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "只许本店"})

    def test_held_review_after_dependency_change_needs_both_acks_and_new_round(self):
        self.use_prefix(LifecycleTest.downstream_prefix)
        request = self.create("T2", "pre", PASS)["request"]["id"]
        del self.params["dependencies"]
        self.round = 2
        self.plan_round()
        self.round = 1
        with self.assertRaisesRegex(ValueError, "已有匹配"):
            self.dispatch("T2", "pre", request=request, action="stopped")
        pending = self.dispatch("T2", "pre", request=request, action="receipt", data=dict(PASS, risks=[]))
        self.assertTrue(pending["request"]["held"])
        self.assertEqual(self.dispatch("T2", "pre", request=request, action="ack")["effect"], "relay")
        self.reject("prepare", "T2", "--round", 2, data=self.params, message="收讫")
        self.receive(pending)
        closed = self.dispatch("T2", "pre", request=request, action="inspect")
        self.assertEqual((closed["request"]["state"], closed["effect"]), ("done", "blocked"))
        self.assertEqual(closed["request"]["answer"], dict(PASS, risks=[]))
        self.assertNotIn("pre", [r["stage"] for r in self.model()["tasks"][1]["rounds"][0]["reviews"]])
        self.round = 2
        self.deliver()
        self.reject("dispatch", "T2", "test", "--round", 1, "--request", "skip", "--action", "open",
                    message="前置交付已变化")
        self.params["dependencies"] = ["T1"]
        self.plan_round("T2")
        self.deliver("T2")
        self.assertEqual(self.cmd("resume", "T2")["gate"]["status"], "verified")

    def test_downstream_rule_failure_pauses_shared_target_without_invalidating_its_own_evidence(self):
        self.use_prefix(LifecycleTest.delivered_prefix)
        self.add("T2")
        self.params.update(dependencies=["T1"], integration="required")
        self.plan_round("T2")
        self.stage("develop", self.code("T2"), "T2")
        self.stage("pre", PASS, "T2")
        failure = {**self.observations(), "verdict": "fail", "kind": "rule",
                   "issues": ["通知对象冲突"], "basis": "通知甲或全店未明确"}
        failure["observations"][0].update(verdict="fail", **outcome(WITHDRAWN, {**WITHDRAWN, "通知次数": 2}))
        self.stage("integration", failure, "T2")
        task = self.model()["tasks"][1]
        review = task["rounds"][0]["reviews"][-1]
        row = task["dispatches"][review["request"]]
        self.assertEqual(review["report"], failure)
        self.assertEqual((row["state"], review["report"]["observations"][0]["verdict"]), ("done", "fail"))
        self.assertFalse(row.get("stale"))
        for key in ("T1", "T2"):
            self.assertEqual(self.cmd("resume", key)["gate"]["status"], "paused")
            self.reject("prepare", key, "--round", 2, data=self.params, message="规则有矛盾")

    def pending_developer_prefix(self):
        self.use_prefix(LifecycleTest.downstream_plan_prefix)
        opened = self.dispatch("T2", "develop", request="late")
        report = self.code("T2")
        self.threads["writer"] = dict(thread="writer", parent="main", role="lw-developer", status="completed",
                                      isolation="fork_turns=none", created=self.creation(opened),
                                      answer={**opened["template"], "report": report})
        return ("dispatch", "T2", "develop", "--round", 1, "--request", "late"), report

    def replace_developer_dependency(self):
        del self.params["dependencies"]
        self.round = 2
        self.plan_round()
        self.deliver()
        self.params["dependencies"] = ["T1"]

    def swapped_developer_prefix(self):
        original = self.use_prefix(LifecycleTest.pending_developer_prefix)
        self.replace_developer_dependency()
        return original

    def test_successor_acknowledges_the_original_after_receipt_and_dependency_swap(self):
        command, report = self.use_prefix(LifecycleTest.pending_developer_prefix)
        self.cmd(*command, "--action", "created", "--thread", "writer")
        pending = self.cmd(*command, "--action", "receipt", data=report)["request"]
        old = self.model()["tasks"][1]["rounds"][0]
        current = self.code("T2", "changed")
        ack = (*command, "--action", "ack")
        self.reject(*ack, message="原件已变化")
        with patch.dict(self.host, main_thread=lambda p: "next-main"):
            self.reject(*ack, message="当前主会话")
        self.replace_developer_dependency()
        with patch.dict(self.host, main_thread=lambda p: "next-main"), patch.dict(self.auth, clear=True):
            actor = self.threads["writer"]
            with patch.dict(actor, created=("other", *actor["created"][1:])):
                self.reject(*ack, message="非本次创建")
            with patch.dict(actor["answer"], report=current):
                self.reject(*ack, message="回执失效")
            snapshot = self.snapshot()
            invalid = self.model()
            invalid["tasks"][1]["dispatches"]["late"]["envelopeSha256"] = sha("other")
            (self.card / "model.json").write_text(json.dumps(invalid), encoding="utf8")
            (self.card / "handbook.html").write_text(self.tools["view"]()["render"](invalid), encoding="utf8")
            self.reject(*ack, message="原始结论摘要不符")
            for name, original in snapshot.items():
                (self.card / name).write_bytes(original)
            closed = self.cmd(*ack)
            row = closed["request"]
            self.assertEqual((closed["effect"], row["state"], row["receivedBy"]), ("blocked", "done", "next-main"))
            self.assertTrue(row["stale"] and row["held"])
            self.assertEqual(row["answer"], report)
            self.assertEqual(row["receipt"], pending["receipt"])
            self.assertEqual(row["envelopeSha256"], pending["envelopeSha256"])
            self.assertEqual(row["acks"]["next-main"]["sha256"], pending["receipt"]["sha256"])
            self.assertNotIn("pendingReport", row)
            self.assertEqual(self.model()["tasks"][1]["rounds"][0], old)
            self.assertEqual((self.root / "T2.py").read_text(), "withdraw = 'changed'")
            for action in ("ack", "inspect", "receipt", "created", "stopped"):
                replay = self.cmd(*command, "--action", action, data=report)
                self.assertEqual((replay["effect"], replay["projectRevision"]), ("ignore", closed["projectRevision"]))
        self.reject("revise", "T2", "plan", "--round", 1, message="新轮")
        self.plan_round("T2", authorize=False)
        self.reject("dispatch", "T2", "develop", "--round", 2, "--request", "fresh", "--action", "open",
                    message="尚缺人工")
        self.approved("approve", "T2", "both", "--round", 2)
        self.stage("develop", current, "T2")
        task = self.model()["tasks"][1]
        self.assertEqual(task["rounds"][1]["candidate"], current)
        self.assertEqual(task["dispatches"]["late"], row)
        self.assertEqual(self.cmd("resume", "T2")["status"]["used"], 0)

    def test_late_developer_original_survives_replacement_and_removal_before_receipt(self):
        command, report = self.use_prefix(LifecycleTest.pending_developer_prefix)
        created = (*command, "--action", "created", "--thread", "writer")
        self.cmd(*created)
        self.replace_developer_dependency()
        self.code("T2", "other")
        self.reject(*command, "--action", "stopped", message="已有匹配")
        (self.root / "T2.py").unlink()
        receipt = (*command, "--action", "receipt")
        actor = self.threads["writer"]
        for entry in (dict(source="T2.py", sha256="bad"), dict(source="../T2.py", sha256=sha("x")),
                      dict(source="https://example.invalid/T2.py", sha256=sha("x"))):
            invalid = dict(report, files=[entry])
            with patch.dict(actor["answer"], report=invalid):
                self.reject(*receipt, data=invalid)
        actor["status"] = "cancelled"
        self.reject(*command, "--action", "stopped", message="已有匹配")
        pending = self.cmd(*receipt, data=report)
        self.assertEqual((pending["effect"], pending["targets"]), ("relay", ["main"]))
        self.assertEqual(self.cmd(*receipt, data=report), pending)
        self.assertEqual(self.cmd(*created), pending)
        self.assertEqual(self.cmd(*command, "--action", "unknown")["effect"], "lookup")
        self.assertEqual(self.cmd(*command, "--action", "inspect"), pending)
        self.reject(*command, "--action", "stopped")
        closed = self.cmd(*command, "--action", "ack")
        self.assertEqual((closed["effect"], closed["request"]["answer"]), ("blocked", report))
        self.assertNotIn("candidate", self.model()["tasks"][1]["rounds"][0])
        self.assertFalse((self.root / "T2.py").exists())

    def test_superseded_split_original_cannot_be_revised_or_used_for_summary(self):
        base = self.params.copy()
        self.split_round(dependency=True)
        peer = self.dispatch("T1", "develop", request="back", data={**SPLIT, "part": "back"})
        lead = self.dispatch("T1", "develop", request="front", data={"part": "front"})
        other = self.code("back")
        self.part_writer(peer, other)
        self.part_ack("back")
        report = self.code("front")
        actor = self.part_writer(lead, report)
        command = ("dispatch", "T1", "develop", "--round", 1, "--request", "front", "--action")
        pending = self.cmd(*command, "receipt", data=report)["request"]
        original = self.model()["tasks"][0]
        self.params, child = base, self.params
        self.round = 2
        self.plan_round("T0")
        self.deliver("T0")
        self.params = child
        self.code("front", "new")
        self.reject(*command, "receipt", data=dict(report, files=other["files"]), message="分端交稿")
        inspected = self.cmd(*command, "inspect")
        self.assertEqual(inspected["targets"], ["main"])
        self.assertEqual(self.cmd(*command, "created", "--thread", actor["thread"]), inspected)
        self.assertEqual(self.cmd(*command, "receipt", data=report), inspected)
        closed = self.cmd(*command, "ack")
        self.assertEqual((closed["effect"], closed["request"]["answer"]), ("blocked", report))
        self.assertEqual(closed["request"]["receipt"], pending["receipt"])
        self.assertNotIn("summary", closed)
        self.assertEqual(self.cmd(*command, "ack")["effect"], "ignore")
        task = self.model()["tasks"][0]
        self.assertEqual(task["dispatches"]["back"], original["dispatches"]["back"])
        self.assertEqual(task["rounds"], original["rounds"])
        self.reject(*command, "summarize", data={})
        self.reject("revise", "T1", "cases", "--round", 1, message="新轮")
        self.assertEqual(self.cmd("prepare", "T1", "--round", 2, data=child)["round"], 2)

    def test_renewed_approval_cannot_start_a_peer_for_an_invalidated_split(self):
        self.use_prefix(LifecycleTest.split_round)
        lead = self.dispatch("T1", "develop", request="front", data={**SPLIT, "part": "front"})
        report = self.code("front")
        self.part_writer(lead, report)
        start = next(k for k in self.auth if k.startswith("确认按方案开工 "))
        decision = self.auth.pop(start)
        self.code("front", "changed")
        pending = self.dispatch("T1", "develop", request="front", action="receipt", data=report)
        self.assertTrue(pending["request"]["stale"])
        self.auth[start] = decision
        peer = ("dispatch", "T1", "develop", "--round", 1, "--request", "back", "--action", "open")
        self.reject(*peer, data={"part": "back"}, message="新轮")
        self.assertEqual(self.dispatch("T1", "develop", request="front", action="ack")["effect"], "blocked")
        self.reject(*peer, data={"part": "back"}, message="新轮")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")

    def test_late_developer_after_dependency_swap_only_settles_the_original(self):
        command, report = self.use_prefix(LifecycleTest.swapped_developer_prefix)
        old = self.model()["tasks"][1]["rounds"][0]
        created = (*command, "--action", "created", "--thread", "writer")
        self.reject(*command, "--action", "created", "--thread", "other", message="未知独立会话")
        self.reject(*command, "--action", "open", message="前置交付已变化")
        loaded = self.cmd(*created)
        self.assertEqual((loaded["effect"], loaded["request"]["state"]), ("lookup", "running"))
        self.assertTrue(loaded["request"]["stale"] and loaded["request"]["held"])
        self.assertEqual(self.cmd(*created), loaded)
        self.threads["other"] = dict(self.threads["writer"], thread="other")
        self.reject(*command, "--action", "created", "--thread", "other", message="已有执行者")
        self.reject(*command, "--action", "stopped", message="已有匹配")
        self.reject(*command, "--action", "receipt", data={**report, "candidate": "other"}, message="回执失效")
        pending = self.cmd(*command, "--action", "receipt", data=report)
        self.assertEqual((pending["effect"], pending["targets"]), ("relay", ["main"]))
        self.assertEqual(self.cmd(*created), pending)
        self.reject("prepare", "T2", "--round", 2, data=self.params, message="收讫")
        closed = self.cmd(*command, "--action", "ack")
        self.assertEqual((closed["effect"], closed["request"]["state"]), ("blocked", "done"))
        self.assertEqual(closed["request"]["answer"], report)
        self.assertEqual(self.cmd(*command, "--action", "ack")["effect"], "ignore")
        self.assertEqual(self.model()["tasks"][1]["rounds"][0], old)
        self.reject("revise", "T2", "plan", "--round", 1, message="新轮")
        self.reject("dispatch", "T2", "pre", "--round", 1, "--request", "skip", "--action", "open",
                    message="前置交付已变化")
        self.plan_round("T2", authorize=False)
        self.reject("dispatch", "T2", "develop", "--round", 2, "--request", "new", "--action", "open",
                    message="尚缺人工")
        self.approved("approve", "T2", "both", "--round", 2)
        self.stage("develop", self.code("T2", "new"), "T2")
        first, current = self.model()["tasks"][1]["rounds"]
        self.assertNotEqual(first["dependencyProof"], current["dependencyProof"])
        self.assertEqual(current["candidate"]["candidate"], "new")

    def test_successor_can_settle_a_loaded_late_developer_but_must_prove_progress(self):
        command, report = self.use_prefix(LifecycleTest.swapped_developer_prefix)
        self.host["main_thread"] = lambda p: "next-main"
        self.auth.clear()
        actor = self.threads["writer"]
        actor.pop("answer")
        actor["status"] = "unknown"
        created = (*command, "--action", "created", "--thread", "writer")
        with patch.dict(actor, created=("other", *actor["created"][1:])):
            self.reject(*created, message="非本次创建")
        row = self.cmd(*created)["request"]
        self.assertEqual((row["main"], row["executor"], row["history"][-1]["main"]), ("main", "writer", "next-main"))
        stop = (*command, "--action", "stopped")
        self.reject(*stop, message="终态不明")
        actor["status"] = "cancelled"
        stopped = self.cmd(*stop)["request"]
        self.assertNotIn("unloaded", stopped["terminal"])
        prepare = ("prepare", "T2", "--round", 2)
        self.reject(*prepare, data=self.params, message="已写范围")
        progress = dict(task="T2", request="late", version=row["version"], detail="部分写入", files=report["files"])
        self.file("progress.json", json.dumps(progress))
        self.cmd(*stop, "--progress", "progress.json")
        self.reject("dispatch", "T2", "develop", "--round", 1, "--request", "again", "--action", "retry",
                    "--previous", "late", "--progress", "progress.json")
        self.code("T2", "changed")
        self.reject(*prepare, data=self.params, message="已变化")
        self.code("T2")
        self.cmd(*prepare, data=self.params)

    def test_late_developer_with_live_dependency_still_requires_current_approvals(self):
        command, report = self.use_prefix(LifecycleTest.pending_developer_prefix)
        created = (*command, "--action", "created", "--thread", "writer")
        with patch.dict(self.host, main_thread=lambda p: "next-main"):
            self.reject(*created, message="当前主会话")
        loaded = self.cmd(*created)
        self.assertFalse(loaded["request"].get("stale"))
        self.assertEqual(self.cmd(*created), loaded)
        self.assertEqual(self.cmd(*command, "--action", "receipt", data=report)["effect"], "relay")
        self.assertEqual(self.cmd(*command, "--action", "ack")["effect"], "advance")
        self.assertEqual(self.model()["tasks"][1]["rounds"][0]["candidate"], report)

    def test_restored_approval_cannot_promote_an_invalidated_development_receipt(self):
        command, report = self.use_prefix(LifecycleTest.pending_developer_prefix)
        self.cmd(*command, "--action", "created", "--thread", "writer")
        start = next(k for k in self.auth if k.startswith("确认按方案开工 ") and " T2 " in k)
        original = self.auth.pop(start)
        receipt = self.cmd(*command, "--action", "receipt", data=report)
        self.assertTrue(receipt["request"]["stale"])
        self.auth[start] = original
        self.assertEqual(self.cmd(*command, "--action", "ack")["effect"], "blocked")
        self.assertNotIn("candidate", self.model()["tasks"][1]["rounds"][0])
        self.assertEqual(self.cmd("resume", "T2")["gate"]["status"], "paused")
        self.reject("revise", "T2", "cases", "--round", 1, message="新轮")
        self.reject("dispatch", "T2", "pre", "--round", 1, "--request", "skip", "--action", "open",
                    message="尚未交付")

    def test_late_creation_and_code_failure_after_dependency_swap_require_fresh_review(self):
        candidate = self.use_prefix(LifecycleTest.downstream_prefix)
        pending = self.dispatch("T2", "pre", request="late")
        failure = self.defect("B1")
        failure["bugs"][0]["foundAt"] = datetime.now(timezone.utc).isoformat()
        self.threads["late-child"] = dict(thread="late-child", role="lw-code-reviewer",
                                          parent=pending["request"]["dispatcher"], status="completed",
                                          isolation="fork_turns=none", created=self.creation(pending),
                                          answer={**pending["template"], "report": failure})
        del self.params["dependencies"]
        self.round = 2
        self.plan_round()
        self.deliver()
        command = ("dispatch", "T2", "pre", "--round", 1, "--request", "late")
        self.reject(*command, "--action", "created", "--thread", "other", message="未知独立会话")
        row = self.cmd(*command, "--action", "created", "--thread", "late-child")
        self.assertEqual((row["effect"], row["request"]["state"]), ("lookup", "running"))
        self.reject(*command, "--action", "stopped", message="已有匹配")
        receipt = self.cmd(*command, "--action", "receipt", data=failure)
        self.assertTrue(receipt["request"]["stale"])
        self.receive(receipt)
        self.assertEqual(self.cmd(*command, "--action", "ack")["effect"], "blocked")
        self.reject("dispatch", "T2", "fix", "--round", 1, "--request", "old", "--action", "open",
                    "--bug", "B1", message="前置交付已变化")
        self.params["dependencies"] = ["T1"]
        self.plan_round("T2")
        self.stage("develop", candidate, "T2")
        old, new = self.model()["tasks"][1]["rounds"]
        self.assertNotEqual(old["dependencyProof"], new["dependencyProof"])
        self.reject("dispatch", "T2", "fix", "--round", 2, "--request", "wrong", "--action", "open",
                    "--bug", "B1", message="不属本轮")
        self.stage("pre", self.defect("B1"), "T2")
        self.stage("fix", lambda: {**self.code("T2", "fixed"), "rootCause": "缺读回", "fixedAt": AT},
                   "T2", more=("--bug", "B1"))
        self.stage("pre", PASS, "T2")
        self.stage("test", {**self.observations(), "regression": "复核前置", "retested": ["B1"]}, "T2")
        task = self.model()["tasks"][1]
        self.assertEqual([b["round"] for b in task["batches"]], [2])
        self.assertEqual(len(task["bugs"][0]["findings"]), 2)
        self.assertEqual(self.cmd("resume", "T2")["gate"]["status"], "verified")

    def test_terminal_original_missing_or_wrong_version_on_all_stop_paths(self):
        for status in ("completed", "cancelled", "failed"):
            for answer in ("valid", "missing", "wrong"):
                key = "T-" + status + "-" + answer
                self.add(key=key, req=None)
                self.cmd("draft", key, "--revision", 0, data=self.target)
                self.create(key, "requirements", DUAL)
                child_id = "t" + str(self.n)
                child = self.threads[child_id]
                child["status"] = status
                if answer == "missing":
                    del child["answer"]
                else:
                    if answer == "wrong":
                        child["answer"]["version"] = "0" * 64
                    self.events[child_id] = [("turn", {"type": "agentMessage", "phase": "final_answer", "id": "copy",
                                                       "text": json.dumps(child["answer"])})]
                if answer == "valid":
                    with self.assertRaisesRegex(ValueError, "已有匹配"):
                        self.dispatch(key, "requirements", action="stopped")
                    self.receive(self.dispatch(key, "requirements", action="receipt", data=DUAL))
                    self.assertEqual(self.dispatch(key, "requirements", action="ack")["effect"], "advance")
                    self.assertEqual(self.dispatch(key, "requirements", action="ack")["effect"], "ignore")
                else:
                    with self.assertRaisesRegex(ValueError, "回执失效"):
                        self.dispatch(key, "requirements", action="receipt", data=DUAL)
                    self.assertEqual(self.dispatch(key, "requirements", action="stopped")["effect"], "blocked")

        self.add(req=None)
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        opened = self.dispatch("T1", "requirements", request="first")
        error = {**opened["template"], "report": {"error": "角色加载失败"}}
        self.threads["aborted"] = dict(thread="aborted", parent="pm", status="failed", role="lw-pm-review",
                                       isolation="fork_turns=none", created=self.creation(opened))
        self.events["aborted"] = [("turn", dict(type="agentMessage", phase="final_answer", text=json.dumps(error)))]
        self.host["require_unloaded"] = self.child
        command = ("dispatch", "T1", "requirements", "--round", 1)
        old = (*command, "--request", "first")
        self.reject(*old, "--action", "receipt", data=error["report"], message="缺少字段")
        failed = self.cmd(*old, "--action", "stopped", "--thread", "aborted")
        self.assertTrue(failed["request"]["terminal"]["unloaded"])
        self.assertNotIn("receipt", failed["request"])
        retry = (*command, "--request", "fresh", "--action", "retry", "--previous", "first", "--progress", "spec.md")
        replacement = self.cmd(*retry)
        self.assertEqual(replacement["effect"], "create")
        self.assertEqual(self.cmd(*retry)["effect"], "lookup")
        self.assertEqual(self.cmd(*old, "--action", "receipt", data=DUAL)["effect"], "ignore")
        self.threads["fresh-actor"] = dict(thread="fresh-actor", parent="main", status="completed",
                                           role="lw-pm-review", isolation="fork_turns=none",
                                           answer={**replacement["template"], "report": DUAL},
                                           created=self.creation(replacement))
        new = (*command, "--request", "fresh")
        self.cmd(*new, "--action", "created", "--thread", "fresh-actor")
        self.receive(self.cmd(*new, "--action", "receipt", data=DUAL))
        self.assertEqual(self.cmd(*new, "--action", "ack")["effect"], "advance")
        self.assertEqual(self.cmd(*new, "--action", "ack")["effect"], "ignore")
        self.assertEqual([r["request"] for r in self.model()["tasks"][-1]["drafts"][0]["reviews"]], ["fresh"])

    def test_missing_audit_and_no_tasks_are_not_permission_to_archive(self):
        self.register()
        self.cmd("draft", "R17", "--revision", 0, data=self.target)
        absent = deepcopy(DUAL)
        del absent["state"]["coverage"]["cancel"]
        self.create("R17", "requirements", absent)
        with self.assertRaisesRegex(ValueError, "缺少字段"):
            self.dispatch("R17", "requirements", action="receipt", data=absent)
        self.reject("draft", "R17", "--revision", 1, data=self.target, message="原单")
        self.assertEqual(self.dispatch("R17", "requirements", action="stopped")["effect"], "blocked")
        self.cmd("draft", "R17", "--revision", 1, data=self.target)
        blocked = deepcopy(DUAL)
        blocked["logic"]["issues"] = ["未确定收件人"]
        self.stage("requirements", blocked, "R17")
        self.add()
        self.reject("prepare", "T1", "--round", 1, data=self.params, message="未决问题")
        self.reject("draft", "T1", "--revision", 2, data=self.target, message="补正原稿")
        self.cmd("draft", "T1", "--revision", 2, data={**self.target, "detail": "仅通知申请人"})
        self.stage("requirements", DUAL, "R17")
        with self.assertRaisesRegex(ValueError, "尚未|未交付"):
            self.dispatch("R17", "archive-requirement", request="end")

    def test_changed_code_and_mock_integration_do_not_pass(self):
        self.params.update(scope=["PC", "移动"], integration="required")
        self.target.update(scope=["PC", "移动"])
        self.start()
        self.plan_round()
        self.stage("develop", self.code())
        with self.assertRaisesRegex(ValueError, "缺少当前版本"):
            self.dispatch("T1", "test", request="skip")
        self.stage("pre", PASS)
        mock = self.observations()
        mock["observations"][0]["mode"] = "mock"
        self.create("T1", "integration", mock)
        with self.assertRaisesRegex(ValueError, "模拟"):
            self.dispatch("T1", "integration", action="receipt", data=mock)
        self.file("T1.py", "unexpected = True")
        with self.assertRaisesRegex(ValueError, "原件已变化"):
            self.dispatch("T1", "integration", request="replay")
        self.reject("archive", "T1", "task", "--round", 1)

    def test_whole_merge_validates_the_complete_feature_batch(self):
        feature = ("feature", "--title", "既有撤回", "--detail", "原规则", "--source", "spec.md", "--role", "申请人",
                   "--baseline", "pc@1", "--environment", "本地隔离", "--proof", "source.py:1", "--quote", "rule='原规则'")
        self.file("source.py", "rule='原规则'")
        fid = self.approved(*feature)["id"]
        change = {"title": "新入口", "detail": "同步后回读", "source": "spec.md", "scope": "PC",
                  "role": "申请人", "baseline": "pc@2", "environment": "本地隔离"}
        self.target["changes"] = [change, {**change, "id": fid, "base": 1, "title": "既有撤回"}]
        self.start()
        self.plan_round()
        self.deliver()
        self.stage("archive-requirement", DUAL)
        whole = ("archive", "R17", "requirement", "--revision", 1)
        self.permit(*whole)
        self.file("source.py", "rule='原规则'\nother()")
        self.approved(*feature, "--id", fid, "--revision", 1)
        self.reject(*whole, message="功能修订冲突")
        self.assertEqual(len(self.model()["features"]), 1)
        self.assertEqual(self.model()["requirements"][0]["versions"], [])

    def submit_prototype(self, key="T1", requirement=None):
        if requirement:
            self.register(requirement)
        self.add(key, req=requirement)
        prd = {k: v for k, v in self.target.items() if k != "ui"}
        self.cmd("draft", key, "--revision", 0, data=prd)
        self.stage("requirements", DUAL, key)
        self.stage("ui", {"version": "u1", "detail": "仅申请人可操作", **self.ui}, key)
        self.cmd("draft", key, "--revision", 1, data=self.target)
        return "t" + str(self.n)

    def test_prototype_review_and_ack_are_bound_to_the_actual_author_across_tasks(self):
        designer = self.submit_prototype(requirement="R1")
        other = self.submit_prototype("T2", "R2")
        command = ("dispatch", "T1", "requirements", "--round", 1, "--request", "wrong")
        for action in ("open", "proxy-open"):
            for thread, role in ((other, "lw-ui"), ("pm", "lw-pm"), (designer, "lw-pm")):
                self.reject(*command, "--action", action, "--owner", thread, "--owner-role", role,
                            message="实际交付人")
        owner = ("--owner", designer, "--owner-role", "lw-ui")
        with patch.dict(self.threads[designer], created=("other", "v2", AT)):
            self.reject(*command, "--action", "open", *owner, message="非本次创建")
        self.create("T1", "requirements", DUAL, more=owner)
        pending = self.dispatch("T1", "requirements", action="receipt", data=DUAL)
        self.assertEqual(self.dispatch("T1", "requirements", action="ack")["targets"], [designer])
        self.events[other] = [("turn", dict(type="agentMessage", phase="final_answer", id="ack", text=pending["ack"]))]
        self.assertEqual(self.dispatch("T1", "requirements", action="inspect")["targets"], [designer])
        with self.assertRaisesRegex(ValueError, "收讫"):
            self.dispatch("T1", "requirements", action="ack", more=("--by", "owner"))
        self.receive(pending)
        self.assertEqual(self.dispatch("T1", "requirements", action="inspect")["effect"], "advance")
        self.assertEqual(self.dispatch("T1", "requirements", action="inspect")["effect"], "ignore")
        args = ("prepare", "T1", "--round", 1)
        with patch.dict(self.threads[designer], answer={"report": self.ui}):
            self.reject(*args, data=self.params, message="回执失效")
        with patch.dict(self.events, {designer: []}):
            self.reject(*args, data=self.params, message="收讫")
        model = self.model()
        target = model["requirements"][0]
        record = target["drafts"][-1]["reviews"][-1]
        verify = self.tools["life"]["verify_record"]
        verify(model, record, record["version"], "requirements", task=target)
        original = target["drafts"][0]["reviews"][-1]["request"]
        model["tasks"][0]["dispatches"][original]["acks"].clear()
        with self.assertRaisesRegex(ValueError, "收讫"):
            verify(model, record, record["version"], "requirements", task=target)
        self.cmd(*args, data=self.params)

    def test_renaming_or_replacing_a_submitted_prototype_does_not_change_its_author(self):
        designer = self.submit_prototype()
        self.file("copy.html", "<button>撤回</button>")
        self.file("page.html", "已改版")
        command = ("dispatch", "T1", "requirements", "--round", 1, "--action", "open", "--request", "other")
        for revision, change in enumerate(({}, {"version": "renamed"}, {"source": "copy.html"}), 2):
            if revision == 3:
                self.file("page.html", "<button>撤回</button>")
            self.cmd("draft", "T1", "--revision", revision,
                     data={**self.target, "ui": {**self.target["ui"], **change}})
            for thread, role in ((designer, "lw-ui"), ("pm", "lw-pm")):
                self.reject(*command, "--owner", thread, "--owner-role", role, message="与实际交稿")
        self.cmd("draft", "T1", "--revision", 5, data=self.target)
        self.reject("dispatch", "T1", "requirements", "--round", 2, "--action", "open", "--request", "wrong",
                    "--owner", designer, "--owner-role", "lw-ui", message="本轮原型")
        self.stage("requirements", DUAL, more=("--owner", designer, "--owner-role", "lw-ui"))
        self.cmd("prepare", "T1", "--round", 1, data=self.params)

    def test_proxy_handoff_preserves_the_prototype_author_and_its_restriction(self):
        designer = self.submit_prototype()
        self.host["main_thread"] = lambda project: "next-main"
        command = ("dispatch", "T1", "requirements", "--round", 1, "--request", "design-review",
                   "--owner", designer, "--owner-role", "lw-ui")
        preview = self.cmd(*command, "--action", "open", "--preview")["selected"]
        self.reject(*command, "--action", "proxy-open", message="回执失效")
        refusal = json.loads(self.tools["life"]["dispatcher"]()["refusal"](preview["request"]))

        def receipt(project, thread, text, **opts):
            if thread == designer and json.loads(text).get("delegation"):
                with patch.dict(self.threads[designer], answer=refusal):
                    return self.receipt(project, thread, text, **opts)
            return self.receipt(project, thread, text, **opts)

        self.host["require_receipt"] = receipt
        opened = self.cmd(*command, "--action", "proxy-open")
        row = opened["request"]
        self.assertEqual((row["owner"], row["ownerParent"], row["dispatcher"]), (designer, "main", "next-main"))
        self.threads["reviewer"] = dict(thread="reviewer", parent="next-main", role="lw-pm-review",
                                        status="completed", isolation="fork_turns=none", created=self.creation(opened),
                                        answer={**opened["template"], "report": DUAL})
        self.cmd(*command, "--action", "created", "--thread", "reviewer")
        pending = self.cmd(*command, "--action", "receipt", data=DUAL)
        self.events["pm"].append(("relay", dict(type="agentMessage", phase="final_answer", id="copy",
                                                text=pending["ack"])))
        self.assertEqual(self.cmd(*command, "--action", "ack")["targets"], [designer])
        self.receive(pending)
        with patch.dict(refusal, delegation="available"):
            self.reject(*command, "--action", "inspect", message="回执失效")
        self.assertEqual(self.cmd(*command, "--action", "inspect")["effect"], "advance")
        self.cmd("prepare", "T1", "--round", 1, data=self.params)

    def test_proxy_receipt_timeout_terminal_retry_and_late_message(self):
        self.add(req=None)
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.threads["pm"] = {"parent": "main", "role": "lw-pm", "thread": "pm", "status": "active",
                              "isolation": "fork_turns=none"}
        more = ("--owner", "pm", "--owner-role", "lw-pm")
        first = self.dispatch("T1", "requirements", more=more)
        self.assertEqual(self.dispatch("T1", "requirements", action="unknown")["effect"], "lookup")
        with self.assertRaisesRegex(ValueError, "未创建"):
            self.dispatch("T1", "requirements", action="proxy")
        self.events["pm"] = [("u1", {"type": "collabAgentToolCall", "tool": "spawnAgent", "senderThreadId": "pm",
                                    "prompt": first["marker"], "id": "none", "status": "failed", "agentsStates": {},
                                    "receiverThreadIds": []})]
        self.dispatch("T1", "requirements", action="uncreated")
        proxied = self.dispatch("T1", "requirements", action="proxy")
        self.assertEqual(proxied["request"]["dispatcher"], "main")
        self.threads["r"] = {"parent": "main", "role": "lw-pm-review", "thread": "r", "status": "unknown",
                             "isolation": "fork_turns=none", "created": self.creation(proxied)}
        self.dispatch("T1", "requirements", action="created", more=("--thread", "r"))
        with self.assertRaisesRegex(ValueError, "终态不明"):
            self.dispatch("T1", "requirements", action="stopped")
        self.threads["r"]["status"] = "completed"
        self.events["r"] = [("r1", {"type": "agentMessage", "phase": "final_answer", "id": "result",
                                    "text": json.dumps({**proxied["template"], "report": DUAL})})]
        with self.assertRaisesRegex(ValueError, "已有匹配"):
            self.dispatch("T1", "requirements", action="stopped")
        self.events["r"].clear()
        self.dispatch("T1", "requirements", action="stopped")
        retry = self.dispatch("T1", "requirements", action="retry", request="next",
                              more=("--previous", "q0", "--progress", "evidence.log"))
        self.assertEqual(retry["effect"], "create")
        self.assertEqual(self.dispatch("T1", "requirements", action="receipt", data=DUAL)["effect"], "ignore")
        self.threads["r2"] = {**self.threads["r"], "thread": "r2", "created": self.creation(retry),
                              "answer": {**retry["template"], "report": DUAL}}
        self.dispatch("T1", "requirements", request="next", action="created", more=("--thread", "r2"))
        recv = self.dispatch("T1", "requirements", request="next", action="receipt", data=DUAL)
        self.assertEqual(self.dispatch("T1", "requirements", request="next", action="ack")["targets"], ["pm"])
        with self.assertRaisesRegex(ValueError, "收讫"):
            self.dispatch("T1", "requirements", request="next", action="ack", more=("--by", "owner"))
        self.events["pm"].append(("u2", dict(type="agentMessage", phase="final_answer", id="ack", text=recv["ack"])))
        result = self.dispatch("T1", "requirements", request="next", action="ack", more=("--by", "owner"))
        self.assertEqual(result["effect"], "advance")
        self.assertEqual(self.dispatch("T1", "requirements", request="next", action="ack")["effect"], "ignore")
        self.assertEqual(len(self.model()["tasks"][0]["drafts"][0]["reviews"]), 1)

    def test_intent_typo_uses_only_the_exact_confirmed_correction_and_verified_self_check(self):
        terms = self.terms(goal="更正错字", scope=["copy.txt"], acceptance=["第1行「以提交」改为「已提交」"],
                           constraints=["只改这一处"], proposals=[])
        data = {"source": "copy.txt", "line": 1, "before": "以提交", "after": "已提交", "evidence": self.proof}
        self.file("copy.txt", "状态以提交")
        for key, change in (("plan", {"stop": "plan"}), ("other", {"scope": ["other.txt"]}),
                            ("vague", {"acceptance": ["更正错字"]}), ("manual", {"review": ["cases"]}),
                            ("T1", {})):
            self.approved("open", "--key", key, "--title", "更正错字", "--source", "copy.txt", data={**terms, **change})
        self.file("copy.txt", "状态已提交")
        for key in ("plan", "other", "vague", "manual"):
            self.reject("minor", key, "--preview", data=data)
        self.assertEqual(self.cmd("minor", "T1", "--preview", data=data)["decisions"], [])
        self.cmd("minor", "T1", data=data)
        self.assertEqual({r["action"] for r in self.model()["receipts"]}, {"intent"})
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.reject("archive", "T1", "task", "--round", 1)
        self.file("copy.txt", "状态已提交，已开放")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.reject("archive", "T1", "task", "--round", 1, "--preview", message="额外改动")

    def test_minor_keeps_original_receipt_on_expansion(self):
        self.file("copy.txt", "状态以提交")
        self.approved("open", "--key", "T1", "--title", "更正错字", "--source", "copy.txt")
        self.file("copy.txt", "状态已提交")
        minor = {"source": "copy.txt", "line": 1, "before": "以提交", "after": "已提交", "evidence": self.proof}
        self.approved("minor", "T1", data=minor)
        old = self.approved("archive", "T1", "task", "--round", 1)["receipt"]
        self.register()
        self.approved("link", "T1", "--requirement", "R17@0")
        self.reject("minor", "T1", data=minor)
        self.assertIn(old, self.model()["receipts"])
        self.assertEqual(self.model()["requirements"][0]["references"][0]["receipts"], [old["id"]])
        self.assertEqual(len(self.model()["tasks"]), 1)

    def test_state_permissions_source_and_extra_changes_cannot_pass_as_copy(self):
        examples = [("禁用", "启用", "state.txt"), ("不可撤回", "可可撤回", "rule.txt"),
                    ("以提交", "已提交", "state.py"), ("以提交", "已提交", "other.txt")]
        for index, (old, new, filename) in enumerate(examples):
            key = "T" + str(index)
            self.file(filename, old + "\r\n")
            self.approved("open", "--key", key, "--title", "文字", "--source", filename)
            self.file(filename, new + "\r\n" + ("另有改动" if filename == "other.txt" else ""))
            self.reject("minor", key, "--preview", data={"source": filename, "line": 1, "before": old,
                                                          "after": new, "evidence": self.proof})
        self.file("copy.txt", "状态以提交")
        self.approved("open", "--key", "copy", "--title", "文字", "--source", "copy.txt")
        self.file("copy.txt", "状态已提交")
        self.approved("minor", "copy", data={"source": "copy.txt", "line": 1, "before": "以提交",
                                             "after": "已提交", "evidence": self.proof})
        self.file("copy.txt", "状态已提交，已开放")
        self.reject("archive", "copy", "task", "--round", 1, "--preview", message="额外改动")

    def test_v1_upgrade_is_read_only_until_confirmed(self):
        model = {"schema": "project-panorama/1", "revision": 1, "tasks": [], "requirements": [], "features": []}
        self.card.mkdir(parents=True)
        (self.card / "model.json").write_text(json.dumps(model))
        (self.card / "handbook.html").write_text(self.tools["view"]()["render"](model), encoding="utf8")
        before = self.snapshot()
        self.cmd("resume")
        self.reject("upgrade", message="本人决定")
        self.assertEqual(before, self.snapshot())
        self.approved("upgrade")
        self.assertEqual(self.model()["schema"], "project-panorama/2")
        self.assertEqual(self.model()["revision"], 2)
        self.cmd("check")

    def test_upgrade_keeps_cross_requirement_history_separate_from_live_commitments(self):
        source = dict(detail="原版结果", source="spec.md", recordedAt=AT,
                      sourceBinding={"status": "bound", "sha256": self.doc["sha256"]})
        keys = ("R17", "R18")
        history = dict(id="legacy", title="旧任务", **source, results=[dict(context=1, **source)],
                       contexts=[dict(revision=1, recordedAt=AT, features=[], baseline=[],
                                      requirements=[dict(id=k, revision=1) for k in keys])])
        requirements = [dict(id=k, title=k, versions=[dict(title=k, revision=1, features=[], **source)]) for k in keys]
        model = dict(schema="project-panorama/1", revision=4, tasks=[history], requirements=requirements, features=[])
        self.card.mkdir(parents=True)
        (self.card / "model.json").write_text(json.dumps(model), encoding="utf8")
        (self.card / "handbook.html").write_text(self.tools["view"]()["render"](model), encoding="utf8")
        self.approved("upgrade")
        old = self.cmd("resume", "legacy")
        self.assertEqual(old["task"], history)
        self.assertEqual(old["gate"]["status"], "paused")
        self.reject("prepare", "legacy", "--round", 1, data=self.params, message="多张需求")
        for key, req in (("T1", "R17"), ("T2", "R18")):
            self.approved("open", "--key", key, "--title", "更新", "--source", "spec.md", "--requirement", req+"@1")
            self.cmd("draft", req, "--revision", 0, data=self.target)
            self.stage("requirements", DUAL, key)
            self.reject("archive", req, "requirement", "--revision", 1, "--preview", message="未交付任务：" + key)
            self.plan_round(key)
            self.deliver(key)
            self.stage("archive-requirement", DUAL, req)
            self.approved("archive", req, "requirement", "--revision", 1)
            release = self.tools["by_id"](self.model()["requirements"], req)["versions"][1]["delivery"]
            self.assertEqual([t["task"] for t in release["tasks"]], [key])
        new = self.cmd("resume", "legacy")
        self.assertEqual((new["task"], new["pinned"]), (history, old["pinned"]))
        self.assertEqual([r["revision"] for r in new["current"]["requirements"].values()], [2, 2])
        historical = self.tools["life"]["historical_reference"]
        self.assertFalse(historical({**history, "results": []}, "R17"))
        self.assertFalse(historical({**history, "results": [dict(context=1, gap="待补", **source)]}, "R17"))

    def test_existing_fact_requires_real_assertion_and_current_inputs(self):
        quote = json.dumps({"environment": "local", "version": "v1", "input": "pending", "expected": "withdrawn",
                            "actual": "withdrawn"})
        self.file("actual.py", "print(" + repr(quote) + ")")
        subprocess.run([sys.executable, "-B", str(SCRIPT.with_name("evidence.py")), "run", "--project", str(self.root),
                        "--output", "result.json", "--input", "actual.py", "--", sys.executable, "-B", "actual.py"],
                       check=True, capture_output=True)
        args = ("requirement", "--title", "撤回", "--source", "spec.md", "--proof", "result.json:1", "--quote", quote)
        self.reject(*args, "--detail", "未来规则", message="实测断言")
        self.approved(*args, "--detail", "withdrawn")
        feature = ("feature", *args[1:], "--detail", "withdrawn", "--role", "申请人")
        for environment, baseline in (("prod", "v1"), ("local", "v2"), ("prod", "v2")):
            self.reject(*feature, "--environment", environment, "--baseline", baseline, "--preview",
                        message="实测断言与补录环境、版本")
        self.approved(*feature, "--environment", "local", "--baseline", "v1")
        self.file("actual.py", "print(False)")
        self.reject(*args, "--detail", "withdrawn", message="已失效")

    def test_multiscope_retest_freshness_and_full_archive(self):
        self.params.update(scope=["PC", "移动"], integration="required")
        self.target.update(scope=["PC", "移动"], changes=[{
            "title": "新入口", "detail": "移动端回读", "source": "spec.md", "scope": "移动",
            "role": "本人", "baseline": "mobile@v1", "environment": "本地隔离"}])
        self.start()
        self.plan_round()
        self.deliver()
        self.stage("archive-requirement", DUAL)
        args = ("archive", "R17", "requirement", "--revision", 1)
        self.permit(*args)
        proof = self.model()["tasks"][0]["rounds"][-1]["reviews"][-1]["report"]["observations"][0]["source"]
        original = (self.root / proof).read_bytes()
        self.file(proof, "实测记录已更换")
        self.reject(*args, message="已变化")
        (self.root / proof).write_bytes(original)
        self.cmd(*args)
        model = self.model()
        self.assertEqual(model["features"][0]["title"], "新入口")
        self.assertEqual(model["requirements"][0]["versions"][0]["features"], [model["features"][0]["id"]])
        html = (self.card / "handbook.html").read_text(encoding="utf8")
        self.assertIn("联调后审核", html)
        self.assertIn("移动端回读", html)
        self.assertIn("累计修复 0 批", html)
        self.assertNotIn("业务验收 已通过", html)

    def test_same_defect_can_be_reopened_after_two_repairs_without_a_new_decision(self):
        self.use_prefix(LifecycleTest.review_prefix)
        decisions = deepcopy(self.auth)
        for value in ("pc-only", "partial", "fixed"):
            self.stage("pre", self.defect("B1"))
            self.stage("fix", lambda: {**self.code(value=value), "rootCause": "局部缺失", "fixedAt": AT},
                       more=("--bug", "B1"))
        self.assertEqual(self.auth, decisions)
        task = self.model()["tasks"][0]
        self.assertEqual(len(task["bugs"]), 1)
        self.assertEqual(len(task["bugs"][0]["findings"]), 3)
        self.assertEqual(self.cmd("resume", "T1")["status"]["used"], 3)
        self.reject("archive", "T1", "task", "--round", 1)
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "跨店仍拒绝", "retested": ["B1"]})
        self.assertEqual(self.model()["tasks"][0]["bugs"][0]["status"], "closed")
        self.add("T2")
        self.assertEqual(self.cmd("resume", "T2")["status"]["used"], 0)

    def oscillating_failure(self, *, changed_evidence=False):
        self.use_prefix(LifecycleTest.review_prefix)
        for value in ("v2", "orig"):
            self.stage("pre", self.defect("B1"))
            self.stage("fix", lambda: {**self.code(value=value), "rootCause": "局部缺失", "fixedAt": AT},
                       more=("--bug", "B1"))
        failure = self.defect("B1")
        if changed_evidence:
            failure["bugs"][0].update(self.file("fresh.log", "补查了操作人的门店归属"))
        return self.stage("pre", failure)["request"]

    def test_oscillation_requires_new_evidence_and_never_charges_the_pause(self):
        failed = self.oscillating_failure()
        self.assertIn("同一候选", self.cmd("resume", "T1")["gate"]["reason"])
        open_fix = ("dispatch", "T1", "fix", "--round", 1, "--action", "open", "--request", "cycle", "--bug", "B1")
        for extra in (("--preview",), ()):
            self.reject(*open_fix, *extra, message="同一候选")
        proof = dict(task="T1", request="unrelated", version=failed["version"],
                     detail="复现仅在跨店时失败，改查目标门店")
        self.file("diagnosis.json", json.dumps(proof))
        self.reject(*open_fix, "--progress", "diagnosis.json", message="原任务")
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 2)
        self.file("diagnosis.json", json.dumps(dict(proof, request=failed["id"])))
        flags = ("--bug", "B1", "--progress", "diagnosis.json")
        self.assertEqual(self.dispatch("T1", "fix", request="cycle", more=(*flags, "--preview"))["selected"]["effect"],
                         "preview")
        self.stage("fix", lambda: {**self.code(value="v3"), "rootCause": "门店归属", "fixedAt": AT}, more=flags)
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 3)
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "跨店仍拒绝", "retested": ["B1"]})
        diagnosis = (self.root / "diagnosis.json").read_text()
        self.file("diagnosis.json", "{}")
        gate = self.cmd("resume", "T1")["gate"]
        self.assertEqual(gate["status"], "paused")
        self.assertIn("恢复记录时的版本", gate["reason"])
        self.assertIn("diagnosis.json", gate["reason"])
        self.assertNotIn("草案", gate["reason"])
        self.reject("archive", "T1", "task", "--round", 1, message="原件已变化")
        self.file("diagnosis.json", diagnosis)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_recheck_new_diagnosis_before_reassigning_a_stopped_writer(self):
        failure = self.oscillating_failure()
        proof = dict(task="T1", request=failure["id"], version=failure["version"], detail="只在跨店时拒绝")
        self.file("diagnosis.json", json.dumps(proof))
        opened = self.create("T1", "fix", {}, more=("--bug", "B1", "--progress", "diagnosis.json"))
        writer = opened["request"]
        self.threads["t" + str(self.n)]["status"] = "failed"
        progress = dict(task="T1", request=writer["id"], version=writer["version"], detail="已改权限判断",
                        remaining="补读回", files=self.code(value="checks")["files"])
        self.file("progress.json", json.dumps(progress))
        self.dispatch("T1", "fix", action="stopped", more=("--progress", "progress.json"))
        retry = ("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--previous", writer["id"],
                 "--request", "again", "--progress", "progress.json")
        self.file("diagnosis.json", "{}")
        self.assertIn("原件已变化", self.cmd("resume", "T1")["gate"]["reason"])
        self.reject(*retry, message="原件已变化")
        self.file("diagnosis.json", json.dumps(proof))
        self.assertEqual(self.cmd(*retry)["effect"], "create")

    def test_revisited_code_with_distinct_failure_evidence_can_progress(self):
        self.oscillating_failure(changed_evidence=True)
        self.stage("fix", lambda: {**self.code(value="v3"), "rootCause": "跨店失败", "fixedAt": AT},
                   more=("--bug", "B1"))
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 3)

    def test_many_repairs_keep_batch_numbers_and_recheck_each_actual_finding(self):
        self.use_prefix(LifecycleTest.two_fixes_prefix)
        for issue in ("B3", "B4", "B5"):
            self.stage("pre", self.defect(issue))
            self.reject("dispatch", "T1", "fix", "--round", 1, "--action", "open", "--request", "other",
                        "--bug", "missing")
            self.stage("fix", lambda: {**self.code(value=issue), "rootCause": "局部缺失", "fixedAt": AT},
                       more=("--bug", issue))
        task = self.model()["tasks"][0]
        self.assertEqual([row["index"] for row in task["batches"]], list(range(1, 6)))
        self.assertNotIn("budget", task)
        self.assertNotIn("limit", task)
        status = self.cmd("resume", "T1")["status"]
        self.assertEqual(status["used"], 5)
        self.assertNotIn("remaining", status)

    def test_bound_delegation_restriction_before_proxy_open(self):
        self.add(req=None)
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.threads["pm"] = {"parent": "main", "role": "lw-pm", "thread": "pm", "status": "completed",
                              "answer": {}, "isolation": "fork_turns=none"}
        flags = ("--owner", "pm", "--owner-role", "lw-pm")
        preview = self.dispatch("T1", "requirements", more=(*flags, "--preview"))
        self.assertEqual(preview["selected"]["effect"], "preview")
        self.assertNotIn("dispatches", self.model()["tasks"][0])
        with self.assertRaisesRegex(ValueError, "回执失效"):
            self.dispatch("T1", "requirements", action="proxy-open", more=flags)
        template = preview["selected"]["template"]
        self.threads["pm"]["answer"] = {k: template[k] for k in ("request", "task", "round", "stage", "version")}
        self.threads["pm"]["answer"]["delegation"] = "unavailable"
        proxied = self.dispatch("T1", "requirements", action="proxy-open", more=flags)
        self.assertEqual(proxied["request"]["via"], "proxy")
        self.assertEqual(proxied["request"]["restriction"]["thread"], "pm")

    def test_lock_time_withdrawal_and_malformed_scope_never_commit(self):
        self.register()
        cmd = ("open", "--title", "申请", "--source", "文档")
        self.permit(*cmd)
        common = self.tools["common"]
        acquire = common["writer_lock"]

        @contextmanager
        def withdraw(card):
            with acquire(card):
                self.auth.clear()
                yield

        with patch.dict(common, writer_lock=withdraw):
            self.reject(*cmd, message="本人决定")
        self.add()
        self.reject("draft", "T1", "--revision", 0, data={**self.target, "scope": []})
        self.reject("draft", "T1", "--revision", -1, data=self.target)
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        self.reject("draft", "T1", "--revision", 0, data={**self.target, "detail": "不同草案"})
        self.cmd("check")


def check_repair_orders(owner, *, takeover, stopped, swap, old_draft=False):
    # Keep both creation orders together. Each repair, handover or interrupted
    # recovery has its own test identity and its own pair of temporary projects.
    for early in (False, True):
        with owner.subTest(early=early, takeover=takeover, stopped=stopped, swap=swap, old_draft=old_draft):
            case = LifecycleTest()
            try:
                case.setUp()
                case.check_loaded_repair(takeover, early, stopped, swap=swap, old_draft=old_draft)
            finally:
                case.doCleanups()


def load_tests(loader, tests, pattern):
    from suite_workers import isolated
    return isolated(tests, __name__, first=(
        LifecycleTest.test_worktrees_reject_invalid_assignments_and_unmerged_prerequisites,
        LifecycleTest.test_worktrees_unlock_only_merged_slices_then_verify_exact_integration,
        LifecycleTest.test_changed_dependency_settles_loaded_repair_once_in_either_creation_order,
        LifecycleTest.test_split_repair_after_changed_prerequisite,
        LifecycleTest.test_failed_stage_stops_at_actual_blocker_and_old_handbook_remains_readable,
    ))


if __name__ == "__main__":
    unittest.main()
