"""Project write boundary. Only this test module substitutes the native Codex host."""
import concurrent.futures
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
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


class LifecycleTest(unittest.TestCase):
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
        (self.root / name).write_text(text, encoding="utf8")
        return {"source": name, "sha256": sha(text)}

    @contextmanager
    def session(self, project):
        def read(method, params):
            thread = params["threadId"]
            events = self.events.get(thread, [])
            if method == "thread/turns/list":
                turns = {key: [] for key, _ in events}
                for key, item in self.summaries.get(thread, []):
                    turns.setdefault(key, []).append(item)
                finished = {key for key, item in [*events, *self.summaries.get(thread, [])]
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

    def decision(self, project, sentence, *, previous=None, history=False, archived=False, successors=()):
        ref = self.auth.get(sentence)
        if project != self.root or not ref or (previous and previous != ref):
            raise ValueError("缺本人决定")
        if archived:
            self.assertTrue(previous and sentence.startswith(("确认采用用例 ", "确认按方案开工 ", "确认归档整项需求 ")))
            self.prior(project, ref["thread"])
        if history:
            self.assertTrue(previous and sentence.startswith("确认调整修复上限 "))
            for successor in successors:
                self.prior(project, successor)
        if ref["thread"] != self.host["main_thread"](project) and not (history or archived):
            raise ValueError("须核实当前主会话决定")
        return ref

    def prior(self, project, thread):
        if project != self.root or thread not in ("main", "next-main"):
            raise ValueError("旧主会话不属本项目")
        return thread

    def child(self, project, thread, *, parent, role, request=None, version=None, since=None, history=False):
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

    def receipt(self, project, thread, text, *, parent, previous=None, role, history=False):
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
            if stage == "requirements":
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

    def create(self, key, stage, report, more=()):
        self.n += 1
        row = self.dispatch(key, stage, more=more)
        self.assertEqual(row["effect"], "create")
        thread = "t" + str(self.n)
        if callable(report):
            report = report()
        if stage in ("test", "integration"):
            task = self.tools["by_id"](self.model()["tasks"], key)
            document = self.tools["life"]["dispatcher"]()["observation_document"]
            for i, obs in enumerate(report["observations"]):
                obs["at"] = datetime.now(timezone.utc).isoformat()
                proof = document(task, task["rounds"][-1], row["template"], obs)
                obs.update(self.file(f"evidence-{key}-{self.n}-{i}.json", json.dumps(proof)))
            for i, milestone in enumerate(report.get("milestones", [])):
                milestone.update(at=datetime.now(timezone.utc).isoformat(), candidateKey=row["candidateKey"])
                document = self.tools["life"]["dispatcher"]()["milestone_document"]
                proof = document(task, task["rounds"][-1], row["template"], milestone)
                milestone.update(self.file(f"milestone-{key}-{self.n}-{i}.json", json.dumps(proof)))
        self.threads[thread] = {"thread": thread, "parent": row["request"]["dispatcher"], "status": "completed",
                                "isolation": "fork_turns=none", "role": row["template"]["role"],
                                "created": self.creation(row),
                                "answer": {**row["template"], "report": deepcopy(report)}}
        self.dispatch(key, stage, action="created", more=("--thread", thread))
        return row

    def creation(self, opened):
        row = opened["request"]
        return row["id"], row["version"], row["history"][-1]["at"]

    def stage(self, stage, report, key="T1", more=()):
        self.create(key, stage, report, more=more)
        report = self.threads["t" + str(self.n)]["answer"]["report"]
        pending = self.dispatch(key, stage, action="receipt", data=report)
        self.assertEqual(pending["effect"], "relay")
        self.receive(pending)
        if pending["request"]["owner"] != pending["request"]["main"]:
            self.dispatch(key, stage, action="ack", more=("--by", "owner"))
        self.assertEqual(self.dispatch(key, stage, action="ack")["effect"], "advance")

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
        return {**PASS, "observations": [
            {**self.proof, "case": "C1", "scope": scope, "environment": "本地隔离", "input": "撤回",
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
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 1)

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
        self.stage("pre", self.defect("B1"))

    def split_fix(self, value="fixed"):
        front, back = (self.code(part, value) for part in ("front", "back"))
        return {**front, "files": front["files"] + back["files"], "rootCause": "统一接口", "fixedAt": AT}

    def reject_split_alias(self, *args, data=None):
        front, back = self.root / "front.py", self.root / "back.py"
        self.assertEqual(front.read_bytes(), back.read_bytes())
        back.unlink()
        os.link(front, back)
        self.reject(*args, data=data, message="同一文件")
        back.unlink()
        back.write_bytes(front.read_bytes())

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
        self.stage("pre", self.defect("B1"))
        self.check_split_repair(author)

    def check_split_repair(self, author):
        opened = self.create("T1", "fix", self.split_fix, more=("--bug", "B1"))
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

    def split_takeover(self, dependency):
        parent = self.params
        if dependency:
            self.split_failure(dependency)
        else:
            self.use_prefix(LifecycleTest.split_failure)
        self.approved("budget", "T1", "--limit", 1)
        old = self.create("T1", "fix", {}, more=("--bug", "B1"))["request"]
        self.threads["t" + str(self.n)]["status"] = "failed"
        partial = self.split_fix("partial")
        if not dependency:
            self.split_conflict()
        self.file("progress.json", json.dumps(dict(task="T1", request=old["id"], version=old["version"],
                  files=partial["files"], detail="已改入口", remaining="补读回")))
        stop = ("dispatch", "T1", "fix", "--round", 1, "--request", old["id"], "--action", "stopped",
                "--progress", "progress.json")
        self.reject_split_alias(*stop)
        self.cmd(*stop)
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
        self.reject_split_alias(*retry)
        new = self.cmd(*retry)
        self.assertEqual(new["request"]["batch"], old["batch"])
        self.threads["resume"] = dict(thread="resume", role="lw-bugfix", parent="main", isolation="fork_turns=none",
                                      created=self.creation(new), status="completed")
        self.cmd(*request, "created", "--thread", "resume")
        return request, new, original

    def test_split_repair_stopped_again_keeps_current_progress_and_single_debit(self):
        request, new, original = self.split_takeover(dependency=False)
        self.threads["resume"]["status"] = "failed"
        latest = self.split_fix("second")
        self.file("latest.json", json.dumps(dict(task="T1", request="takeover", version=new["template"]["version"],
                  files=latest["files"], detail="补读回", remaining="未实测")))
        stop = (*request, "stopped", "--progress", "latest.json")
        self.reject_split_alias(*stop)
        self.assertEqual(self.cmd(*stop)["request"]["written"]["source"], "latest.json")
        self.reject("dispatch", "T1", "fix", "--round", 2, "--request", "third", "--action", "retry",
                    "--previous", "takeover")
        result = self.cmd("resume", "T1")
        self.assertIn("已核实最新进展", result["gate"]["reason"])
        self.assertEqual(result["task"]["rounds"][0], original)
        self.assertEqual(len(result["task"]["batches"]), 1)
        self.assertEqual(result["status"]["remaining"], 0)

    def check_split_takeover(self, dependency):
        request, new, original = self.split_takeover(dependency)
        fixed = self.split_fix()
        self.threads["resume"]["answer"] = {**new["template"], "report": fixed}
        for action, data, effect in (("receipt", fixed, "relay"), ("ack", None, "advance")):
            self.reject_split_alias(*request, action, data=data)
            self.assertEqual(self.cmd(*request, action, data=data)["effect"], effect)
        pre = ("dispatch", "T1", "pre", "--round", 2, "--request", "again", "--action", "open")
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
        test = self.create("T1", "test", {**self.observations(), "regression": "跨店", "retested": ["B1"]})
        self.dispatch("T1", "test", action="receipt", data=self.threads["t" + str(self.n)]["answer"]["report"])
        ack = ("dispatch", "T1", "test", "--round", 2, "--request", test["request"]["id"], "--action", "ack")
        self.reject_split_alias(*ack)
        self.assertEqual(self.cmd(*ack)["effect"], "advance")
        task = self.model()["tasks"][0]
        self.assertEqual(task["rounds"][0], original)
        self.assertEqual(task["rounds"][1]["delivery"]["candidate"], "fixed")
        self.assertEqual([b["resumedBy"] for b in task["batches"]], ["takeover"])
        resumed = self.cmd("resume", "T1")
        self.assertEqual((resumed["gate"]["status"], resumed["status"]["remaining"]), ("verified", 0))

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
        self.assertEqual(resumed["status"]["remaining"], 2)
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
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 2)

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
        with self.assertRaisesRegex(ValueError, "原件已变化"):
            self.dispatch("T1", "develop", request="out")
        self.file("page.html", "<button>撤回</button>")
        self.threads["t1"]["answer"]["report"]["logic"]["basis"] = "变更结论"
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        with self.assertRaisesRegex(ValueError, "回执失效"):
            self.dispatch("T1", "develop", request="out")
        self.cmd("draft", "T1", "--revision", 1, data={**self.target, "scope": ["PC", "手机"]})
        self.reject(*approval)
        self.assertEqual(len(self.model()["tasks"][0]["drafts"]), 2)

    def test_deferred_task_survives_whole_and_is_not_delivered(self):
        self.target.update(scope=["PC", "手机"], acceptance=[CASE["rule"], "离线推送"],
                           acceptanceScope={"离线推送": ["手机"]})
        self.start()
        self.plan_round()
        self.deliver()
        self.add("T2")
        self.params["scope"] = ["手机"]
        self.cmd("prepare", "T2", "--round", 1, data=self.params)
        with self.assertRaisesRegex(ValueError, "尚未|缺少"):
            self.dispatch("T1", "archive-requirement", request="whole")
        self.approved("defer", "T2", "--round", 1, "--reason", "等待设备", "--next", "重选手机端版本")
        self.stage("archive-requirement", DUAL)
        self.approved("archive", "R17", "requirement", "--revision", 1)
        model = self.model()
        self.assertEqual([t["task"] for t in model["requirements"][0]["versions"][0]["delivery"]["tasks"]], ["T1"])
        self.assertFalse(any(r["action"] == "task" for r in model["receipts"]))
        self.assertEqual(self.cmd("resume", "T2")["status"]["status"], "deferred")
        self.assertNotIn("离线推送", model["requirements"][0]["versions"][0]["detail"])

    def test_mobile_deferral_never_waives_shared_pc_checks(self):
        self.target.update(scope=["PC", "手机"], acceptance=[CASE["rule"], "已审拒绝"])
        self.params["acceptance"] = [CASE["rule"]]
        self.start()
        self.plan_round()
        self.deliver()
        self.add("T2")
        del self.params["acceptance"]
        self.cmd("prepare", "T2", "--round", 1, data={**self.params, "scope": ["手机"]})
        self.approved("defer", "T2", "--round", 1, "--reason", "等待设备", "--next", "重新核对")
        self.reject("dispatch", "T1", "archive-requirement", "--request", "whole", "--round", 1, "--action",
                    "open", message="缺少必要验收依据：已审拒绝")
        self.reject("archive", "R17", "requirement", "--revision", 1, "--preview", message="已审拒绝")
        self.assertFalse(self.model()["requirements"][0]["versions"])

    def test_shared_rules_need_every_applicable_endpoint_or_explicit_deferral(self):
        first, second = CASE["rule"], "已审拒绝"
        self.target.update(scope=["PC", "手机"], acceptance=[first, second])
        self.start()
        self.params["integration"] = "required"
        archive = ("dispatch", "R17", "archive-requirement", "--round", 1, "--request", "whole", "--action", "open")
        for key, part, rule in (("T1", "PC", first), ("T2", "手机", second), ("T3", "手机", first)):
            if key != "T1":
                self.add(key)
            self.params.update(scope=[part], acceptance=[rule])
            self.design["cases"] = [{**CASE, "rule": rule}]
            self.plan_round(key)
            self.deliver(key)
            if key == "T2":
                self.reject(*archive, message=first + " · 手机")
        self.reject(*archive, message=second + " · PC")
        self.add("T4")
        self.params.update(scope=["PC"], acceptance=[second])
        self.cmd("prepare", "T4", "--round", 1, data=self.params)
        self.reject(*archive, message="尚未|缺少")
        self.approved("defer", "T4", "--round", 1, "--reason", "待确认设备", "--next", "补交 PC 拒绝场景")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        release = self.model()["requirements"][0]["versions"][0]["delivery"]
        self.assertEqual([d["task"] for d in release["deferred"]], ["T4"])
        self.assertEqual([d["task"] for d in release["tasks"]], ["T1", "T2", "T3"])

    def test_first_release_preserves_the_confirmed_title_of_a_new_requirement_after_rename(self):
        key = self.approved("open", "--key", "T1", "--title", "撤回接口", "--source", "spec.md",
                            "--new-requirement", "原始申请")["requirement"]
        self.add("T2", key)
        self.cmd("draft", key, "--revision", 0, data=self.target)
        self.stage("requirements", DUAL)
        self.plan_round()
        self.deliver()
        self.cmd("prepare", "T2", "--round", 1, data=self.params)
        self.approved("defer", "T2", "--round", 1, "--reason", "等设备", "--next", "补交详情")
        self.stage("archive-requirement", DUAL, key)
        saved = self.approved("archive", key, "requirement", "--revision", 1)["receipt"]
        item = self.model()["requirements"][0]
        self.assertEqual(item["title"], self.target["title"])
        self.assertEqual(item["versions"][0]["delivery"]["approvedTitle"], "原始申请")
        self.approved("reopen", "T2", "--round", 1)
        self.approved("link", "T2", "--requirement", key + "@1")
        self.cmd("draft", key, "--revision", 1, data={**self.target, "title": "撤回详情"})
        self.round = 2
        self.stage("requirements", DUAL, "T2")
        self.plan_round("T2")
        self.deliver("T2")
        original = next(s for s, ref in self.auth.items() if ref == saved["decision"])
        self.assertIn("原始申请", original)
        self.auth.pop(original)
        self.reject("archive", key, "requirement", "--revision", 2, "--preview", message="本人决定")
        self.auth[original] = saved["decision"]
        self.stage("archive-requirement", DUAL, key)
        self.approved("archive", key, "requirement", "--revision", 2)
        first, second = self.model()["requirements"][0]["versions"]
        self.assertEqual(first, item["versions"][0])
        self.assertEqual([r["task"] for r in second["delivery"]["tasks"]], ["T2"])

    def test_whole_counts_only_observed_integration_endpoints(self):
        self.target.update(scope=["PC", "手机"], acceptance=[CASE["rule"], "已审拒绝"],
                           acceptanceScope={CASE["rule"]: ["PC"], "已审拒绝": ["手机"]})
        self.params.update(scope=self.target["scope"], acceptance=[CASE["rule"]], integration="required")
        self.start()
        self.add("T2")
        self.plan_round()
        self.stage("develop", self.code())
        self.stage("pre", PASS)
        pc = self.observations()
        pc["observations"] = pc["observations"][:1]
        self.stage("integration", deepcopy(pc))
        self.stage("post", PASS)
        self.stage("test", pc)
        self.design["cases"] = [{**CASE, "rule": "已审拒绝"}]
        self.params.update(scope=["手机"], acceptance=["已审拒绝"], integration="single")
        self.plan_round("T2")
        self.deliver("T2")
        self.reject("dispatch", "R17", "archive-requirement", "--round", 1, "--request", "insufficient",
                    "--action", "open", message="跨端联调")
        self.reject("archive", "R17", "requirement", "--revision", 1, "--preview", message="跨端联调")
        self.assertFalse(self.model()["requirements"][0]["versions"])
        self.round = 2
        self.params.update(integration="required")
        self.plan_round("T2")
        self.deliver("T2")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        tasks = self.model()["requirements"][0]["versions"][0]["delivery"]["tasks"]
        self.assertEqual([(t["task"], t["round"]) for t in tasks], [("T1", 1), ("T2", 2)])

    def test_deferral_with_feature_revised_by_the_same_release(self):
        feature = ("feature", "--title", "既有撤回", "--detail", "原规则", "--source", "spec.md", "--role", "申请人",
                   "--baseline", "pc@1", "--environment", "本地隔离", "--proof", "source.py:1", "--quote", "rule='原规则'")
        self.file("source.py", "rule='原规则'")
        fid = self.approved(*feature)["id"]
        change = {"title": "既有撤回", "detail": "同店待审可撤回", "source": "spec.md", "scope": "PC", "id": fid,
                  "base": 1, "role": "申请人", "baseline": "pc@2", "environment": "本地隔离", "task": "T1"}
        self.target["changes"] = [change]
        self.start()
        self.add("T2")
        self.approved("link", "T1", "--feature", fid + "@1")
        self.plan_round()
        self.deliver()
        self.cmd("prepare", "T2", "--round", 1, data=self.params)
        self.approved("defer", "T2", "--round", 1, "--reason", "等设备", "--next", "补详情")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        model = self.model()
        original = model["tasks"][0]
        first = original["rounds"][0]
        adopted = self.tools["life"]["adopted"]
        with self.assertRaisesRegex(ValueError, "过期"):
            adopted(model, original)
        self.assertEqual(adopted(model, original, released_requirement="R17"), first["adopted"])
        self.approved("reopen", "T2", "--round", 1)
        self.approved("link", "T2", "--requirement", "R17@1", "--feature", fid + "@2")
        self.target.pop("changes")
        self.cmd("draft", "R17", "--revision", 1, data={**self.target, "detail": "补交详情"})
        self.round = 2
        self.stage("requirements", DUAL, "T2")
        self.plan_round("T2")
        self.deliver("T2")
        self.reject("approve", "T1", "both", "--round", 1, "--preview", message="目标或采用版")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 2)
        updated = self.model()
        self.assertEqual(updated["tasks"][0], original)
        self.assertEqual(updated["features"], model["features"])
        prior, later = updated["requirements"][0]["versions"]
        self.assertEqual(prior, model["requirements"][0]["versions"][0])
        self.assertEqual([row["task"] for row in later["delivery"]["tasks"]], ["T2"])
        self.assertEqual(adopted(updated, updated["tasks"][0], released_requirement="R17",
                                 released_round=first), first["adopted"])
        for field, value in (("detail", "不属于同次合并"), ("baseline", "pc@other"), ("revision", 3)):
            with patch.dict(updated["features"][0]["versions"][1], {field: value}):
                with self.assertRaises(ValueError):
                    adopted(updated, updated["tasks"][0], released_requirement="R17", released_round=first)
        with self.assertRaises(ValueError):
            adopted(updated, updated["tasks"][0], released_requirement="R17", released_round={**first, "round": 2})
        self.approved(*feature, "--id", fid, "--revision", 2)
        drift = self.model()
        with self.assertRaisesRegex(ValueError, "过期"):
            adopted(drift, drift["tasks"][0], released_requirement="R17", released_round=first)
        self.cmd("check")

    def test_same_scope_partial_deferral_requires_task_attribution_before_merging(self):
        change = {"title": "列表", "detail": "列表撤回", "source": "spec.md", "scope": "PC",
                  "role": "申请人", "baseline": "pc@123", "environment": "本地隔离"}
        self.target["changes"] = [change, {**change, "title": "详情", "detail": "详情撤回"}]
        self.start()
        self.add("T0", req=None)
        self.cmd("draft", "T0", "--revision", 0, data={k: v for k, v in self.target.items() if k != "changes"})
        self.stage("requirements", DUAL, "T0")
        self.plan_round("T0")
        self.deliver("T0")
        self.add("T2")
        for self.round in (1, 2):
            self.params["dependencies"] = ["T0"]
            self.plan_round()
            del self.params["dependencies"]
            self.deliver()
            self.cmd("prepare", "T2", "--round", self.round, data=self.params)
            self.approved("defer", "T2", "--round", self.round, "--reason", "等待设备", "--next", "核对详情")
            if self.round == 1:
                self.reject("dispatch", "R17", "archive-requirement", "--round", 1, "--request", "ambiguous",
                            "--action", "open", message="同端部分延期")
                self.assertFalse(self.model()["features"])
                self.approved("reopen", "T2", "--round", 1)
                for i, row in enumerate(self.target["changes"], 1):
                    row["task"] = "T" + str(i)
                self.cmd("draft", "R17", "--revision", 1, data=self.target)
                self.stage("requirements", DUAL)
        self.stage("archive-requirement", DUAL)
        self.approved("archive", "R17", "requirement", "--revision", 2)
        model = self.model()
        self.assertEqual([f["title"] for f in model["features"]], ["列表"])
        version = model["requirements"][0]["versions"][0]
        self.assertEqual(version["features"], [model["features"][0]["id"]])
        self.assertEqual([x["task"] for x in version["delivery"]["deferred"]], ["T2"])
        self.assertEqual(self.cmd("resume", "T2")["status"]["status"], "deferred")
        self.approved("reopen", "T2", "--round", 2)
        self.reject("prepare", "T2", "--round", 3, data=self.params, message="正式需求修订冲突")
        self.approved("link", "T2", "--requirement", "R17@1")
        self.cmd("draft", "R17", "--revision", 2, data={**self.target, "detail": "改为手机端补交详情",
                                                       "scope": ["手机"], "acceptanceScope": {CASE["rule"]: ["手机"]},
                                                       "changes": [{**self.target["changes"][1], "scope": "手机"}]})
        self.params.update(scope=["手机"], baseline=["mobile@2"])
        self.round = 3
        self.stage("requirements", DUAL, "T2")
        self.assertEqual(self.cmd("resume", "T1")["status"]["status"], "delivered")
        self.plan_round("T2")
        self.deliver("T2")
        archive = ("dispatch", "R17", "archive-requirement", "--round", 3, "--request", "later", "--action", "open")
        old = model["tasks"][0]["rounds"][-1]
        life = self.tools["life"]
        current_model = self.model()
        flow = life["Workflow"](current_model, self.root, self.host)
        verify = life["dispatcher"]()["execution_checks"]
        verify(flow, current_model["tasks"][0], old, old["reviews"][-1])
        for mismatch in ({"revision": 3}, {"target": "stale"}, {"acceptanceScope": {CASE["rule"]: ["手机"]}}):
            with self.assertRaisesRegex(ValueError, "目标或适用端"):
                verify(flow, current_model["tasks"][0], {**old, **mismatch}, old["reviews"][-1])
        source = old["reviews"][-1]["report"]["observations"][0]["source"]
        for path, reason in (("T0.py", "前置任务 T0"), (source, "原件")):
            original = (self.root / path).read_bytes()
            self.file(path, "已变化")
            self.reject(*archive, message=reason)
            (self.root / path).write_bytes(original)
        source_path = self.root / source
        source_path.unlink()
        self.reject(*archive, message="原件")
        source_path.write_bytes(original)
        saved = next(r for r in model["receipts"] if r["id"] == version["delivery"]["receipt"])
        revoked = next(text for text, ref in self.auth.items() if ref == saved["decision"])
        self.auth.pop(revoked)
        self.reject(*archive, message="本人决定")
        self.auth[revoked] = saved["decision"]
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 3)
        latest = self.model()
        previous, current = latest["requirements"][0]["versions"]
        self.assertEqual(previous, version)
        self.assertEqual([x["task"] for x in current["delivery"]["tasks"]], ["T2"])
        self.assertEqual([x["title"] for x in latest["features"]], ["列表", "详情"])
        self.assertEqual(latest["tasks"][0]["rounds"][-1], old)

    def deferred_prefix(self, same_release):
        self.start()
        self.add("T0", req="R17" if same_release else None)
        if not same_release:
            self.cmd("draft", "T0", "--revision", 0, data=self.target)
            self.stage("requirements", DUAL, "T0")
        self.plan_round("T0")
        self.deliver("T0")
        self.add("T2")
        self.params["dependencies"] = ["T0"]
        self.plan_round()
        self.deliver()
        del self.params["dependencies"]
        return self.reopen_deferred()

    def complete_deferred_scope(self, *, same_release, deliver=True,
                                authorize=True, before_plan=None):
        history = self.use_prefix(LifecycleTest.deferred_prefix, same_release)
        if before_plan:
            before_plan()
        self.plan_round("T2", authorize=authorize)
        if deliver:
            self.deliver("T2")
        return history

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

    def test_reopened_start_rejects_replacement_before_prepare(self):
        history = self.complete_deferred_scope(
            same_release=True, deliver=False, authorize=False,
            before_plan=lambda: self.code("T0", "2"),
        )
        args = ("approve", "T2", "both", "--round", 2)
        self.reject(*args, "--preview", message="开工前原件已变化.*T0.py")
        self.permit("approve", "T2", "cases", "--round", 2)
        self.reject(*args, message="开工前原件已变化.*T0.py")
        self.assertEqual(self.model()["requirements"][0]["versions"],
                         history["requirements"][0]["versions"])
        self.assertEqual(self.model()["tasks"][2]["rounds"][-1]["approvals"], {})

        self.code("T0", "1")
        self.approved(*args)

    def test_reopened_start_rechecks_original_after_preview(self):
        history = self.complete_deferred_scope(
            same_release=True, deliver=False, authorize=False,
        )
        self.approved("approve", "T2", "cases", "--round", 2)
        args = ("approve", "T2", "start", "--round", 2)
        self.permit(*args)
        self.code("T0", "2")
        self.reject(*args, message="开工前原件已变化.*T0.py")
        approvals = self.model()["tasks"][2]["rounds"][-1]["approvals"]
        self.assertEqual(set(approvals), {"cases"})

        self.code("T0", "1")
        first = self.cmd(*args)
        candidate = self.code("T0", "2")
        self.assertEqual(self.cmd(*args), first)
        self.stage("develop", candidate, "T2")
        self.stage("pre", PASS, "T2")
        self.stage("test", self.observations(), "T2")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 2)

        versions = self.model()["requirements"][0]["versions"]
        self.assertEqual(len(versions), 2)
        self.assertEqual(versions[0], history["requirements"][0]["versions"][0])
        self.assertEqual([r["task"] for r in versions[1]["delivery"]["tasks"]],
                         ["T2"])

    def test_reopened_start_checks_aliases_before_and_after_preview_but_allows_approved_edits(self):
        self.check_reopened_alias("./T0.py")

    def test_reopened_start_respects_filesystem_case(self):
        if (self.root / "SPEC.md").exists():  # setUp created spec.md
            self.check_reopened_alias("t0.py")
            return
        self.complete_deferred_scope(same_release=True, deliver=False, authorize=False,
                                     before_plan=lambda: self.params.update(files=["t0.py"]))
        self.code("t0", "separate")
        self.code("T0", "changed")
        self.assertFalse((self.root / "t0.py").samefile(self.root / "T0.py"))
        args = ("approve", "T2", "both", "--round", 2)
        self.permit(*args)
        (self.root / "T0.py").unlink()
        self.cmd(*args)

    def check_reopened_alias(self, alias):
        def replace_before_prepare():
            self.params["files"] = [alias]
            self.code("T0", "2")

        history = self.complete_deferred_scope(
            same_release=True, deliver=False, authorize=False, before_plan=replace_before_prepare,
        )
        self.approved("approve", "T2", "cases", "--round", 2)
        start = ("approve", "T2", "start", "--round", 2)
        self.reject(*start, "--preview", message="开工前原件已变化.*T0.py")
        self.code("T0", "1")
        self.permit(*start)
        self.code("T0", "2")
        self.reject(*start, message="开工前原件已变化.*T0.py")
        (self.root / "T0.py").unlink()
        self.reject(*start, message="开工前原件已变化.*T0.py")
        self.assertEqual(set(self.model()["tasks"][2]["rounds"][-1]["approvals"]), {"cases"})

        # An atomic replacement between the two path lookups changes the inode.
        workflow = self.tools["life"]["Workflow"]
        resolve = workflow.release_path
        self.code("replacement", "2")
        replacement = self.root / "replacement.py"

        def replace_after_lookup(flow, source):
            result = resolve(flow, source)
            if source == alias and replacement.exists():
                replacement.replace(self.root / "T0.py")
            return result

        self.code("T0", "1")
        with patch.object(workflow, "release_path", replace_after_lookup):
            self.reject(*start, message="开工前原件已变化.*[Tt]0.py")
        self.code("T0", "1")
        original = history["requirements"][0]["drafts"][0]["reviews"][-1]
        with patch.dict(self.threads[original["receipt"]["thread"]], status="active"):
            self.reject(*start, message="请复查归档.*回执失效")
        accepted = self.cmd(*start)
        report = self.code(alias.removesuffix(".py"), "2")
        self.assertEqual(self.cmd(*start), accepted)
        self.stage("develop", report, "T2")
        self.stage("pre", PASS, "T2")
        self.stage("test", self.observations(), "T2")
        self.stage("archive-requirement", DUAL, "R17")
        archive = ("archive", "R17", "requirement", "--revision", 2)
        self.permit(*archive)
        self.code("T0", "unexpected")
        self.reject(*archive, message="原件已变化")
        self.code("T0", "2")
        self.cmd(*archive)
        model = self.model()
        self.assertEqual(model["requirements"][0]["versions"][0], history["requirements"][0]["versions"][0])
        self.assertEqual(model["tasks"][:2], history["tasks"][:2])
        self.assertEqual(model["tasks"][2]["rounds"][-1]["candidate"], report)

    def test_reopened_start_keeps_archived_round_until_another_task_finishes_the_new_delivery(self):
        history = self.complete_deferred_scope(
            same_release=True, deliver=False, authorize=False,
            before_plan=lambda: self.params.update(files=["T0.py"]),
        )
        self.approved("approve", "T2", "cases", "--round", 2)
        start = ("approve", "T2", "start", "--round", 2)
        self.permit(*start)
        self.approved("link", "T0", "--requirement", "R17@1")
        self.code("T0", "2")
        self.reject(*start, message="开工前原件已变化.*T0.py")
        self.params["files"] = ["./T0.py"]
        self.plan_round("T0", authorize=False)
        self.reject(*start, message="开工前原件已变化.*T0.py")
        self.reject("approve", "T0", "both", "--round", 2, "--preview", message="开工前原件已变化")

        self.code("T0", "1")
        self.approved("approve", "T0", "both", "--round", 2)
        self.stage("develop", self.code("./T0", "2"), "T0")
        self.stage("pre", self.defect("B1"), "T0")
        self.stage("fix", lambda: {**self.code("./T0", "fixed"), "rootCause": "缺确认", "fixedAt": AT},
                   "T0", more=("--bug", "B1"))
        self.stage("pre", PASS, "T0")
        self.reject(*start, message="开工前原件已变化.*T0.py")

        # The pending repair belongs to T0 round 2, not the archived T0 round 1.
        self.approved("open", "--key", "T3", "--title", "独立范围", "--source", "spec.md", "--requirement", "R17@1")
        self.round = 1
        self.params["files"] = ["T3.py"]
        self.plan_round("T3")
        self.round = 2
        self.stage("test", {**self.observations(), "regression": "跨店仍拒绝", "retested": ["B1"]}, "T0")
        self.code("T0", "unexpected")
        self.reject(*start, message="原件已变化")
        self.code("T0", "fixed")
        self.cmd(*start)
        model = self.model()
        self.assertEqual(model["tasks"][1]["rounds"][0], history["tasks"][1]["rounds"][0])
        self.assertEqual(model["requirements"][0]["versions"], history["requirements"][0]["versions"])
        self.assertEqual(set(model["tasks"][2]["rounds"][-1]["approvals"]), {"cases", "start"})

    def test_reopened_delivery_must_prove_the_new_and_original_versions_of_shared_code(self):
        dispatch = self.dispatch

        def reuse_request(key, stage, **options):
            if stage == "archive-requirement":
                options["request"] = "q1"  # T1 already used this for the initial requirements review.
            return dispatch(key, stage, **options)

        # This scenario changes dispatch during setup, so run it with the patched instance.
        with patch.object(self, "dispatch", reuse_request):
            history = self.deferred_prefix(same_release=True)
            self.plan_round("T2")
        first = history["requirements"][0]["versions"][0]
        old = history["tasks"][1]["rounds"][0]  # T0 is both delivered and a prerequisite of T1.
        archive = ("dispatch", "R17", "archive-requirement", "--round", 2, "--request", "later", "--action", "open")
        self.stage("develop", self.code("T0", "2"), "T2")
        self.stage("pre", PASS, "T2")
        self.reject(*archive, message="尚未完成")
        self.stage("test", self.observations(), "T2")
        current = self.model()["tasks"][2]["rounds"][-1]
        self.assertNotEqual(old["candidate"]["files"], current["candidate"]["files"])
        proofs = [rd["reviews"][-1]["report"]["observations"][0]["source"] for rd in (old, current)]
        for path in ("T0.py", "T1.py", *proofs):
            original = (self.root / path).read_bytes()
            self.file(path, "意外改动")
            self.reject(*archive, message="原件")
            (self.root / path).write_bytes(original)
        candidate = self.tools["life"]["latest"](old["reviews"], "develop")
        for record in (candidate, old["reviews"][-1], history["requirements"][0]["drafts"][0]["reviews"][-1]):
            thread = self.threads[record["receipt"]["thread"]]
            with patch.dict(thread, status="active"):
                self.reject(*archive, message="回执失效")
        self.reject("archive", "R17", "requirement", "--revision", 2, "--preview", message="独立回执")
        self.stage("archive-requirement", DUAL, "R17")
        self.reject("archive", "R17", "requirement", "--revision", 2, message="本人决定")
        self.approved("archive", "R17", "requirement", "--revision", 2)
        result = self.model()
        self.assertEqual(result["tasks"][:2], history["tasks"][:2])
        previous, later = result["requirements"][0]["versions"]
        self.assertEqual(previous, first)
        self.assertEqual([r["task"] for r in later["delivery"]["tasks"]], ["T2"])
        self.assertEqual(later["delivery"]["tasks"][0]["delivery"], current["delivery"])

        # A third release touches another file. T2 remains the last verified writer of T0.py.
        self.approved("open", "--key", "T3", "--title", "补一处", "--source", "spec.md", "--requirement", "R17@2")
        self.cmd("draft", "R17", "--revision", 2, data={**self.target, "detail": "补一处"})
        self.round = 1
        self.stage("requirements", DUAL, "T3")
        self.plan_round("T3", authorize=False)
        self.code("T0", "1")
        self.reject("approve", "T3", "both", "--round", 1, "--preview", message="开工前原件已变化")
        self.code("T0", "2")
        self.approved("approve", "T3", "both", "--round", 1)
        self.deliver("T3")
        path = self.root / "T0.py"
        original = path.read_bytes()
        self.code("T0", "1")
        self.reject("archive", "R17", "requirement", "--revision", 3, "--preview", message="原件已变化")
        path.write_bytes(original)
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 3)
        versions = self.model()["requirements"][0]["versions"]
        self.assertEqual(versions[:2], [previous, later])
        self.assertEqual([r["task"] for r in versions[2]["delivery"]["tasks"]], ["T3"])

    def test_reopened_delivery_cannot_replace_an_unrelated_prerequisite_on_the_same_path(self):
        self.complete_deferred_scope(same_release=False, deliver=False)
        self.stage("develop", self.code("T0", "2"), "T2")
        self.stage("pre", PASS, "T2")
        self.stage("test", self.observations(), "T2")
        self.reject("archive", "R17", "requirement", "--revision", 2, "--preview", message="前置任务 T0")

    def test_formally_released_dependencies_keep_their_original_target_during_later_delivery(self):
        history = self.complete_deferred_scope(same_release=True)
        old = history["requirements"][0]["versions"][0]
        archive = ("dispatch", "R17", "archive-requirement", "--round", 2, "--request", "later", "--action", "open")
        page = self.card / "handbook.html"
        prior = self.tools["view"]()["render"](self.model(), legacy="lw02").encode()
        self.assertNotEqual(page.read_bytes(), prior)
        page.write_bytes(prior)
        self.assertEqual(self.cmd("resume", "T1")["status"]["status"], "delivered")
        self.assertEqual(page.read_bytes(), prior)
        self.reject("approve", "T0", "both", "--round", 1, "--preview", message="目标或采用版")
        path = self.root / "T0.py"
        original = path.read_bytes()
        self.file("T0.py", "已变化")
        self.reject(*archive, message="前置任务 T0")
        path.write_bytes(original)
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 2)
        published, later = self.model()["requirements"][0]["versions"]
        self.assertEqual(published, old)
        self.assertEqual([v["task"] for v in later["delivery"]["tasks"]], ["T2"])

    def test_successor_verifies_frozen_release_and_dependency_but_still_needs_fresh_current_approvals(self):
        history = self.complete_deferred_scope(same_release=False)
        self.host["main_thread"] = lambda p: "next-main"
        archive = ("dispatch", "R17", "archive-requirement", "--round", 2, "--request", "later", "--action", "open")
        self.reject(*archive, message="当前主会话")
        self.assertEqual(self.cmd("resume", "T0")["gate"]["status"], "paused")
        renew = ("approve", "T2", "both", "--round", 2)
        for line in self.cmd(*renew, "--preview")["decisions"]:
            self.auth[line] = {"thread": "next-main", "turn": "t2", "item": "new", "sha256": sha(line)}
        self.cmd(*renew)
        for old in history["receipts"]:
            if old["action"] not in ("requirement", "cases", "start"):
                continue
            line = next(s for s, ref in self.auth.items() if ref == old["decision"])
            self.auth[line] = {**old["decision"], "thread": "next-main"}
            self.reject(*archive, message="本人决定")
            self.auth[line] = old["decision"]
        self.stage("archive-requirement", DUAL, "R17")
        self.reject("archive", "R17", "requirement", "--revision", 2, message="本人决定")
        self.approved("archive", "R17", "requirement", "--revision", 2)
        self.assertEqual(self.model()["tasks"][:2], history["tasks"][:2])
        self.assertEqual(self.model()["receipts"][:len(history["receipts"])], history["receipts"])

    def test_replayed_defer_reopen_and_baseline_cannot_undo_later_decisions(self):
        self.use_prefix(LifecycleTest.start)
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        defer = ("defer", "T1", "--round", 1, "--reason", "等设备", "--next", "恢复")
        reopen = ("reopen", "T1", "--round", 1)
        original = self.approved(*defer)
        resumed = self.approved(*reopen)
        before = self.snapshot()
        self.assertEqual(self.cmd(*reopen)["receipt"], resumed["receipt"])
        self.assertEqual(self.cmd(*defer)["receipt"], original["receipt"])
        self.assertEqual(self.snapshot(), before)
        self.assertNotIn("deferred", self.model()["tasks"][0])
        line = self.permit(*defer)["decisions"][0]
        self.auth[line] = {**self.auth[line], "turn": "new-defer", "item": "new-human-message"}
        new = self.cmd(*defer)
        self.assertNotEqual(original["receipt"]["id"], new["receipt"]["id"])
        self.assertEqual(self.cmd(*defer), new)
        self.reject(*reopen, message="本人决定")
        self.approved(*reopen)
        a, b = (("link", "T1", "--baseline", x) for x in ("A", "B"))
        first = self.approved(*a)
        self.approved(*b)
        before = self.snapshot()
        retried = self.cmd(*a)
        self.assertEqual(retried["receipt"], first["receipt"])
        self.assertEqual(retried["context"], first["context"])
        self.assertEqual(self.snapshot(), before)
        line = self.permit(*a)["decisions"][0]
        self.auth[line] = {**self.auth[line], "turn": "new-baseline", "item": "another-message"}
        last = self.cmd(*a)
        self.assertEqual([c["baseline"] for c in self.model()["tasks"][0]["contexts"]], [["A"], ["B"], ["A"]])
        self.assertNotEqual(last["receipt"]["id"], first["receipt"]["id"])
        self.assertEqual(self.cmd(*a), last)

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
        for key, result in (("T1", PASS), ("T2", self.defect("B1"))):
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
        pending = self.dispatch("T2", "pre", request=saved["T2"], action="receipt", data=PASS)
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
        self.assertEqual(task["rounds"][0]["reviews"][-1]["report"], PASS)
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
        self.stage("pre", issue, "T2")
        self.stage("fix", lambda: {**self.code("T2", "fixed"), "rootCause": "缺二次确认", "fixedAt": AT},
                   key="T2", more=("--bug", "B1"))
        self.stage("pre", PASS, "T2")
        self.stage("test", {**self.observations(), "regression": "跨店回归", "retested": ["B1"]}, "T2")
        task = self.model()["tasks"][1]
        self.assertEqual(task["bugs"][0]["status"], "closed")
        self.assertEqual(len(task["bugs"][0]["findings"]), 2)
        self.assertEqual(len(task["batches"]), 1)
        self.assertEqual(self.cmd("resume", "T2")["status"]["remaining"], 1)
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

    def test_defect_budget_and_independent_retest(self):
        self.use_prefix(LifecycleTest.review_prefix)
        issue = {"id": "B1", "title": "没有二次确认", "scope": "PC", "foundAt": AT, **self.proof}
        failed = {"verdict": "fail", "kind": "code", "basis": "发现缺少确认", "issues": ["缺少确认"],
                  "bugs": [issue]}
        self.stage("pre", failed)
        self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "没有等待确认", "fixedAt": AT},
                   more=("--bug", "B1"))
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 1)
        self.reject("archive", "T1", "task", "--round", 1)
        self.stage("pre", PASS)
        self.stage("test", {**self.observations(), "regression": "跨店仍拒绝", "retested": ["B1"]})
        task = self.model()["tasks"][0]
        self.assertEqual(task["bugs"][0]["owner"], "未指定")
        self.assertEqual(task["bugs"][0]["status"], "closed")
        self.assertEqual(task["batches"][0]["status"], "verified")
        self.approved("budget", "T1", "--limit", 1)
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 0)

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

    def defect(self, key):
        return {"verdict": "fail", "kind": "code", "basis": "对照当前候选", "issues": ["遗漏 " + key],
                "bugs": [{"id": key, "title": "遗漏 " + key, "scope": "PC", "foundAt": AT, **self.proof}]}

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
        self.approved("budget", "T1", "--limit", 1)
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
        self.auth = {line: ref for line, ref in self.auth.items() if line.startswith("确认调整修复上限")}
        self.approved("approve", "T1", "both", "--round", 1)
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 0)
        with self.assertRaisesRegex(ValueError, "额度已用尽"):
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
        fixed = {**self.code(value="done"), "rootCause": "中断", "fixedAt": AT}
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
        self.assertEqual(len(task["budget"]), 1)
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 0)
        self.assertEqual(self.approved(*link)["context"], 1)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")

    def test_fix_proxy_and_replacement_recheck_budget_approval_and_overlapping_batches(self):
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
        self.approved("budget", "T1", "--limit", 1)
        self.reject(*proxy, message="额度已用尽")
        self.approved("budget", "T1", "--limit", 2)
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
        self.approved("budget", "T1", "--limit", 1)
        self.reject(*retry, message="额度已用尽")
        self.approved("budget", "T1", "--limit", 2)
        replacement = self.cmd(*retry)
        self.assertEqual((replacement["effect"], replacement["request"]["batch"]),
                         ("create", first["request"]["batch"]))
        self.assertEqual(self.cmd(*retry)["effect"], "lookup")
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 1)

    def test_repair_crosses_corrected_target_only_with_its_progress_and_fresh_approvals(self):
        self.use_prefix(LifecycleTest.two_candidates_prefix)
        developer = self.model()["tasks"][0]["rounds"][0]["reviews"][-1]["receipt"]["thread"]
        self.approved("budget", "T1", "--limit", 1)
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
        fixed = {**self.code(value="done"), "rootCause": "缺少读回", "fixedAt": AT}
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
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 0)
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
        self.approved("budget", "T1", "--limit", 0)
        self.reject(*retry, message="额度")
        self.approved("budget", "T1", "--limit", 1)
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
        fixed = {**self.code(value="fixed"), "rootCause": "缺少读回", "fixedAt": AT}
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
        for takeover in (False, True):
            for early in (False, True):
                for stopped in (False, True):
                    with self.subTest(takeover=takeover, early=early, stopped=stopped):
                        case = LifecycleTest()
                        try:
                            case.setUp()
                            case.check_loaded_repair(takeover, early, stopped)
                        finally:
                            case.doCleanups()

    def test_unchanged_dependency_settles_loaded_continuation_in_either_creation_order(self):
        for early in (False, True):
            for stopped in (False, True):
                with self.subTest(early=early, stopped=stopped):
                    case = LifecycleTest()
                    try:
                        case.setUp()
                        case.check_loaded_repair(True, early, stopped, swap=False)
                    finally:
                        case.doCleanups()

    def test_previous_draft_cannot_become_valid_when_the_successor_writes_its_claimed_bytes(self):
        for swap in (False, True):
            for early in (False, True):
                for stopped in (False, True):
                    with self.subTest(swap=swap, early=early, stopped=stopped):
                        case = LifecycleTest()
                        try:
                            case.setUp()
                            case.check_loaded_repair(True, early, stopped, swap=swap, old_draft=True)
                        finally:
                            case.doCleanups()

    def loaded_repair_prefix(self):
        self.use_prefix(LifecycleTest.prerequisite_prefix)
        self.params = dict(self.params, dependencies=["T0"], files=["T1.py", "new.py"])
        self.plan_round()
        self.stage("develop", self.code())
        failure = self.defect("B1")
        failure["bugs"][0].update(self.file("bug-source.txt", "缺少读回"))
        self.stage("pre", failure)
        self.approved("budget", "T1", "--limit", 1)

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
                                                         rootCause="缺少读回", fixedAt=AT)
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
        changed = dict(self.code(value="latest"), rootCause="缺少读回", fixedAt=AT)
        changed["files"].append(self.file("new.py", "latest"))
        if not stopped:
            writer["answer"] = {**opened["template"], "report": changed}
        if takeover:
            if old_draft:
                self.assertEqual(prior_writer["answer"]["report"], changed)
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
                self.reject("prepare", "T1", "--round", 2, data=child, message="在途修复")
                gate = self.cmd("resume", "T1")["gate"]
                self.assertEqual(gate["status"], "paused")
                self.assertIn("已接手一次", gate["reason"])
                self.assertIn("请本人决定", gate["next"])
                if not swap:
                    self.assertIn("已核实最新进展", gate["reason"])
                    self.file("last.json", "{}")
                    self.assertIn("last.json", self.cmd("resume", "T1")["gate"]["reason"])
                    self.file("last.json", json.dumps(progress))
                    self.file("new.py", "tampered")
                    self.assertIn("new.py", self.cmd("resume", "T1")["gate"]["reason"])
                    self.file("new.py", "latest")
                    self.assertEqual(self.cmd("resume", "T1")["gate"], gate)
                self.reject("dispatch", "T1", "fix", "--round", 1, "--action", "retry", "--request", "another",
                            "--previous", "writer", message="重请一次|前置交付")
            else:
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
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 0)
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
        self.approved("budget", "T1", "--limit", 1)
        old = self.create("T1", "fix", {}, more=("--bug", "B1"))["request"]
        previous = self.threads["t" + str(self.n)]
        previous["status"] = "failed"
        partial = self.code(value="partial")
        files = [*partial["files"], self.file("extra.py", "before takeover")]
        draft = dict(partial, rootCause="缺少读回", fixedAt=AT,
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
        fixed = dict(self.code(value="done"), rootCause="缺少读回", fixedAt=AT)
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
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 0)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_same_main_reconfirms_current_limit_after_intervening_message_without_resetting_usage(self):
        self.use_prefix(LifecycleTest.review_prefix)
        args = ("budget", "T1", "--limit", 2)
        first = self.approved(*args)
        self.stage("pre", self.defect("B1"))
        self.stage("fix", lambda: {**self.code(value="fixed"), "rootCause": "缺确认", "fixedAt": AT},
                   more=("--bug", "B1"))
        self.stage("pre", self.defect("B2"))
        old = next(text for text in self.auth if text.startswith("确认调整修复上限"))
        self.auth.pop(old)
        self.reject(*args, message="本人决定")
        self.reject("dispatch", "T1", "fix", "--round", 1, "--request", "new", "--action", "open",
                    "--bug", "B2", message="无法核实本任务修复上限")
        sentence, = self.cmd(*args, "--preview")["decisions"]
        self.auth[sentence] = {"thread": "main", "turn": "after-question", "item": "again", "sha256": sha(sentence)}
        renewed = self.cmd(*args)
        self.assertNotEqual(first["receipt"]["id"], renewed["receipt"]["id"])
        self.assertEqual(self.cmd(*args), renewed)
        task = self.model()["tasks"][0]
        self.assertEqual([change["used"] for change in task["budget"]], [0, 1])
        self.assertEqual(task["budget"][0]["receipt"], first["receipt"]["id"])
        self.assertEqual(renewed["receipt"]["decision"], self.auth[sentence])
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 1)
        retry = self.dispatch("T1", "fix", request="new", more=("--bug", "B2"))
        self.assertEqual((retry["effect"], retry["request"]["batch"]["index"]), ("create", 2))

    def test_same_limit_uses_latest_explicit_host_message_and_rejects_withdrawal(self):
        self.add(req=None)
        args = ("budget", "T1", "--limit", 1)
        native = run_path(str(SCRIPT.with_name("codex_host.py")))["require_decision"]

        def message(key, text):
            item = {"type": "userMessage", "clientId": "native", "id": key, "content": [{"type": "text", "text": text}]}
            self.events.setdefault("main", []).insert(0, ("turn-" + key, item))

        def read_main(method, params):
            self.assertEqual(method, "thread/read")
            self.assertEqual(params, {"threadId": "main", "includeTurns": False})
            return {"thread": dict(id="main", originator=native.__globals__["DESKTOP"], cwd=str(self.root),
                                   threadSource="user", source="vscode", sessionId="session",
                                   parentThreadId=None, attachedToThreadId=None, forkedFromId=None)}

        @contextmanager
        def session(project):
            self.assertEqual(project, self.root)
            yield read_main

        with patch.dict(native.__globals__, session=session, _main=lambda call, project: "main", _items=self.items), \
                patch.dict(self.host, require_decision=native):
            first, = self.cmd(*args, "--preview")["decisions"]
            message("first", first)
            original = self.cmd(*args)
            message("question", "现在进度怎么样了？")
            self.reject(*args)
            second, = self.cmd(*args, "--preview")["decisions"]
            self.assertNotEqual(first, second)
            message("quote", "是要我说「" + second + "」吗？")
            self.reject(*args)
            message("renew", second)
            renewed = self.cmd(*args)
            self.assertEqual(renewed["receipt"]["decision"]["item"], "renew")
            self.assertEqual(self.cmd(*args), renewed)
            model = self.model()
            self.assertIn(original["receipt"], model["receipts"])
            flow = self.tools["life"]["Workflow"](model, self.root, self.host)
            verify = self.tools["life"]["dispatcher"]()["check_budget"]
            self.assertEqual(verify(flow, model["tasks"][0]), 1)
            message("stop", "我撤销调整修复上限的决定")
            self.reject(*args)
            with self.assertRaisesRegex(ValueError, "无法核实"):
                verify(flow, model["tasks"][0])

    def two_fixes_prefix(self):
        self.use_prefix(LifecycleTest.review_prefix)
        budget = ("budget", "T1", "--limit", 3)
        self.approved(*budget)
        for issue in ("B1", "B2"):
            self.stage("pre", self.defect(issue))
            self.stage("fix", lambda: {**self.code(value=issue), "rootCause": "漏判状态", "fixedAt": AT},
                       more=("--bug", issue))
        return budget

    def test_third_main_must_check_the_intermediate_main_before_spending_added_budget(self):
        self.use_prefix(LifecycleTest.two_fixes_prefix)
        self.stage("pre", self.defect("B3"))
        for main in ("next-main", "third-main"):
            self.host["main_thread"] = lambda p, thread=main: thread
            self.auth = {k: v for k, v in self.auth.items() if k.startswith("确认调整修复上限 ")}
            self.approved("approve", "T1", "both", "--round", 1)

        def interrupted(project, sentence, **options):
            if options.get("history"):
                self.assertEqual(options["successors"], ["next-main"])
                raise ValueError("中间主会话撤销追加")
            return self.decision(project, sentence, **options)

        with patch.dict(self.host, require_decision=interrupted):
            self.reject("dispatch", "T1", "fix", "--round", 1, "--action", "open", "--request", "third",
                        "--bug", "B3", message="中间主会话撤销追加")
        self.assertEqual(len(self.model()["tasks"][0]["batches"]), 2)
        request = self.dispatch("T1", "fix", request="third", more=("--bug", "B3"))
        self.assertEqual((request["effect"], request["request"]["batch"]["index"]), ("create", 3))

    def test_uncreated_only_successor_is_checked_before_proxy(self):
        self.check_settlement_main("uncreated")

    def test_stopped_only_successor_is_checked_before_charged_takeover(self):
        self.check_settlement_main("stopped")

    def check_settlement_main(self, action):
        budget = self.use_prefix(LifecycleTest.two_fixes_prefix)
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
        self.auth = {k: v for k, v in self.auth.items() if k.startswith("确认调整修复上限 ")}
        self.assertEqual(self.cmd(*args, "--request", original["request"]["id"], "--action", action)["effect"],
                         "blocked")
        self.host["main_thread"] = lambda p: "third-main"
        self.approved("approve", "T1", "both", "--round", 1)
        historical = self.model()
        task = historical["tasks"][0]
        event = task["dispatches"][original["request"]["id"]]["history"][-1]
        self.assertEqual(event.pop("main"), "next-main")
        life = self.tools["life"]
        with self.assertRaisesRegex(ValueError, "缺少处理该事件的主会话"):
            life["dispatcher"]()["check_budget"](life["Workflow"](historical, self.root, self.host), task)
        for reason in ("中间主会话撤销追加", "中间主会话不可用"):
            def withdrawn(project, sentence, **opts):
                if "next-main" in opts.get("successors", []):
                    raise ValueError(reason)
                return self.decision(project, sentence, **opts)

            with patch.dict(self.host, require_decision=withdrawn):
                self.reject(*retry, message=reason)
            self.assertEqual(len(self.model()["tasks"][0]["batches"]), used)
        self.approved(*budget)
        self.assertEqual(self.cmd(*retry)["effect"], "create")
        self.assertEqual(self.cmd(*retry)["effect"], "lookup")
        task = self.model()["tasks"][0]
        self.assertEqual(len(task["batches"]), used)
        self.assertEqual([b["used"] for b in task["budget"]], [0, used])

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

    def test_unavailable_budget_stays_paused_until_same_limit_is_explicitly_reconfirmed(self):
        self.use_prefix(LifecycleTest.review_prefix)
        self.stage("pre", self.defect("B1"))
        args = ("budget", "T1", "--limit", 1)
        first = self.approved(*args)
        self.host["main_thread"] = lambda p: "next-main"
        self.auth.clear()
        self.approved("approve", "T1", "both", "--round", 1)
        with self.assertRaisesRegex(ValueError, "无法核实本任务修复上限 1 轮"):
            self.dispatch("T1", "fix", request="repair", more=("--bug", "B1"))
        self.reject(*args, message="本人决定")
        renewed = self.approved(*args)
        self.assertEqual(renewed, self.cmd(*args))
        self.assertNotEqual(renewed["receipt"]["id"], first["receipt"]["id"])
        self.assertEqual(self.dispatch("T1", "fix", request="repair", more=("--bug", "B1"))["effect"], "create")
        task = self.model()["tasks"][0]
        self.assertEqual([b["receipt"] for b in task["budget"]], [first["receipt"]["id"], renewed["receipt"]["id"]])
        self.assertEqual(task["limit"], 1)
        self.assertFalse(task.get("batches"))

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
            self.dispatch("T1", "pre", action="receipt", data=PASS)
        self.assertEqual(before, self.snapshot())
        self.approved("approve", "T1", "both", "--round", 1)
        receipt = self.dispatch("T1", "pre", action="receipt", data=PASS)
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
        pending = self.dispatch("T2", "pre", request=request, action="receipt", data=PASS)
        self.assertTrue(pending["request"]["held"])
        self.assertEqual(self.dispatch("T2", "pre", request=request, action="ack")["effect"], "relay")
        self.reject("prepare", "T2", "--round", 2, data=self.params, message="收讫")
        self.receive(pending)
        closed = self.dispatch("T2", "pre", request=request, action="inspect")
        self.assertEqual((closed["request"]["state"], closed["effect"]), ("done", "blocked"))
        self.assertEqual(closed["request"]["answer"], PASS)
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
        self.assertEqual(self.cmd("resume", "T2")["status"]["remaining"], 2)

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
        self.stage("pre", failure, "T2")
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
        self.assertIn("任务修复已用 0 轮", html)
        self.assertNotIn("业务验收 已通过", html)

    def test_two_repairs_share_one_budget_and_block_a_third(self):
        self.use_prefix(LifecycleTest.review_prefix)
        failed = {"verdict": "fail", "kind": "code", "basis": "复核确认", "issues": ["缺二次确认"],
                  "bugs": [{"id": "B1", "title": "缺二次确认", "scope": "PC", "foundAt": AT, **self.proof}]}
        for value in ("pc-only", "partial"):
            self.stage("pre", failed)
            self.stage("fix", lambda: {**self.code(value=value), "rootCause": "局部缺失", "fixedAt": AT},
                       more=("--bug", "B1"))
        self.stage("pre", failed)
        with self.assertRaisesRegex(ValueError, "额度已用尽"):
            self.dispatch("T1", "fix", request="more", more=("--bug", "B1"))
        self.assertEqual(len(self.model()["tasks"][0]["bugs"]), 1)
        self.assertEqual(len(self.model()["tasks"][0]["bugs"][0]["findings"]), 3)
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 0)
        self.add("T2")
        self.assertEqual(self.cmd("resume", "T2")["status"]["remaining"], 2)
        self.reject("budget", "T1", "--limit", 3)
        self.approved("budget", "T1", "--limit", 3)
        self.assertEqual(self.cmd("resume", "T1")["status"]["remaining"], 1)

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


def load_tests(loader, tests, pattern):
    from suite_workers import isolated
    return isolated(tests, __name__, first=(
        LifecycleTest.test_changed_dependency_settles_loaded_repair_once_in_either_creation_order,
        LifecycleTest.test_previous_draft_cannot_become_valid_when_the_successor_writes_its_claimed_bytes,
        LifecycleTest.test_split_repair_after_changed_prerequisite,
        LifecycleTest.test_same_scope_partial_deferral_requires_task_attribution_before_merging,
    ))


if __name__ == "__main__":
    unittest.main()
