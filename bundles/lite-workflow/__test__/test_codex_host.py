"""Test the immutable Desktop record boundary with synthetic protocol replies."""
from contextlib import contextmanager
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from runpy import run_path
import shlex
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/requirement-flow/scripts"
sys.path.insert(0, str(SCRIPTS))
import codex_host as host

CONFIRM = "确认保存业务地图 门店申请 · 3 份资料的索引与解读 [0123456789abcdef]"
LIFE = run_path(str(SCRIPTS / "lifecycle.py"))


def decision(text, key="m1"):
    return {"turnId": "t1", "item": {"type": "userMessage", "id": key, "clientId": "native",
                                     "content": [{"type": "text", "text": text}]}}


def approvals(title="申请", scope=("PC",), environment="本地", version="v1", task="T1"):
    """Exercise the same preview templates used by approve ... both."""
    flow = LIFE["Workflow"]({}, None, {}, preview=True)
    flow.planning = lambda task, rd, key: {"version": version}
    rd = dict(round=1, revision=1, scope=list(scope), environment=environment,
              generation=dict(design=1, plan=1), approvals={})
    for key in ("cases", "start"):
        flow.approve({"id": task, "title": title}, rd, key)
    return flow.sentences


class TestDesktop(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name).resolve()
        self.rows = [decision(CONFIRM)]
        self.history = {}
        self.spawn = {"parent_thread_id": "root", "depth": 1, "agent_path": "/root/reviewer",
                      "fork_turns": "none"}
        self.root = dict(id="root", originator=host.DESKTOP, threadSource="user", parentThreadId=None,
                         cwd=str(self.project), source="vscode", sessionId="session",
                         attachedToThreadId=None, forkedFromId=None, createdAt=90)
        self.child = {**self.root, "id": "executor", "parentThreadId": "root", "threadSource": "subagent",
                      "source": {"subAgent": {"thread_spawn": self.spawn}}, "createdAt": 100}
        self.threads = {"root": self.root, "executor": self.child}
        self.final = {"type": "agentMessage", "phase": "final_answer", "id": "i", "text": '{"ok":true}'}
        self.turns = [{"id": "review", "startedAt": 101, "status": "completed", "items": [self.final]}]
        self.parent_turns = {}
        self.child_items = [{"turnId": "review", "item": self.final}]
        self.per_page = 1
        self.turn_limit = 100

        @contextmanager
        def session(project):
            self.assertEqual(project, self.project)
            yield self.call

        for target in [patch.dict(os.environ, CODEX_SESSION_ID="session", CODEX_THREAD_ID="root",
                                  CODEX_INTERNAL_ORIGINATOR_OVERRIDE=host.DESKTOP, CODEX_TOOL_CALL_ID="call"),
                       patch.object(host, "session", session)]:
            target.start()
            self.addCleanup(target.stop)

    def call(self, method, args):
        self.assertIn(method, host.READ_METHODS)
        identity = args["threadId"]
        if method == "thread/read":
            return {"thread": self.threads.get(identity)}
        if method == "thread/turns/list":
            rows = self.turns if identity == "executor" else self.parent_turns.get(identity)
            if rows is None:
                ids = dict.fromkeys(row["turnId"] for row in self.history.get(identity, self.rows))
                rows = [dict(id=key, items=[], status="inProgress") for key in ids]
            if args["sortDirection"] == "asc":
                rows = rows[::-1]
            offset = int(args.get("cursor") or "0")
            end = offset + min(self.turn_limit, args["limit"])
            return {"data": rows[offset:end], "nextCursor": str(end) if end < len(rows) else None}
        self.assertEqual(method, "thread/items/list")
        offset = int(args.get("cursor") or "0")
        rows = self.child_items if identity == "executor" else self.history.get(identity, self.rows)
        end = offset + min(self.per_page, args["limit"])
        return {"data": rows[offset:end], "nextCursor": str(end) if end < len(rows) else None}

    def test_read_methods_only(self):
        for name in ("thread/start", "turn/start", "config/value/write", "account/login/start"):
            with self.assertRaises(ValueError):
                host.rpc(self.project, name, {})

    def test_session_source_and_root_are_required(self):
        self.assertEqual(host.main_thread(self.project), "root")
        for key, value in {"source": "cli", "threadSource": "subagent", "originator": "",
                           "parentThreadId": "other", "cwd": str(self.project.parent),
                           "forkedFromId": "a", "attachedToThreadId": "a", "sessionId": "stale"}.items():
            with self.subTest(key=key), patch.dict(self.root, {key: value}), self.assertRaises(ValueError):
                host.require_decision(self.project, CONFIRM)
        with patch.dict(os.environ, CODEX_TOOL_CALL_ID=""), self.assertRaises(ValueError):
            host.main_thread(self.project)

    def test_paginated_multiple_exact_decisions_and_recheck(self):
        self.rows.insert(0, decision(approvals(title="退回")[1], "m2"))
        self.rows.insert(0, {"turnId": "t1", "item": self.final})
        ref = host.require_decision(self.project, CONFIRM)
        self.assertEqual(set(ref), {"thread", "turn", "item", "sha256"})
        self.assertEqual(ref["item"], "m1")
        self.assertEqual(ref, host.require_decision(self.project, CONFIRM, previous=ref))
        with self.assertRaises(ValueError):
            host.require_decision(self.project, CONFIRM, previous={**ref, "turn": "other"})
        self.rows.insert(0, decision("我撤销这个决定", "m3"))
        with self.assertRaises(ValueError):
            host.require_decision(self.project, CONFIRM, previous=ref)

    def test_status_question_neither_withdraws_nor_grants_a_decision(self):
        ref = host.require_decision(self.project, CONFIRM)
        for text in ("现在进度怎么样？", "进度如何?", "到哪一步了", "进度呢？", "现在做到哪了？",
                     "进度怎么样了？", "现在什么进度了？", "进展如何？", "进度？", "做得怎么样了", "到哪了？",
                     "进展到哪一步了？", "现在还要多久？", "能汇报一下进度吗？", "搞定了吗", "还要多久？", "做完了吗？", "给我看一下当前进度", "为什么这样设计？", "继续"):
            self.rows = [decision(text, "status"), decision(CONFIRM)]
            self.assertEqual(host.require_decision(self.project, CONFIRM, previous=ref), ref)
        for text in ("先停下，现在进度怎么样？", "进度如何？\n不要再改", "进度如何？改成跨店可用", "好的",
                     "继续，但只改前端", "汇报一下进度，暂停后端", "进度？撤回权限", "做完了吗？先停下", "为什么这样设计？不要改了", "解释一下，先别开发"):
            self.rows = [decision(text, "status"), decision(CONFIRM)]
            with self.assertRaises(ValueError):
                host.require_decision(self.project, CONFIRM, previous=ref)
        for text in ("进度如何？", "继续", "为什么这么做？"):
            self.rows = [decision(text)]
            with self.assertRaises(ValueError):
                host.require_decision(self.project, CONFIRM)
            self.rows = [decision(text, "later"), decision("停一下", "stop"), decision(CONFIRM)]
            with self.assertRaises(ValueError):
                host.require_decision(self.project, CONFIRM, previous=ref)

    def test_large_histories_still_check_late_conflicts_and_withdrawals(self):
        self.bound_event()
        self.per_page = 100
        event = self.rows[0]
        for size in (5364, 22000):
            with self.subTest(size=size):
                filler = [{"turnId": "busy", "item": {"type": "reasoning", "id": str(i)}}
                          for i in range(size - 1)]
                self.rows = [*filler, event]
                self.assertEqual(host.require_child(self.project, "executor", **self.binding)["createdAtMs"], 100300)
                mismatch = {**self.event, "id": "late", "agentPath": "/root/other"}
                self.rows = [event, *filler, {"turnId": "create", "item": mismatch}]
                with self.assertRaises(ValueError):
                    host.require_child(self.project, "executor", **self.binding)
                self.rows = [*filler, decision(CONFIRM)]
                ref = host.require_decision(self.project, CONFIRM)
                self.rows.insert(-1, decision("撤回保存", "m2"))
                with self.assertRaises(ValueError):
                    host.require_decision(self.project, CONFIRM, previous=ref)

    def test_retired_action_cannot_grant_work_or_be_used_as_a_decision(self):
        old = "确认调整修复上限 撤回 T1 上限3轮 [abcdef1234567890]"
        self.rows = [decision(old)]
        for target in [old, *approvals()]:
            with self.subTest(target=target), self.assertRaises(ValueError):
                host.require_decision(self.project, target)
        self.assertNotIn("budget", LIFE["LABELS"])

    def test_reread_ignores_tool_progress_but_not_changed_or_hidden_user_decisions(self):
        read = self.call
        self.per_page = 2
        tool = dict(type="commandExecution", id="latest", status="inProgress")
        self.rows = [dict(turnId="t1", item=tool), decision(CONFIRM), decision("旧讨论", "old")]
        for change in ("progress", "new-tool", "hidden", "same-id", "question"):
            def update(method, args):
                page = read(method, args)
                if method == "thread/items/list" and args.get("cursor") == "2":
                    tool["status"] = "completed"
                    if change == "same-id":
                        self.rows[1] = decision("撤回")
                    elif change == "question":
                        self.rows.insert(0, dict(turnId="t1", item={**self.final, "questions": [{}]}))
                    elif change in ("new-tool", "hidden"):
                        self.rows.insert(0, dict(turnId="t1", item=dict(type="reasoning", id="fresh")))
                        if change == "hidden":
                            self.rows.insert(1, decision("撤回", "stop"))
                            self.rows.insert(0, dict(turnId="t1", item=dict(type="reasoning", id="newer")))
                return page

            with self.subTest(change=change), patch.object(self, "call", update), \
                    patch.object(self, "rows", self.rows.copy()):
                if change in ("progress", "new-tool"):
                    self.assertEqual(host.require_decision(self.project, CONFIRM)["item"], "m1")
                else:
                    with self.assertRaises(ValueError):
                        host.require_decision(self.project, CONFIRM)

    def test_recheck_rejects_incomplete_head_or_disappearing_history(self):
        self.rows.insert(0, dict(turnId="t", item=dict(type="reasoning", id="latest")))
        read = self.call
        for incomplete in ("missing", "ended", "duplicate", "timeout"):
            count = 0

            def reread(method, args):
                nonlocal count
                page = read(method, args)
                if method == "thread/items/list" and args["cursor"] is None:
                    count += 1
                    if count == 2:
                        if incomplete == "missing":
                            page.pop("nextCursor")
                        elif incomplete == "ended":
                            page["nextCursor"] = None
                        elif incomplete == "duplicate":
                            page["data"] *= 2
                        else:
                            raise TimeoutError
                return page

            with self.subTest(incomplete=incomplete), patch.object(self, "call", reread), \
                    self.assertRaises(TimeoutError if incomplete == "timeout" else ValueError):
                host.require_decision(self.project, CONFIRM)
            self.assertEqual(count, 2)

    def test_early_match_never_bypasses_incomplete_duplicate_or_cyclic_pages(self):
        read = self.call
        self.rows = [decision(CONFIRM), decision("早先的讨论", "m2"), decision("更早的讨论", "m3")]
        for invalid in ({}, {"nextCursor": None, "data": []}, {"nextCursor": "1"},
                        {"nextCursor": 1}, {"data": [self.rows[0]]}, {"data": [decision(CONFIRM, "")]}):
            def corrupt(method, args):
                page = read(method, args)
                if method == "thread/items/list" and args.get("cursor") == "2":
                    if invalid:
                        page.update(invalid)
                    else:
                        page.pop("nextCursor")
                return page

            with self.subTest(invalid=invalid), patch.object(self, "call", corrupt), self.assertRaises(ValueError):
                host.require_decision(self.project, CONFIRM)
        with patch.object(host, "MAX_PAGES", 3):
            self.assertEqual(host.require_decision(self.project, CONFIRM)["item"], "m1")
            self.rows.append(decision("再早的讨论", "m4"))
            with self.assertRaisesRegex(ValueError, "新开同项目主会话"):
                host.require_decision(self.project, CONFIRM)

    def test_session_timeout_is_shared_and_not_reset_by_each_page(self):
        session = run_path(str(SCRIPTS / "codex_host.py"))["session"]
        proc = Mock(stdin=io.StringIO(), stdout=io.StringIO(
            ''.join(json.dumps({"id": k, "result": {}}) + "\n" for k in range(1, 4))))
        clock = SimpleNamespace(monotonic=Mock(side_effect=[0, 1, 10, 16]))
        with patch.dict(session.__wrapped__.__globals__, time=clock), patch.object(subprocess, "Popen", return_value=proc):
            with self.assertRaisesRegex(TimeoutError, "核验上限"), session(self.project) as call:
                self.assertEqual(call("thread/items/list"), {})
                call("thread/items/list")

    def test_references_quotes_and_ambiguity_never_grant(self):
        for value in ("如何保存？", "已经回复了「" + CONFIRM + "」", CONFIRM + "？", "用户说 " + CONFIRM,
                      "不要" + CONFIRM, CONFIRM + "\n暂不确认", "同意", CONFIRM.replace("0123", "1234")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.rows = [decision(value)]
                host.require_decision(self.project, CONFIRM)
        self.rows = [decision(CONFIRM)]
        self.rows[0]["item"].pop("clientId")
        with self.assertRaises(ValueError):
            host.require_decision(self.project, CONFIRM)

    def test_same_prefix_task_ids_can_be_combined_without_accepting_another_version(self):
        first, second = ["A" * 36 + suffix for suffix in ("1", "2")]
        one, two = [approvals("撤销订单", task=key) for key in (first, second)]
        self.assertNotEqual(one[0].split()[2], two[0].split()[2])
        self.rows = [decision("\n".join([*one, *two]))]
        for line in [*one, *two]:
            ref = host.require_decision(self.project, line)
            self.assertEqual(host.require_decision(self.project, line, previous=ref), ref)
        for line in (approvals(version="v2", task=first)[0], one[0].split("[")[0] + "[ffff0000ffff0000]"):
            self.rows = [decision("\n".join([*one, *two, line]))]
            with self.assertRaises(ValueError):
                host.require_decision(self.project, one[0])

    def test_assignment_previews_keep_long_requirement_identity_and_formal_revision(self):
        project = run_path(str(SCRIPTS / "project.py"))

        def preview(command, key, title="甲", version=0, task="T1"):
            project["item_id"](key)
            owner = dict(id=key, title=title, versions=[{}] * version)
            tasks = [] if command == "open" else [dict(id=task, title="撤销", contexts=[])]
            model = dict(tasks=tasks, requirements=[owner], receipts=[])
            flow = project["life"]["Workflow"](model, self.project, {}, preview=True)
            args = SimpleNamespace(command=command, key=task, title="撤销", task=task, source="本人要求",
                                   detail=None, requirement=[f"{key}@{version}"], new_requirement=None,
                                   baseline=None, feature=None, data=None)
            result = project["assignment"](flow, args)
            line, = flow.sentences
            self.assertEqual(line[-17:-1], result["receipt"]["id"][8:24])
            return line

        for command in ("open", "link"):
            for size in (280, 281, 282, 4096):
                key = "R" * size
                line = preview(command, key)
                with self.subTest(command=command, size=size):
                    self.assertIn(" 正式版0 [", line)
                    if size <= 281:
                        self.assertIn(f" 补充甲 {key} 正式版0 ", line)
                    self.rows = [decision(line)]
                    ref = host.require_decision(self.project, line)
                    self.assertEqual(host.require_decision(self.project, line, previous=ref), ref)
            stem = "撤回授权" * 100
            title = "暂停撤销" * 15
            a, b = [preview(command, stem + tail, title, 12, "T" * 290 + tail) for tail in ("甲", "乙")]
            self.assertNotEqual(a.split()[-3], b.split()[-3])
            self.assertEqual(a.split()[-3], stem[:36] + "·" + LIFE["digest"](stem + "甲")[:16])
            self.assertIn(" 正式版12 [", a)
            self.rows = [decision("\n".join([a, b, *approvals("撤销订单")]))]
            for line in (a, b, *approvals("撤销订单")):
                self.assertEqual(host.require_decision(self.project, line)["item"], "m1")
            for other in (a.replace("正式版12", "正式版1"), a.replace("补充", "不同意补充"),
                          a.replace(a.split()[-3], b.split()[-3]), a + "\n先别登记",
                          a.replace(a.split()[-3], a.split()[-3][:-1] + "G"),
                          preview(command, stem + "乙", title, 12, "T" * 290 + "甲")):
                self.rows = [decision(other, "m2"), decision(a)]
                with self.assertRaises(ValueError):
                    host.require_decision(self.project, a)

    def test_old_truncated_key_is_only_accepted_for_the_exact_recorded_receipt(self):
        lines = approvals(task="A" * 37)
        old = "\n".join(line.replace(line.split()[2], "A" * 36) for line in lines)
        self.rows = [decision(old)]
        ref = dict(thread="root", turn="t1", item="m1", sha256=sha256(old.encode()).hexdigest())
        for line in lines:
            for archived in (False, True):
                self.assertEqual(host.require_decision(self.project, line, previous=ref, archived=archived), ref)
            for previous in (None, {**ref, "item": "other"}, {**ref, "sha256": "a" * 64}):
                with self.assertRaises(ValueError):
                    host.require_decision(self.project, line, previous=previous)
        self.rows.insert(0, decision(old.splitlines()[0].split("[")[0] + "[0011223344556677]", "edited"))
        with self.assertRaises(ValueError):
            host.require_decision(self.project, lines[0], previous=ref)

    def test_generated_titles_are_not_withdrawals_or_interchangeable_after_truncation(self):
        sentence = run_path(str(SCRIPTS / "lifecycle.py"))["sentence"]
        title = "撤销申请" * 12

        def opening(suffix):
            subject = title + suffix
            return sentence("open", "T1", subject, "0", 0, {"title": subject}, "独立任务")[0]

        current, other = opening("甲"), opening("乙")
        self.assertEqual(current.rsplit(" ", 1)[0], other.rsplit(" ", 1)[0])
        self.assertNotEqual(current, other)
        self.rows = [decision(current)]
        ref = host.require_decision(self.project, current)
        self.assertEqual(host.require_decision(self.project, current, previous=ref), ref)
        with self.assertRaises(ValueError):
            host.require_decision(self.project, other)
        for message in ("我撤销本单授权", "确认撤销授权 [aaaaaaaaaaaaaaaa]", current + "，撤销",
                        current + "\n不要执行", "上次说的" + current, "先不处理，暂停执行"):
            with self.subTest(message=message), self.assertRaises(ValueError):
                self.rows = [decision(message, "m2"), decision(current)]
                host.require_decision(self.project, current, previous=ref)

    def test_prior_batched_decision_can_be_replayed_but_cannot_grant_new_work(self):
        old = "确认调整修复上限 撤回 T1 上限3轮 [abcdef1234567890]"
        current = approvals("撤销订单")[1]
        text = current + "\n" + old
        ref = dict(thread="root", turn="t1", item="m1", sha256=sha256(text.encode()).hexdigest())
        self.rows = [decision(text)]
        self.assertEqual(host.require_decision(self.project, current, previous=ref), ref)
        with self.assertRaises(ValueError):
            host.require_decision(self.project, current)
        with self.assertRaises(ValueError):
            host.require_decision(self.project, old, previous=ref)
        self.rows.insert(0, decision("撤销授权", "m3"))
        with self.assertRaises(ValueError):
            host.require_decision(self.project, current, previous=ref)

    def test_separate_retired_record_only_allows_rechecking_existing_decisions(self):
        user = {"id": "T1", "title": "撤回"}
        flow = LIFE["Workflow"]({"receipts": []}, self.project, vars(host))
        original = ("start", user, "1", 1, {}, "目标1 版v1 本地 PC 含范围内修复与复验", {})
        line = LIFE["sentence"]("start", user["id"], user["title"], *original[2:-1])[0]
        self.rows = [decision(line)]
        receipt = flow.decision(*original)
        binding = {"from": 2, "to": 7, "used": 0, "index": 1}
        key = LIFE["decision_key"]("budget", "T1", "7", 0, binding)
        old = f"确认调整修复上限 撤回 T1 上限7轮 [{key[:16]}]"
        self.rows.insert(0, decision(old, "m2"))
        ref = dict(thread="root", turn="t1", item="m2", sha256=sha256(old.encode()).hexdigest())
        setting = dict(id="receipt-" + key[:24], action="budget", object="T1", version="7", round=0,
                       decision=ref, result=binding)

        def replay():
            return flow.decision(*original, previous=receipt["id"])

        with self.assertRaises(ValueError):  # Unrecorded text is not sufficient.
            replay()
        flow.model["receipts"].append(setting)
        self.assertEqual(replay(), receipt)
        with self.assertRaises(ValueError):
            flow.decision(*original)
        for key in ("thread", "turn", "item", "sha256"):
            with self.subTest(key=key), patch.dict(ref, {key: "other"}), self.assertRaises(ValueError):
                replay()
        with patch.dict(binding, to=8), self.assertRaises(ValueError):
            replay()
        self.rows.insert(1, decision("暂停这次开发", "m3"))
        with self.assertRaises(ValueError):
            replay()
        self.rows.pop(1)
        self.rows.insert(0, decision("撤销授权", "m4"))
        with self.assertRaises(ValueError):
            replay()

    def test_retired_sibling_cannot_hide_a_changed_or_withdrawn_decision(self):
        current = approvals()[0]
        for sibling in ("确认调整修复上限 撤回 T1 上限3轮，暂停 [abcdef1234567890]",
                        "确认调整修复上限 撤回 T1 第1轮 上限3轮 [abcdef1234567890]",
                        "确认调整修复上限 撤回 T1 上限3轮 " + current.split(" ")[-1]):
            text = current + "\n" + sibling
            self.rows = [decision(text)]
            ref = dict(thread="root", turn="t1", item="m1", sha256=sha256(text.encode()).hexdigest())
            with self.subTest(sibling=sibling), self.assertRaises(ValueError):
                host.require_decision(self.project, current, previous=ref)

    def test_negative_or_edited_confirmation_cannot_fall_back_to_an_earlier_grant(self):
        cases, start = approvals(scope=("撤销订单", "PC"))
        self.rows = [decision(start)]
        old = host.require_decision(self.project, start)
        for changed in (start.replace("按方案", "不按方案"), start.replace("按方案", "暂停按方案"),
                        start.replace("按方案", "暂缓按方案"), start.replace("含范围内", "先别"),
                        start.replace("撤销订单", "暂停"), start.replace("方案开工", "方案开工？"),
                        start.replace("开工", "开工 不同意"), start.replace("按方案开工", "采用用例"),
                        "确认按方案开工 退回 [aaaaaaaaaaaaaaaa]", approvals(version="v2")[1]):
            with self.subTest(changed=changed):
                self.rows = [decision(cases, "m3"), decision(changed, "m2"), decision(start)]
                for ref in (None, old):
                    with self.assertRaises(ValueError):
                        host.require_decision(self.project, start, previous=ref)
                self.rows.insert(0, decision(start, "m4"))
                self.assertEqual(host.require_decision(self.project, start)["item"], "m4")
                with self.assertRaises(ValueError):
                    host.require_decision(self.project, start, previous=old)
        for text in (cases + "\n" + start.replace("按方案", "不按方案"), start + "\n先不要动"):
            self.rows = [decision(text)]
            for line in (cases, start):
                with self.assertRaises(ValueError):
                    host.require_decision(self.project, line)

    def test_generated_business_fields_are_data_in_separate_and_combined_approvals(self):
        for scope in (("撤销订单",), ("停止执行", "撤回授权", "Cancel-Order.v2"), ("PC", "移动端"),
                      tuple(f"取消授权{i}" for i in range(85))):
            lines = approvals("撤销申请", scope, "暂停执行", "撤回授权-v2")
            for separate in (True, False):
                with self.subTest(separate=separate, scope=scope[0]):
                    self.rows = ([decision(lines[1], "m2"), decision(lines[0])] if separate
                                 else [decision("\n".join(lines))])
                    for line in lines:
                        ref = host.require_decision(self.project, line)
                        self.assertEqual(ref, host.require_decision(self.project, line, previous=ref))
                    self.rows.insert(0, decision("暂停，先别开工", "stop"))
                    with self.assertRaises(ValueError):
                        host.require_decision(self.project, lines[1])

    def test_other_generated_actions_can_accompany_a_decision_but_not_replace_it(self):
        hints = {
            "intent": "开发至交付 本地 PC 独立任务",
            "renew": "开发至交付 本地 PC 独立任务",
            "open": "新建撤销订单 R1 正式版0", "link": "补充暂停执行 R1 正式版1",
            "register": "待审草案 Cancel-order.md", "upgrade": "当前项目修订4",
            "prd": "目标1 设计撤回授权", "ui": "目标1 设计Cancel.v1",
            "task": "按本轮已审用例全部实测通过后 目标1 本地 撤销订单、PC",
            "requirement": "目标1 任务T1、T2", "defer": "暂停执行、手机", "reopen": "撤销订单",
            "fact": "业务功能 第1版 停止执行 foo.py 第2行", "minor": "撤回改为撤销",
            "solution": "技术方案1 选项B 不开工", "archive-solution": "技术方案1 选项B 不开工",
        }
        self.assertEqual(set(hints) | {"cases", "start"}, set(LIFE["LABELS"]))
        lines = approvals()
        for action, hint in hints.items():
            number = int(action in {"task", "defer", "reopen", "minor"})
            task = "T2" if action == "renew" else "T1"
            lines.append(LIFE["sentence"](action, task, "撤销", "1", number, {}, hint)[0])
        self.rows = [decision("\n".join([CONFIRM, *lines]))]
        for line in [CONFIRM, *lines]:
            with self.subTest(line=line):
                self.assertEqual(host.require_decision(self.project, line)["item"], "m1")
        old = LIFE["sentence"]("renew", "T1", "撤销", "1", 0, {}, hints["renew"])[0]
        self.rows.append(decision(old, "old"))
        with self.assertRaises(ValueError):
            host.require_decision(self.project, old)
        for change in ("确认不归档任务", "确认暂停归档任务", "确认归档任务 不"):
            self.rows = [decision("\n".join(lines).replace("确认归档任务", change))]
            with self.assertRaises(ValueError):
                host.require_decision(self.project, lines[0])

    def test_batched_business_versions_do_not_hide_real_withdrawals(self):
        sentence = run_path(str(SCRIPTS / "lifecycle.py"))["sentence"]
        approvals = [sentence(kind, "T1", "申请", version, 1, {},
                              "目标1 版" + version + " 隔离 PC" + suffix)[0]
                     for kind, version, suffix in (("cases", "撤销用例v1", ""),
                                                   ("start", "撤销申请v1", " 含范围内修复与复验"))]
        text = "\n".join(approvals)
        self.rows = [decision(text)]
        refs = [host.require_decision(self.project, line) for line in approvals]
        self.assertEqual(refs[0], refs[1])
        self.assertEqual(refs[0]["sha256"], sha256(text.encode()).hexdigest())
        for followup in ("撤销", "撤销上条授权", "暂停执行", "确认撤销授权 [aaaaaaaaaaaaaaaa]",
                         approvals[1].replace("含范围内修复与复验", "撤销授权")):
            with self.subTest(followup=followup), self.assertRaises(ValueError):
                self.rows = [decision(followup, "m2"), decision(text)]
                host.require_decision(self.project, approvals[0], previous=refs[0])

    def test_archived_decisions_are_exact_historical_lookups_only(self):
        sentence = run_path(str(SCRIPTS / "lifecycle.py"))["sentence"]
        design = sentence("solution", "R1", "申请", "1", 0, {}, "技术方案1 选项B 不开工")[0]
        lines = [*approvals(environment="隔离"), design]
        archive = sentence("requirement", "R1", "申请", "1", 0, {}, "目标1 任务T1")[0]
        self.threads["old"] = {**self.root, "id": "old", "sessionId": "old-session"}
        self.history["old"] = [decision("交付进度？", "m3"), decision(archive, "m2"),
                               decision("\n".join(lines))]
        self.rows = [decision("继续查历史记录")]
        for line in [archive, *lines]:
            text, item = (archive, "m2") if line == archive else ("\n".join(lines), "m1")
            ref = dict(thread="old", turn="t1", item=item, sha256=sha256(text.encode()).hexdigest())
            self.assertEqual(host.require_decision(self.project, line, previous=ref, archived=True), ref)
            with patch.dict(os.environ, CODEX_THREAD_ID="old", CODEX_SESSION_ID="old-session"):
                self.assertEqual(host.require_decision(self.project, line, previous=ref, archived=True), ref)
                with self.assertRaises(ValueError):
                    host.require_decision(self.project, line, previous=ref)
            for args in ({"previous": ref}, {"archived": True}, {"archived": True, "previous": {}}):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    host.require_decision(self.project, line, **args)
            for key in ref:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    host.require_decision(self.project, line, previous={**ref, key: "other"}, archived=True)
            for key, value in (("cwd", str(self.project.parent)), ("threadSource", "subagent"),
                               ("parentThreadId", "other")):
                with patch.dict(self.threads["old"], {key: value}), self.assertRaises(ValueError):
                    host.require_decision(self.project, line, previous=ref, archived=True)
        for other in (CONFIRM, "确认调整修复上限 申请 T1 上限1轮 [abcdef1234567890]",
                      "确认归档技术方案 申请 R1 技术方案1 选项B 不开工 [abcdef1234567890]",
                      "确认归档任务 申请 T1 第1轮 目标1 隔离 PC [abcdef1234567890]"):
            with self.subTest(other=other), self.assertRaises(ValueError):
                self.rows = [decision(other)]
                host.require_decision(self.project, other, previous=host.require_decision(self.project, other),
                                      archived=True)
        for text in (archive + "？", "转述 " + archive, archive + "\n撤销授权", archive.replace("R1", "R2")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.rows = [decision(text)]
                ref = dict(thread="root", turn="t1", item="m1", sha256=sha256(text.encode()).hexdigest())
                host.require_decision(self.project, archive, previous=ref, archived=True)

    def test_pasted_question_examples_do_not_supply_authority_even_with_a_client_id(self):
        for value in ("不用", CONFIRM):
            payload = json.dumps([dict(questionItemId="q", question=CONFIRM, answer=value)])
            self.rows = [decision("<send_user_message_question_reply>\n" + payload +
                                  "\n</send_user_message_question_reply>")]
            with self.assertRaisesRegex(ValueError, "单独发送完整确认句"):
                host.require_decision(self.project, CONFIRM)

    def test_native_reply_requires_the_unique_earlier_question_and_its_exact_option(self):
        title = "是否采用本次变更？"
        question = dict(title=title, options=["稍后再定", CONFIRM])
        event = dict(type="agentMessage", id="call_q", phase="final_answer", questions=[question])
        ask = dict(turnId="t1", item=event)
        tool = dict(turnId="t1", item=dict(type="commandExecution", id="read"))

        def answer(key="m1", index=0, **change):
            token = json.dumps(["request_user_input_async", "call_q", index], separators=(",", ":"))
            row = dict(questionItemId=token, question=title, answer=CONFIRM)
            payload = json.dumps([{**row, **change}], ensure_ascii=False)
            item = decision("<send_user_message_question_reply>\n" + payload +
                            "\n</send_user_message_question_reply>", key)
            item["item"]["content"][0]["text_elements"] = []
            return item

        reply = answer()
        self.rows = [reply, tool, ask]  # Each event is on a separate page.
        ref = host.require_decision(self.project, CONFIRM)
        self.assertEqual(ref["sha256"], sha256(CONFIRM.encode()).hexdigest())
        self.assertEqual(host.require_decision(self.project, CONFIRM, previous=ref), ref)
        line = LIFE["sentence"]("intent", "T1", "撤回", "0", 0, {}, "开发至交付 隔离环境 电脑 独立任务")[0]
        first = {"turnId": "t1", "item": {**event, "id": "call_first",
                                          "questions": [dict(title="确认撤回？", options=[line])]}}
        token = json.dumps(["request_user_input_async", "call_first", 0])
        original = answer("m0", questionItemId=token, question="确认撤回？", answer=line)
        self.rows = [original, first]
        earlier = host.require_decision(self.project, line, question="确认撤回？")
        self.rows = [reply, ask, tool, original, first]
        self.assertEqual(host.require_decision(self.project, CONFIRM), ref)
        self.assertEqual(host.require_decision(self.project, line, previous=earlier, question="确认撤回？"), earlier)
        self.assertEqual(host.require_decision(self.project, line, previous=earlier, question="确认撤回？",
                                               archived=True), earlier)
        self.rows.append(dict(turnId="t1", item=dict(type="userMessage", id="initial", content=[{"type": "image"}])))
        self.assertEqual(host.require_decision(self.project, CONFIRM, previous=ref), ref)
        self.assertEqual(host.require_decision(self.project, line, previous=earlier, question="确认撤回？"), earlier)
        self.rows = [reply, first, original, ask]
        with self.assertRaises(ValueError):
            host.require_decision(self.project, CONFIRM)
        self.rows = [answer(answer=line), tool, ask]
        with patch.dict(question, options=[line, "只确认理解"]):
            self.assertEqual(host.require_decision(self.project, line, question=title)["item"], "m1")
            with self.assertRaises(ValueError):
                host.require_decision(self.project, line, question="仅讨论，不改代码？")
            self.rows = [answer(answer="只确认理解"), ask]
            with self.assertRaises(ValueError):
                host.require_decision(self.project, line, question=title)
        for rows in ([reply], [ask, reply], [reply, {**ask, "turnId": "old"}],
                     [answer("m2"), reply, ask], [reply, decision("别动", "m2"), ask],
                     [reply, ask, {**ask, "item": {**event, "id": "call_two"}}],
                     [answer(index=1), ask], [answer(index=False), ask], [answer(questionItemId="q"), ask],
                     [answer(question="另一题"), ask], [answer(answer="稍后再定"), ask]):
            self.rows = rows
            with self.assertRaises(ValueError):
                host.require_decision(self.project, CONFIRM)
        self.rows = [reply, ask]
        for changes in ({"id": "call_fake"}, {"phase": "commentary"}, {"questions": [question, question]},
                        {"questions": [{**question, "options": ["只有讨论"]}]},
                        {"questions": [{**question, "options": [CONFIRM, CONFIRM]}]}):
            with patch.dict(event, changes), self.assertRaisesRegex(ValueError, "单独发送完整确认句"):
                host.require_decision(self.project, CONFIRM, previous=ref)
        self.rows = [reply, decision(CONFIRM, "earlier")]
        with self.assertRaises(ValueError):
            host.require_decision(self.project, CONFIRM)
        self.rows.insert(0, decision(CONFIRM, "manual"))
        self.assertEqual(host.require_decision(self.project, CONFIRM)["item"], "manual")

    def test_role_must_match_a_successful_lookup(self):
        self.bound_event()
        self.child_items.pop(0)
        with self.assertRaises(ValueError):
            host.require_child(self.project, "executor", parent="root", role="lw-tester")
        with patch.object(host, "_loaded_role", return_value=True) as lookup:
            result = host.require_child(self.project, "executor", parent="root", role="lw-tester")
        self.assertEqual(lookup.call_args[0][-1], "lw-tester")
        self.assertEqual(result["isolation"], "fork_turns=none")

    def bound_event(self, role="lw-tester", version="1" * 64, tool=None, *, request="q-1"):
        self.binding = dict(parent="root", role=role, request=request, version=version,
                            since="1970-01-01T00:01:40.250000+00:00")
        self.event = dict(type="subAgentActivity", id="start", kind="started", agentThreadId="executor",
                          agentPath="/root/reviewer", startedAtMs=100300)
        self.rows = [{"turnId": "create", "item": self.event}]
        self.tool = tool or SCRIPTS.parents[1] / "lite-workflow/scripts/role.py"
        self.cli = ["-B", str(self.tool), "--project", str(self.project), "--request",
                    self.binding["request"], "--version", self.binding["version"], role]
        actual = subprocess.check_output([sys.executable, *self.cli], cwd=self.project, text=True)
        self.command = dict(type="commandExecution", id="cmd", cwd=str(self.project), status="completed",
                            exitCode=0, aggregatedOutput=actual, startedAtMs=101020,
                            command=shlex.join(["/bin/zsh", "-lc", shlex.join(["python3", *self.cli])]))
        self.child_items.insert(0, {"turnId": "review", "item": self.command})

    def test_only_retired_installed_role_before_upgrade_can_authenticate_old_work(self):
        source = SCRIPTS.parents[1] / "lite-workflow"
        entry = self.project / ".agents/skills/lite-workflow"
        tool = entry / "scripts/role.py"
        actor = "lw-pm"
        name = ".codex/agents/lw-pm.toml"
        role = self.project / name
        receipt = self.project / ".airules/lite-workflow.json"
        receipt.parent.mkdir()
        files = {}
        for asset in run_path(str(source / "scripts/role.py"))["ENTRY_ASSETS"]:
            target = entry / asset
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(source / asset, target)
            files[target.relative_to(self.project).as_posix()] = sha256(target.read_bytes()).hexdigest()
        role.parent.mkdir(parents=True)
        original = (SCRIPTS.parents[2] / "agents/lw-pm.toml").read_text(encoding="utf-8")
        state = dict(format=1, role="lite-workflow", version="1", files=files)

        def replace(text):
            role.write_bytes(text.encode())
            files[name] = sha256(role.read_bytes()).hexdigest()
            receipt.write_text(json.dumps(state), encoding="utf-8")

        replace(original.replace("\n", "\r\n"))
        self.bound_event(actor, "a" * 64, tool)
        output = json.loads(self.command["aggregatedOutput"])
        prior = files[name]
        state["retiredAgents"] = {name: {prior: self.command["startedAtMs"] + 1}}
        replace(original.replace('description = "', 'description = "新版 ', 1))
        with patch.object(host, "ROLE_TOOL", tool):
            for native in (False, True):
                with self.subTest(native=native), patch.dict(self.spawn, agent_role=actor if native else None):
                    with self.assertRaises(ValueError):
                        host.require_child(self.project, "executor", **self.binding)
                    def lookup():
                        return host.require_child(self.project, "executor", **self.binding, history=True)
                    self.assertEqual(lookup()["role"], actor)
                    self.assertEqual(host.require_child(self.project, "executor", **self.binding,
                                                        settling=True)["role"], actor)
                    envelope = json.dumps(dict(request="q-1", version="a" * 64, role=actor, report={"ok": True}))
                    with patch.dict(self.final, text=envelope):
                        with self.assertRaises(ValueError):
                            host.require_receipt(self.project, "executor", envelope, parent="root", role=actor)
                        result = host.require_receipt(self.project, "executor", envelope, parent="root",
                                                      role=actor, issued_at=self.binding["since"])
                        self.assertEqual(result["thread"], "executor")
                    for impossible in (100210, 100310):
                        with patch.dict(self.command, startedAtMs=impossible), self.assertRaises(ValueError):
                            lookup()
                    with patch.dict(self.event, startedAtMs=101021), self.assertRaises(ValueError):
                        lookup()
                    shortened = {k: v for k, v in output.items() if k != "role_toml"}
                    with patch.dict(self.command, aggregatedOutput=json.dumps(shortened)):
                        if native:
                            self.assertEqual(lookup()["role"], actor)
                        else:
                            with self.assertRaises(ValueError):
                                lookup()
                    for field, value in (("request", "another"), ("version", "wrong"), ("source", "/other"),
                                         ("sha256", "0" * 64), ("role_toml", original + " changed")):
                        with patch.dict(self.command, aggregatedOutput=json.dumps({**output, field: value})):
                            with self.assertRaises(ValueError):
                                lookup()
                    for until in (self.command["startedAtMs"], True, None):
                        with patch.dict(state["retiredAgents"][name], {prior: until}):
                            receipt.write_text(json.dumps(state), encoding="utf-8")
                            with self.assertRaises(ValueError):
                                lookup()
                    receipt.write_text(json.dumps(state), encoding="utf-8")
            del state["retiredAgents"]
            receipt.write_text(json.dumps(state), encoding="utf-8")
            with self.assertRaises(ValueError):
                host.require_child(self.project, "executor", **self.binding, history=True)

    def test_subdirectory_role_uses_installed_files_but_keeps_the_desktop_working_directory(self):
        root = self.project
        # A worktree has a .git file. Its own installation is valid from src/.
        (root / ".git").write_text("gitdir: elsewhere", encoding="utf-8")
        self.project = root / "src" / "子目录"
        self.project.mkdir(parents=True)
        self.root["cwd"] = self.child["cwd"] = str(self.project)
        source = SCRIPTS.parents[1] / "lite-workflow"
        entry = root / ".agents/skills/lite-workflow"
        tool = entry / "scripts/role.py"
        actor = "lw-pm"
        native = root / ".codex/agents/lw-pm.toml"
        files = {}

        def install(original, target):
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(original, target)
            files[target.relative_to(root).as_posix()] = sha256(target.read_bytes()).hexdigest()

        for asset in run_path(str(source / "scripts/role.py"))["ENTRY_ASSETS"]:
            install(source / asset, entry / asset)
        install(SCRIPTS.parents[2] / "agents/lw-pm.toml", native)
        receipt = root / ".airules/lite-workflow.json"
        receipt.parent.mkdir()
        receipt.write_text(json.dumps(dict(format=1, role="lite-workflow", version="1", files=files)), encoding="utf-8")
        self.bound_event(actor, "P0-1a", tool)
        self.command["command"] = shlex.join(["python3", *self.cli]).replace(shlex.quote(str(self.project)), '"$PWD"')
        actual = json.loads(self.command["aggregatedOutput"])
        self.assertTrue(actual["project_file_matches"])
        self.assertEqual(actual["source"], str(native))
        self.spawn["agent_role"] = actor
        with patch.object(host, "ROLE_TOOL", tool):
            self.assertEqual(host.require_child(self.project, "executor", **self.binding)["role"], actor)
            with patch.dict(self.command, cwd=str(root)), self.assertRaises(ValueError):
                host.require_child(self.project, "executor", **self.binding)
            for marker in (".git", ".codex", ".claude", ".airules"):
                path = root / "src" / marker
                path.mkdir()
                with self.subTest(marker=marker), self.assertRaisesRegex(ValueError, "嵌套项目"):
                    host.require_child(self.project, "executor", **self.binding)
                path.rmdir()
            (root / "src/.git").write_text("gitdir: other", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "嵌套项目"):
                host.require_child(self.project, "executor", **self.binding)
            (root / "src/.git").unlink()
            native.write_bytes(native.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "角色与项目安装清单不一致"):
                host.require_child(self.project, "executor", **self.binding)

    def test_installed_instruction_and_native_roles_can_both_load_at_depth_two(self):
        # Copy the same flattened layout used by the installer into a disposable home.
        home = self.project / "custom AIRules"
        source = home / "roles/lite-workflow"
        skills = home / "vendor/skills"
        entry = skills / "lite-workflow"
        for name in run_path(str(SCRIPTS.parents[1] / "lite-workflow/scripts/role.py"))["ENTRY_ASSETS"]:
            original = SCRIPTS.parents[1] / "lite-workflow" / name
            for dst in (entry / name, source / "skills/lite-workflow" / name):
                dst.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(original, dst)
        tool = entry / "scripts/role.py"
        host_path = skills / "requirement-flow/scripts/codex_host.py"
        host_path.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPTS / "codex_host.py", host_path)
        installed = run_path(str(host_path))
        check = installed["require_child"]
        role = "lw-pm-review"
        definition = source / "agents" / (role + ".toml")
        definition.parent.mkdir()
        shutil.copyfile(SCRIPTS.parents[2] / "agents" / definition.name, definition)
        native = self.project / ".codex/agents" / definition.name
        self.threads["pm"] = {**self.child, "id": "pm", "source": {"subAgent": {
            "thread_spawn": {**self.spawn, "agent_path": "/root/pm"}}}}
        self.spawn.update(parent_thread_id="pm", depth=2, agent_path="/root/pm/reviewer")
        self.child["parentThreadId"] = "pm"
        self.final["text"] = json.dumps({"request": "q-1", "candidate": "P0-1a", "findings": ["跨店", "禁用"]})
        with patch.dict(check.__globals__, session=host.session):
            for named in (False, True):
                with self.subTest(native=named):
                    self.child_items = [{"turnId": "review", "item": self.final}]
                    if named:
                        native.parent.mkdir(parents=True)
                        shutil.copyfile(definition, native)
                        self.spawn["agent_role"] = role
                    self.bound_event(role, "P0-1a", tool)
                    self.binding["parent"] = "pm"
                    self.event["agentPath"] = self.spawn["agent_path"]
                    self.history["pm"] = self.rows
                    self.rows = []
                    actual = json.loads(self.command["aggregatedOutput"])
                    self.assertEqual(actual["project_file_matches"], named)
                    self.assertEqual(actual["source"], str(definition))
                    if not named:
                        self.assertEqual(actual["role_toml"], definition.read_text(encoding="utf-8"))
                        self.assertFalse(native.exists())
                    self.assertEqual(check(self.project, "executor", **self.binding)["depth"], 2)
                    receipt = installed["require_receipt"](self.project, "executor", self.final["text"],
                                                           parent="pm", role=role)
                    self.assertEqual(receipt["parent"], "pm")
                    with patch.dict(self.spawn, agent_role="lw-pm"), self.assertRaises(ValueError):
                        check(self.project, "executor", **self.binding)
            native.write_text("name = 'lw-pm-review'\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                check(self.project, "executor", **self.binding)

    def test_author_restriction_and_receipt_survive_later_messages(self):
        self.bound_event("lw-test-designer")
        proposal = {"request": "cases", "task": "T1", "stage": "cases", "round": 1,
                    "version": "abc", "delegation": "unavailable"}
        self.final["text"] = json.dumps(proposal)
        params = dict(parent="root", role="lw-test-designer")
        original = host.require_receipt(self.project, "executor", self.final["text"], **params)
        ack = json.dumps({"request": "cases", "received": "b" * 64})
        for turn, text in (("ack", ack), ("question", "只讨论后续范围。")):
            self.turns.insert(0, {"id": turn, "status": "completed",
                                  "items": [{**self.final, "id": turn + "-answer", "text": text}]})
        self.turn_limit = 1
        self.assertEqual(host.require_receipt(self.project, "executor", self.final["text"],
                                              previous=original, **params), original)
        self.assertEqual(host.require_receipt(self.project, "executor", ack, **params)["item"], "ack-answer")
        self.turns[0]["items"][0]["text"] = json.dumps({**proposal, "delegation": "available"})
        with self.assertRaises(ValueError):
            host.require_receipt(self.project, "executor", self.final["text"], previous=original, **params)

    def test_matching_project_role_without_native_registration_needs_the_full_instructions(self):
        role = "lw-tester"
        native = self.project / ".codex/agents" / (role + ".toml")
        native.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPTS.parents[2] / "agents" / native.name, native)
        self.bound_event(role)
        data = json.loads(self.command["aggregatedOutput"])
        self.assertTrue(data["project_file_matches"])
        self.assertEqual(data["role_toml"], native.read_text(encoding="utf-8"))
        self.assertEqual(host.require_child(self.project, "executor", **self.binding)["role"], role)
        original = data.pop("role_toml")
        self.command["aggregatedOutput"] = json.dumps(data)
        self.child_items.insert(1, {"turnId": "review", "item": {**self.command, "id": "late",
                                      "aggregatedOutput": json.dumps({**data, "role_toml": original})}})
        for spawn in ({}, {"agent_role": None}, {"agent_role": "lw-ui"}):
            with patch.dict(self.spawn, spawn), self.assertRaises(ValueError):
                host.require_child(self.project, "executor", **self.binding)
        with patch.dict(self.spawn, agent_role=role):
            self.assertEqual(host.require_child(self.project, "executor", **self.binding)["role"], role)
            self.command["aggregatedOutput"] = json.dumps({**data, "role_toml": original + " altered"})
            with self.assertRaises(ValueError):
                host.require_child(self.project, "executor", **self.binding)

    def test_failure_proof_joins_paginated_turns_and_items_even_for_a_live_dispatcher(self):
        flow = LIFE["Workflow"]({}, self.project, vars(host))
        dispatch = LIFE["dispatcher"]()
        row = dict(id="req", version="a" * 64, dispatcher="root")
        marker, name = dispatch["creation_marker"](row)
        failed = dict(type="collabAgentToolCall", id="f", tool="spawnAgent", senderThreadId="root",
                      status="failed", receiverThreadIds=[], agentsStates={}, prompt=marker)
        started = dict(type="subAgentActivity", id="s", kind="started", agentThreadId="child",
                       agentPath="/root/" + name)
        self.turn_limit = 1
        self.turns = [dict(id="now", status="inProgress", items=[]), dict(id="then", status="completed", items=[])]
        self.parent_turns["root"] = self.turns
        self.rows = [dict(turnId="now", item=dict(type="reasoning", id="r")), dict(turnId="then", item=failed)]

        def proof(**opts):
            return dispatch["failure_proof"](flow, row, **opts)

        self.assertEqual(proof(), "then/f")
        self.turns[1]["items"] = [failed]
        self.assertEqual(proof(), "then/f")
        self.rows.pop()
        self.assertEqual(proof(), "then/f")
        # Both views can be partial when joined by the same turn and event id.
        summary = dict(type=failed["type"], id="f", prompt=marker)
        detail = {k: v for k, v in failed.items() if k != "prompt"}
        self.turns[1]["items"] = [summary]
        self.rows.append(dict(turnId="then", item=detail))
        self.assertEqual(proof(), "then/f")
        for field, value in (("receiverThreadIds", ["child"]), ("agentsStates", {"child": "active"}),
                             ("status", "completed"), ("tool", "sendInput"), ("senderThreadId", "other")):
            with self.subTest(field=field), patch.dict(summary, {field: value}), self.assertRaises(ValueError):
                proof()
        for target in self.turns:
            with patch.dict(target, items=[*target["items"], started]):
                for restricted in (False, True):
                    with self.assertRaisesRegex(ValueError, "启动事件"):
                        proof(restricted=restricted)
        self.rows.append(dict(turnId="now", item=started))
        with self.assertRaisesRegex(ValueError, "启动事件"):
            proof()
        self.rows.pop()
        self.turns[1]["items"].clear()
        with self.assertRaisesRegex(ValueError, "未创建证据"):
            proof()

    def test_both_native_creation_views_must_agree_before_first_registration_and_recheck(self):
        self.bound_event()
        token = "LW-REQUEST q-1 " + self.binding["version"]
        path = "/root/lw_" + sha256(token.encode()).hexdigest()[:16]
        self.spawn["agent_path"] = self.event["agentPath"] = path
        tool = dict(type="collabAgentToolCall", tool="spawnAgent", id="tool", senderThreadId="root",
                    receiverThreadIds=["executor"], status="completed", prompt="工作说明\n" + token,
                    startedAtMs=100270)
        activity = self.rows[0]
        creation = {"turnId": "create", "item": tool}
        unrelated = {"turnId": "later", "item": {**tool, "tool": "sendInput", "prompt": "请补充依据"}}
        self.final["text"] = json.dumps(dict(request="q-1", version=self.binding["version"], role="lw-tester",
                                            round=2, task="T1", stage="cases", report={"pass": False}))

        def receipt(previous=None):
            return host.require_receipt(self.project, "executor", self.final["text"], parent="root",
                                        previous=previous, role="lw-tester")

        for left, right in ((activity, creation), (creation, activity)):
            self.rows = [left, unrelated, right]  # One item per native page.
            self.assertEqual(host.require_child(self.project, "executor", **self.binding)["createdAtMs"], 100270)
            original = receipt()
            with patch.dict(tool, startedAtMs=None, agentPath=None):
                self.assertEqual(host.require_child(self.project, "executor", **self.binding)["createdAtMs"], 100300)
                self.assertEqual(receipt(original), original)
            for changes in ({"prompt": token.replace("q-1", "q-2")}, {"prompt": token[:-1] + "0"},
                            {"prompt": token + "\n" + token}, {"senderThreadId": "other"}, {"status": "failed"},
                            {"agentPath": "/root/other"}, {"startedAtMs": 100249}):
                with self.subTest(first=left["item"]["id"], changes=changes), patch.dict(tool, changes):
                    with self.assertRaises(ValueError):
                        host.require_child(self.project, "executor", **self.binding)
                    if "startedAtMs" not in changes:
                        with self.assertRaises(ValueError):
                            receipt()
                        with self.assertRaises(ValueError):
                            receipt(original)
            with patch.dict(self.event, agentPath="/root/other"), self.assertRaises(ValueError):
                receipt()
            self.assertEqual(receipt(original), original)

    def test_registered_creation_checks_marker_role_first_turn_and_actual_arguments(self):
        self.bound_event()

        def bound():
            return host.require_child(self.project, "executor", **self.binding)

        self.assertEqual(bound()["createdAtMs"], 100300)
        for flags in (dict(fork_turns="all"), dict(forkContext=True), dict(forkTurns="all")):
            with patch.dict(self.event, flags), self.assertRaises(ValueError):
                bound()
        del self.spawn["fork_turns"]
        self.assertEqual(bound()["isolation"], "desktop-new-thread")
        self.assertEqual(host.require_child(self.project, "executor", parent="root", role="lw-tester")["depth"], 1)
        for changed in ({"request": "other"}, {"version": "2" * 64}, {"role": "lw-pm"},
                        {"since": "1970-01-01T00:01:40.300001+00:00"}, {"since": "1970-01-01T00:01:40"}):
            with self.subTest(changed=changed), patch.dict(self.binding, changed), self.assertRaises(ValueError):
                bound()
        for changed in ({"agentThreadId": "other"}, {"agentPath": "/root/reused"}, {"kind": "completed"},
                        {"startedAtMs": 100249}, {"prompt": "LW-REQUEST other " + self.binding["version"]}):
            with self.subTest(changed=changed), patch.dict(self.event, changed), self.assertRaises(ValueError):
                bound()
        with patch.dict(self.child, createdAt=99), self.assertRaises(ValueError):
            bound()
        for changed in ({"aggregatedOutput": "{}"}, {"exitCode": 1}, {"status": "failed"},
                        {"command": self.command["command"] + " && true"},
                        {"command": self.command["command"].replace("q-1", "q-2")},
                        {"command": self.command["command"].replace("python3", "./python3")}):
            with self.subTest(changed=changed), patch.dict(self.command, changed), self.assertRaises(ValueError):
                bound()
        with patch.dict(self.child_items[0], turnId="later"), self.assertRaises(ValueError):
            bound()
        self.child_items.insert(0, {"turnId": "review", "item": {"type": "commandExecution", "exitCode": 0}})
        with self.assertRaises(ValueError):
            bound()
        self.child_items.pop(0)
        self.spawn["fork_turns"] = "none"
        self.rows.clear()
        with self.assertRaises(ValueError):
            bound()  # Even an explicit no-fork flag needs a matching native creation.

    def test_creation_reconciles_summary_and_detail_pages_on_registration_and_replay(self):
        self.bound_event()
        self.turn_limit = 1
        self.final["text"] = json.dumps(dict(request="q-1", version=self.binding["version"],
                                            role="lw-tester", report={"pass": False}))
        summary = self.parent_turns["root"] = [
            dict(id="now", status="inProgress", items=[]), dict(id="create", status="completed", items=[]),
            dict(id="earlier", status="completed", items=[])]
        start = self.rows[0]
        tool = dict(id="spawn", type="collabAgentToolCall", tool="spawnAgent", receiverThreadIds=["executor"],
                    senderThreadId="root", status="completed", prompt="LW-REQUEST q-1 " + self.binding["version"],
                    startedAtMs=100270)
        later = dict(turnId="now", item=dict(type="reasoning", id="later"))

        def register():
            return host.require_child(self.project, "executor", **self.binding)

        def receipt(previous=None):
            return host.require_receipt(self.project, "executor", self.final["text"], parent="root", previous=previous)

        original = receipt()
        for brief, detail in (([self.event], []), ([], [start]), ([self.event], [start])):
            self.rows = [later, *detail]
            summary[1]["items"] = brief
            self.assertEqual(register()["createdAtMs"], 100300)
            self.assertEqual(receipt(original), original)
        for changed in (dict(agentPath="/root/wrong"), dict(startedAtMs=100301),
                        dict(kind="completed"), dict(agentThreadId="foreign"), dict(type="reasoning")):
            with self.subTest(changed=changed), patch.dict(summary[1], items=[{**self.event, **changed}]):
                with self.assertRaises(ValueError):
                    register()
                with self.assertRaises(ValueError):
                    receipt(original)
                with self.assertRaises(ValueError):
                    host.require_child(self.project, "executor", parent="root", role="lw-tester", history=True)
        for side in ("summary", "detail"):
            summary[1]["items"] = [self.event] if side == "detail" else []
            self.rows = [later, start] if side == "summary" else [later]
            if side == "detail":
                self.rows.append(dict(turnId="earlier", item=tool))
            else:
                summary[-1]["items"] = [tool]
            self.assertEqual(register()["createdAtMs"], 100270)
            with patch.dict(tool, receiverThreadIds=["sibling"]):
                for token in (tool["prompt"].replace("q-1", "q-2"), "LW-REQUEST q-1 " + "2" * 64):
                    with patch.dict(tool, prompt=token):
                        self.assertEqual(register()["createdAtMs"], 100300)
                        self.assertEqual(receipt(original), original)
            for changed in (dict(status="failed"), dict(status="failed", receiverThreadIds=[]),
                            dict(receiverThreadIds="executor"), dict(receiverThreadIds=[None]),
                            dict(senderThreadId="other"), dict(agentPath="/other"),
                            dict(prompt=tool["prompt"].replace("q-1", "q-2"))):
                with self.subTest(side=side, changed=changed), patch.dict(tool, changed):
                    with self.assertRaises(ValueError):
                        register()
                    with self.assertRaises(ValueError):
                        receipt(original)
            summary[-1]["items"] = []
        # Complementary fields are usable only when both views identify the same event.
        summary[1]["items"] = [dict(id="start", type="subAgentActivity", agentPath=self.event["agentPath"])]
        self.rows = [later, dict(turnId="create", item={k: v for k, v in self.event.items() if k != "agentPath"})]
        self.assertEqual(receipt(original), original)
        with patch.dict(self.rows[-1]["item"], id="other"), self.assertRaises(ValueError):
            register()

    def plain_sibling(self):
        path = self.spawn["agent_path"].rsplit("/", 1)[0] + "/other"
        spawn = {**self.spawn, "agent_path": path}
        self.threads["sibling"] = {**self.child, "id": "sibling", "source": {"subAgent": {"thread_spawn": spawn}}}
        self.parent_turns["sibling"] = [dict(id="first", startedAt=self.child["createdAt"] + 1,
                                             status="inProgress", items=[])]
        self.history["sibling"] = [dict(turnId="first", item=dict(self.command))]
        return dict(self.event, id="another", agentThreadId="sibling", agentPath=spawn["agent_path"])

    def test_same_request_cannot_select_one_of_two_executors_across_views_or_on_handoff(self):
        self.bound_event()
        self.turn_limit = 1
        self.final["text"] = json.dumps(dict(request="q-1", version=self.binding["version"],
                                            role="lw-tester", report={"pass": False}))
        prior = host.require_receipt(self.project, "executor", self.final["text"], parent="root")
        self.threads["second"] = {**self.root, "id": "second", "sessionId": "other"}
        marker = "LW-REQUEST q-1 " + self.binding["version"]
        tag = "lw_" + sha256(marker.encode()).hexdigest()[:16]
        tool = dict(id="spawn", type="collabAgentToolCall", tool="spawnAgent", senderThreadId="root",
                    status="completed", receiverThreadIds=["sibling"], prompt=marker, startedAtMs=100270)
        other = dict(self.event, agentThreadId="sibling", agentPath="/root/other", prompt=marker)
        unmarked = self.plain_sibling()
        for conflict in (tool, other, dict(other, prompt=None, agentPath="/root/" + tag),
                         dict(tool, prompt=None, agentPath="/root/" + tag), unmarked, dict(tool, prompt=None)):
            for brief, detail in ((self.event, conflict), (conflict, self.event)):
                for newest in (True, False):
                    turns = [dict(id="one", status="completed", items=[brief]),
                             dict(id="two", status="completed", items=[])]
                    self.parent_turns["root"] = turns if newest else turns[::-1]
                    rows = [dict(turnId="one", item=dict(type="reasoning", id="r")), dict(turnId="two", item=detail)]
                    self.rows = rows if newest else rows[::-1]
                    with self.subTest(view=brief["type"], newest=newest, conflict=conflict):
                        with self.assertRaisesRegex(ValueError, "同单"):
                            host.require_child(self.project, "executor", **self.binding)
                        with self.assertRaisesRegex(ValueError, "同单"):
                            host.require_receipt(self.project, "executor", self.final["text"], parent="root")
                        with patch.dict(os.environ, CODEX_THREAD_ID="second", CODEX_SESSION_ID="other"):
                            with self.assertRaisesRegex(ValueError, "同单"):
                                host.require_receipt(self.project, "executor", self.final["text"],
                                                     parent="root", previous=prior)
                            for check in (host.require_child, host.require_terminal, host.require_unloaded):
                                with self.assertRaisesRegex(ValueError, "同单"):
                                    check(self.project, "executor", history=True, **self.binding)

    def test_unmarked_sibling_uses_the_first_real_load_in_either_view_only(self):
        self.bound_event()
        event = self.plain_sibling()
        self.rows.append(dict(turnId="other", item=event))
        first = self.parent_turns["sibling"][0]
        note = dict(type="agentMessage", id="note", phase="commentary", text="LW-REQUEST q-1 " + self.binding["version"])
        detail = self.history["sibling"]
        command = detail[0]["item"]

        def check():
            return host.require_child(self.project, "executor", **self.binding)

        cwd = dict(type="commandExecution", id="cmd", cwd=command["cwd"])
        partial = {k: v for k, v in command.items() if k != "cwd"}
        for a, b in (([command], []), ([cwd], [partial]), ([command], [command])):
            for brief, full in ((a, b), (b, a)):
                first["items"] = [note, *brief]
                detail[:] = [dict(turnId="first", item=i) for i in [note, *full]]
                with self.assertRaisesRegex(ValueError, "同单"):
                    check()
        first["items"] = []
        detail[:] = [dict(turnId="first", item=command)]
        for name, version, request, duplicate in (("lw-tester", "1" * 64, "q-2", False),
                                                   ("lw-tester", "2" * 64, "q-1", False),
                                                   ("lw-pm", "1" * 64, "q-2", False),
                                                   ("lw-pm", "1" * 64, "q-1", True)):
            cli = [*self.cli[:4], name, "--request", request, "--version", version]
            raw = subprocess.check_output([sys.executable, *cli], cwd=self.project, text=True)
            with self.subTest(role=name, request=request, version=version), patch.dict(
                    command, command=shlex.join(["python3", *cli]), aggregatedOutput=raw):
                if duplicate:
                    with self.assertRaisesRegex(ValueError, "同单"):
                        check()
                else:
                    self.assertEqual(check()["thread"], "executor")
        # A later lookup or printed definition cannot turn a different first action into a dispatch.
        for initial in (dict(command, id="other", command="echo role.py"),
                        dict(command, id="other", command=command["command"].replace("python3", "./python3")),
                        dict(type="collabAgentToolCall", id="other", tool="sendInput")):
            detail.insert(0, dict(turnId="first", item=initial))
            self.assertEqual(check()["thread"], "executor")
            detail.pop(0)
        with patch.dict(command, status="failed", exitCode=2, aggregatedOutput="load error"), \
                self.assertRaisesRegex(ValueError, "同单"):
            check()
        # The first turn can start between the two reads. Only its first
        # action counts, even when the detail pages arrive before the summary.
        with patch.dict(self.parent_turns, sibling=[]):
            detail.insert(0, dict(turnId="first", item=note))
            with self.assertRaisesRegex(ValueError, "同单"):
                check()
            with patch.dict(detail[1], turnId="later"):
                self.assertEqual(check()["thread"], "executor")
            detail.insert(1, dict(turnId="first", item=dict(command, id="other", command="echo role.py")))
            self.assertEqual(check()["thread"], "executor")
            detail.clear()
            self.assertEqual(check()["thread"], "executor")

    def test_unmarked_candidates_are_scoped_to_the_parent_project_and_first_tool(self):
        self.bound_event()
        self.per_page = 100
        event = self.plain_sibling()
        other = self.history["sibling"][0]["item"]
        other["command"] = other["command"].replace("q-1", "q-2")
        self.history["sibling"].extend(dict(turnId="first", item=dict(self.command, id=str(i))) for i in range(6000))
        self.rows.extend([dict(turnId="create", item=event),
                          dict(turnId="second", item=dict(event, id="repeat"))])
        calls, read = [], self.call

        def observe(method, args):
            if args["threadId"] not in ("root", "executor"):
                calls.append((method, args["threadId"]))
                if method != "thread/read":
                    self.assertEqual((args["limit"], args["sortDirection"]), (1, "asc"))
            return read(method, args)

        def check():
            calls.clear()
            with patch.object(self, "call", observe):
                self.assertEqual(host.require_child(self.project, "executor", **self.binding)["thread"], "executor")
            return list(calls)

        self.assertEqual(check(), [(method, "sibling") for method in ("thread/read", "thread/turns/list",
                                                                     "thread/items/list")])
        for change in (dict(parentThreadId="foreign"), dict(cwd=str(self.project.parent)), dict(createdAt=98),
                       dict(threadSource="user"), dict(forkedFromId="other")):
            with patch.dict(self.threads["sibling"], change):
                self.assertEqual(check(), [("thread/read", "sibling")])
        with patch.dict(self.threads, sibling=None):
            self.assertEqual(check(), [("thread/read", "sibling")])
        with patch.dict(self.parent_turns, sibling=[]):
            self.assertEqual(check(), [(method, "sibling") for method in ("thread/read", "thread/turns/list",
                                                                         "thread/items/list")])
        for error in (PermissionError(), TimeoutError()):
            def unavailable(method, args):
                if args["threadId"] == "sibling":
                    self.assertEqual(method, "thread/read")
                    raise error
                return read(method, args)

            with patch.object(self, "call", unavailable):
                if isinstance(error, TimeoutError):
                    with self.assertRaises(TimeoutError):
                        host.require_child(self.project, "executor", **self.binding)
                else:
                    self.assertEqual(host.require_child(self.project, "executor", **self.binding)["thread"], "executor")
        # Both native events can refer to a known other assignment, in either order.
        for marker in (dict(prompt="LW-REQUEST q-2 " + self.binding["version"]),
                       dict(agentPath="/root/lw_" + "a" * 16)):
            for row in self.rows[1:]:
                with patch.dict(row["item"], marker):
                    self.assertFalse(check())
        with patch.dict(event, startedAtMs=100249), patch.dict(self.rows[-1]["item"], startedAtMs=100249):
            self.assertFalse(check())

    def check_duplicate_retry(self, route):
        """Exercise the locked writer and its no-write assertions on each replacement path."""
        f = run_path(str(Path(__file__).with_name("test_lifecycle.py")))["LifecycleTest"]()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.host["main_thread"] = lambda _: "root"
        f.threads["pm"]["parent"] = "root"
        self.project = f.root.resolve()
        self.root["cwd"] = self.child["cwd"] = str(self.project)
        f.add(req=None)
        f.cmd("draft", "T1", "--revision", 0, data=f.target)
        stage = "pm" if route == "uncreated" else "requirements"
        opened = f.dispatch("T1", stage)
        row = opened["request"]
        self.bound_event(row["role"], row["version"], request=row["id"])
        created = int(host.datetime.fromisoformat(row["history"][0]["at"]).timestamp()) + 1
        if stage == "requirements":
            self.threads["pm"] = {**self.child, "id": "pm", "source": {"subAgent": {
                "thread_spawn": {**self.spawn, "agent_path": "/root/pm"}}}}
            self.child.update(parentThreadId="pm")
            self.spawn.update(parent_thread_id="pm", depth=2, agent_path="/root/pm/reviewer")
            self.history["pm"] = self.rows
        self.child["createdAt"] = created
        self.event.update(agentPath=self.spawn["agent_path"], startedAtMs=created * 1000)
        self.turns[0]["startedAt"] = created + 1
        self.command["startedAtMs"] = (created + 1) * 1000
        f.host.update(session=host.session, require_terminal=host.require_terminal, require_unloaded=host.require_unloaded,
                      require_child=lambda p, t, **kw: (f.child if t == "pm" else host.require_child)(p, t, **kw))
        event = self.plain_sibling()
        extra = dict(turnId="another", item=event)
        base = ("dispatch", "T1", stage, "--round", 1)
        old = (*base, "--request", row["id"], "--action")
        retry = (*base, "--request", "new", "--action", "retry", "--previous", row["id"], "--progress", "spec.md")
        if route == "uncreated":
            self.rows[:] = [dict(turnId="create", item=dict(type="collabAgentToolCall", id="failure", tool="spawnAgent",
                                 senderThreadId="root", receiverThreadIds=[], agentsStates={}, status="failed",
                                 prompt=opened["marker"]))]
            stop = (*old, "uncreated")
        elif route == "unloaded":
            self.command.update(status="failed", exitCode=2, aggregatedOutput="error")
            stop = (*old, "stopped", "--thread", "executor")
        else:
            self.rows.append(extra)
            f.reject(*old, "created", "--thread", "executor", message="同单")
            with patch.dict(self.parent_turns, sibling=[]):
                f.reject(*old, "created", "--thread", "executor", message="同单")
            self.rows.pop()
            f.cmd(*old, "created", "--thread", "executor")
            stop = (*old, "stopped")
        self.rows.append(extra)
        f.reject(*stop, message="同单")
        with patch.dict(self.parent_turns, sibling=[]):
            f.reject(*stop, message="同单")
        self.rows.pop()
        f.cmd(*stop)
        # A pending second launch blocks issuing a replacement, even when
        # the first executor's terminal proof remains available.
        pending = dict(type="collabAgentToolCall", id="pending", tool="spawnAgent", status="inProgress",
                       senderThreadId=self.child["parentThreadId"], startedAtMs=created * 1000,
                       receiverThreadIds=[], agentsStates={})
        self.rows.append(dict(turnId="pending", item=pending))
        f.reject(*retry, message="待查")
        self.rows.pop()
        # A second child can surface after the first successful stop.
        self.rows.append(extra)
        f.reject(*retry, message="同单")
        with patch.dict(self.parent_turns, sibling=[]):
            with patch.dict(self.history, sibling=[]):
                f.reject(*retry, message="待查")
            f.reject(*retry, message="同单")
        read = self.call

        def denied(method, params):
            if params["threadId"] == "sibling":
                self.assertEqual(method, "thread/read")
                raise PermissionError()
            self.assertNotEqual(params["threadId"], "earlier")
            return read(method, params)

        self.rows.append(dict(turnId="earlier", item=dict(event, id="before", agentThreadId="earlier",
                                                          startedAtMs=(created - 2) * 1000)))
        with patch.object(self, "call", denied):
            f.reject(*retry, message="待查")
        with patch.dict(self.threads["sibling"], parentThreadId=None):
            f.reject(*retry, message="待查")
        f.reject(*retry, message="同单")
        load = self.history["sibling"][0]["item"]
        other = load["command"].replace("--request " + row["id"], "--request other")
        with patch.dict(load, command=other):
            self.assertEqual(f.cmd(*retry)["effect"], "create")
            self.assertEqual(f.cmd(*retry)["effect"], "lookup")
        if route != "uncreated":
            # Replaying a committed retry only looks up the named successor.
            with patch.object(self, "call", denied):
                self.assertEqual(f.cmd(*retry)["effect"], "lookup")
        f.reject(*retry, message="同单")
        self.assertEqual(set(f.model()["tasks"][0]["dispatches"]), {row["id"], "new"})

    def test_same_request_blocks_retry_after_uncreated(self):
        self.check_duplicate_retry("uncreated")

    def test_same_request_blocks_retry_after_failed_first_load(self):
        self.check_duplicate_retry("unloaded")

    def test_same_request_blocks_retry_after_loaded_stop(self):
        self.check_duplicate_retry("loaded")

    def test_failure_and_proxy_wait_for_unresolved_starts_then_use_the_first_action(self):
        self.check_failed_dispatch(crossing=False)

    def test_ordinary_proxy_waits_for_a_crossing_spawn_until_the_receiver_is_known(self):
        self.check_failed_dispatch(crossing=True)

    def check_failed_dispatch(self, *, crossing):
        f = run_path(str(Path(__file__).with_name("test_lifecycle.py")))["LifecycleTest"]()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.add(req=None)
        f.cmd("draft", "T1", "--revision", 0, data=f.target)
        opened = f.dispatch("T1", "requirements")
        row = opened["request"]
        self.project = f.root.resolve()
        opening = host.datetime.fromisoformat(row["history"][0]["at"]).timestamp()
        self.child.update(cwd=str(self.project), parentThreadId="pm", createdAt=int(opening) + 1)
        self.spawn.update(parent_thread_id="pm", depth=2, agent_path="/root/pm/review")
        self.bound_event(row["role"], row["version"], request=row["id"])
        start = dict(self.plain_sibling(), startedAtMs=self.child["createdAt"] * 1000)
        failed = dict(type="collabAgentToolCall", id="failed", tool="spawnAgent", senderThreadId="pm",
                      status="failed", receiverThreadIds=[], agentsStates={}, prompt=opened["marker"])
        self.history["pm"] = [dict(turnId="failed", item=failed), dict(turnId="other", item=start)]
        if crossing:
            before = (round(opening * 1_000_000) - 1) // 1000
            call = dict(failed, id="call", status="completed", receiverThreadIds=["sibling"], prompt=None,
                        startedAtMs=before - 49, completedAtMs=before + 11)
            self.history["pm"].append(dict(turnId="call", item=call))
            self.threads["sibling"]["createdAt"] = int(opening)
            start.pop("startedAtMs")
        f.host["session"] = host.session
        args = ("dispatch", "T1", "requirements", "--round", 1, "--request", row["id"], "--action")
        read = self.call
        load = self.history["sibling"][0]["item"]
        other = load["command"].replace("--request q0", "--request q1")

        def denied(method, params):
            if params["threadId"] == "sibling":
                self.assertEqual(method, "thread/read")
                raise PermissionError()
            return read(method, params)

        for action, effect in (("uncreated", "blocked"), ("proxy", "create")):
            with patch.object(self, "call", denied):
                f.reject(*args, action, message="启动事件")
            with patch.dict(self.parent_turns, sibling=[]):
                with patch.dict(self.history, sibling=[]):
                    f.reject(*args, action, message="启动事件")
                f.reject(*args, action, message="同单启动事件")
            f.reject(*args, action, message="同单启动事件")
            if crossing:
                with patch.dict(start, startedAtMs=before), patch.dict(
                        self.threads["sibling"], createdAt=before // 1000):
                    f.reject(*args, action, message="同单启动事件")
                    with patch.dict(self.history, sibling=[]):
                        self.assertEqual(f.cmd(*args, action)["effect"], effect)
            else:
                with patch.dict(load, command=other):
                    self.assertEqual(f.cmd(*args, action)["effect"], effect)
        with patch.dict(load, command=other):
            self.assertEqual(f.cmd(*args, "proxy")["effect"], "lookup")
        task = f.model()["tasks"][0]
        self.assertEqual([h["action"] for h in task["dispatches"][row["id"]]["history"]],
                         ["open", "uncreated", "proxy"])
        self.assertFalse(task.get("batches"))

    def test_restricted_owner_start_can_be_identified_after_proxy_open_and_handoff(self):
        for link in (None, "previous", "replaces"):
            with self.subTest(link=link):
                self.check_restricted_owner_start(link)

    def test_crossing_spawn_before_proxy_open_allows_previous_and_replaces(self):
        for link in ("previous", "replaces"):
            with self.subTest(link=link):
                self.check_restricted_owner_start(link, crossing=True)

    def check_restricted_owner_start(self, link, *, crossing=False):
        fixtures = run_path(str(Path(__file__).with_name("test_lifecycle.py")))
        f, report = fixtures["LifecycleTest"](), fixtures["DUAL"]
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.add(req=None)
        f.cmd("draft", "T1", "--revision", 0, data=f.target)
        base = ("dispatch", "T1", "requirements", "--round", 1, "--request")
        old = (*base, "q0", "--action")
        owner = ("--owner", "pm", "--owner-role", "lw-pm")
        row = f.cmd(*old, "open", *owner, "--preview")["selected"]["request"]
        refusal = json.loads(f.tools["life"]["dispatcher"]()["refusal"](row))
        f.threads["pm"].update(status="completed", answer=refusal)
        self.project = f.root.resolve()
        self.child.update(cwd=str(self.project), parentThreadId="pm")
        self.spawn.update(parent_thread_id="pm", depth=2, agent_path="/root/pm/review")
        self.bound_event(row["role"], row["version"], request=row["id"])
        start = self.plain_sibling()
        f.events["pm"] = [("before", start)]
        load = self.history["sibling"][0]["item"]

        @contextmanager
        def session(project):
            with f.session(project) as read:
                yield lambda method, params: (self.call if params["threadId"] == "sibling" else read)(method, params)

        f.host["session"] = session
        alias = (*base, "alias", "--action", "open", *owner)
        if link is None:
            # The preview did not write an opening. A call spanning the
            # creation of the draft cannot be dismissed as an older assignment.
            self.assertNotIn("dispatches", f.model()["tasks"][0])
            basis = f.model()["tasks"][0]["drafts"][0]["recordedAt"]
            boundary = int(host.datetime.fromisoformat(basis).timestamp()) * 1000
            attempt = dict(type="collabAgentToolCall", id="attempt", tool="spawnAgent", senderThreadId="pm",
                           status="completed", receiverThreadIds=["sibling"], startedAtMs=boundary - 1,
                           completedAtMs=boundary + 1)
            proxy = (*old, "proxy-open", *owner)
            pending = dict(attempt, status="inProgress", startedAtMs=boundary + 1, receiverThreadIds=[],
                           agentsStates={})
            pending.pop("completedAtMs")
            with patch.dict(f.events, pm=[("attempt", pending)]):
                f.reject(*proxy, "--preview", message="待查")
                f.reject(*proxy, message="待查")
                pending.update(status="failed")
                self.assertEqual(f.cmd(*proxy, "--preview")["selected"]["effect"], "preview")
            with patch.dict(start, startedAtMs=boundary), patch.dict(self.threads, sibling=None):
                f.reject(*proxy, "--preview", message="待查")
                f.reject(*proxy, message="待查")
                with patch.dict(start, agentThreadId=None):
                    f.reject(*proxy, message="待查")
                with patch.dict(start, startedAtMs=boundary - 1), patch.dict(
                        f.summaries, pm=[("attempt", dict(attempt, receiverThreadIds=[]))]):
                    f.reject(*proxy, message="待查")
            with patch.dict(f.summaries, pm=[("attempt", attempt)]), patch.dict(start, startedAtMs=None):
                with patch.dict(self.threads, sibling=None):
                    f.reject(*proxy, message="待查")
                    with patch.dict(attempt, prompt="LW-REQUEST other " + row["version"]):
                        self.assertEqual(f.cmd(*proxy, "--preview")["selected"]["effect"], "preview")
                with patch.dict(self.threads["sibling"], createdAt=boundary // 1000):
                    with patch.dict(self.history, sibling=[]):
                        f.reject(*proxy, message="待查")
                    f.reject(*proxy, message="同单启动事件")
                    with patch.dict(load, command=load["command"].replace("--request q0", "--request other")):
                        self.assertEqual(f.cmd(*proxy, "--preview")["selected"]["effect"], "preview")
            self.assertNotIn("dispatches", f.model()["tasks"][0])
            self.assertFalse(f.model()["tasks"][0].get("batches"))
        # The original 100300 ms sample predates the verified draft. A late
        # matching first command still overrides that chronological exclusion.
        f.reject(*old, "proxy-open", *owner, message="同单启动事件")
        with patch.dict(self.threads, sibling=None):
            first = f.cmd(*old, "proxy-open", *owner)
            self.assertEqual(f.cmd(*old, "inspect")["effect"], "lookup")
            call = dict(type="collabAgentToolCall", id="spawn", tool="spawnAgent", senderThreadId="pm",
                        status="completed", receiverThreadIds=["sibling"])
            with patch.dict(f.summaries, pm=[("before", call)]):
                self.assertEqual(f.cmd(*old, "inspect")["effect"], "lookup")
            opened = host.datetime.fromisoformat(first["request"]["history"][0]["at"])
            with patch.dict(start, startedAtMs=int(opened.timestamp() * 1000) + 1):
                f.reject(*old, "inspect", message="待查")
        with patch.dict(load, command=load["command"].replace(row["version"], "0" * 64)):
            self.assertEqual(f.cmd(*alias)["request"]["id"], "q0")
        f.reject(*alias, message="同单启动事件")
        # Some spawn summaries omit the timestamp. The child's own creation
        # date still separates a proven duplicate from an unresolved old start.
        with patch.dict(start, startedAtMs=None):
            with patch.dict(self.history, sibling=[]):
                self.assertEqual(f.cmd(*old, "inspect")["effect"], "lookup")
            f.reject(*old, "inspect", message="同单启动事件")
        f.threads["old"] = dict(thread="old", parent="main", role=row["role"], status="completed",
                                created=f.creation(first), isolation="fork_turns=none")

        def checked(*args, data=None):
            f.reject(*args, data=data, message="同单启动事件")
            with patch.dict(load, command=load["command"].replace("--request q0", "--request other")):
                return f.cmd(*args, data=data)

        if link == "previous":
            checked(*old, "created", "--thread", "old")
            checked(*old, "stopped")
        elif link == "replaces":
            failed = dict(type="collabAgentToolCall", id="failed", tool="spawnAgent", senderThreadId="main",
                          prompt=first["marker"], status="failed", receiverThreadIds=[], agentsStates={})
            f.events["main"] = [("attempt", failed)]
            checked(*old, "uncreated")
        current, issued = old, first
        replays = [(*old, "open", *owner), alias]
        if link:
            current = (*base, "new", "--action")
            retry = (*current, "retry", "--previous", "q0", "--progress", "spec.md")
            # The owner's call started before proxy-open, but the receiver
            # arrived afterwards. Its start activity carries no timestamp.
            created = int(opened.timestamp()) + 1
            call.update(startedAtMs=(created - 2) * 1000, completedAtMs=created * 1000 + 1)
            start["startedAtMs"] = None
            f.summaries["pm"] = [("before", call)]
            self.threads["sibling"]["createdAt"] = created
            self.parent_turns["sibling"][0]["startedAt"] = created
            load["startedAtMs"] = created * 1000 + 2
            with patch.dict(self.history, sibling=[]):
                f.reject(*retry, message="待查")
                with patch.dict(call, completedAtMs=None):
                    f.reject(*retry, message="待查")
            with patch.dict(self.threads, sibling=None):
                f.reject(*retry, message="待查")
            if crossing:
                # The receiver started just before opening but the call
                # returned afterwards. Still block a matching first command.
                before = (round(opened.timestamp() * 1_000_000) - 1) // 1000
                call.update(startedAtMs=before - 49, completedAtMs=before + 11)
                start["startedAtMs"] = before
                self.threads["sibling"]["createdAt"] = before // 1000
                f.reject(*retry, message="同单启动事件")
                with patch.dict(self.history, sibling=[]):
                    issued = f.cmd(*retry)
                    self.assertEqual(issued["effect"], "create")
                    self.assertEqual(f.cmd(*retry)["effect"], "lookup")
            else:
                issued = checked(*retry)
            self.assertEqual(issued["request"][link], "q0")
            replays.append(retry)
        f.threads["fresh"] = dict(f.threads["old"], thread="fresh", created=f.creation(issued),
                                  answer=dict(issued["template"], report=report))
        checked(*current, "created", "--thread", "fresh")
        pending = checked(*current, "receipt", data=report)
        self.assertEqual(checked(*current, "ack")["targets"], ["pm"])
        f.receive(pending)
        for args in [*replays, (*current, "inspect")]:
            f.reject(*args, message="同单启动事件")
        result = checked(*current, "ack", "--by", "owner")
        self.assertEqual(result["effect"], "advance")
        self.assertEqual(f.cmd(*current, "ack")["effect"], "ignore")
        self.assertEqual(f.deliveries, 1)
        acks = result["request"]["acks"]
        self.assertEqual(set(acks), {"main", "pm"})
        self.assertEqual({a["sha256"] for a in acks.values()}, {pending["request"]["receipt"]["sha256"]})
        checked("prepare", "T1", "--round", 1, data=f.params)
        reviews = f.model()["tasks"][0]["drafts"][0]["reviews"]
        self.assertEqual([r["request"] for r in reviews], [issued["request"]["id"]])

    def test_unmarked_spawn_needs_a_definite_outcome_before_first_proxy(self):
        self.bound_event()
        dispatch = LIFE["dispatcher"]()
        flow = LIFE["Workflow"]({}, self.project, vars(host))
        row = dict(id="q-1", version=self.binding["version"], dispatcher="root", restriction={"turn": "t"})
        spawn = dict(id="spawn", type="collabAgentToolCall", tool="spawnAgent", senderThreadId="root",
                     startedAtMs=100249, status="inProgress", receiverThreadIds=[], agentsStates={})
        self.rows = [dict(turnId="attempt", item=spawn)]

        def proof():
            return dispatch["failure_proof"](flow, row, restricted=True, since=self.binding["since"])

        # A pre-window call can still produce a receiver after 100.250.
        for changes in ({}, dict(startedAtMs=100250), dict(startedAtMs=None), dict(status="unknown"),
                        dict(status="cancelled"), dict(status="completed", completedAtMs=100250),
                        dict(status="completed", startedAtMs=None, completedAtMs=-1),
                        dict(status="failed", agentsStates=[]), dict(receiverThreadIds=["root"]),
                        dict(completedAtMs=100249), dict(status="completed", completedAtMs=100248)):
            with self.subTest(changes=changes), patch.dict(spawn, changes), self.assertRaisesRegex(ValueError, "待查"):
                proof()
        for key in ("status", "senderThreadId", "tool"):
            with self.subTest(key=key), patch.dict(spawn), self.assertRaisesRegex(ValueError, "待查"):
                del spawn[key]
                proof()
        for key in ("receiverThreadIds", "agentsStates"):
            with self.subTest(key=key), patch.dict(spawn, status="failed"), self.assertRaisesRegex(ValueError, "待查"):
                del spawn[key]
                proof()
        for changes in (dict(status="failed"), dict(status="completed", completedAtMs=100249),
                        dict(tool="sendInput", status="completed"), dict(senderThreadId="other"),
                        dict(prompt="LW-REQUEST q-2 " + row["version"]), dict(agentPath="/root/lw_" + "a" * 16)):
            with self.subTest(changes=changes), patch.dict(spawn, changes):
                self.assertIsNone(proof())

    def test_unmarked_spawn_joins_partial_receiver_evidence_across_both_views(self):
        self.bound_event()
        self.plain_sibling()
        self.turn_limit = 1
        dispatch = LIFE["dispatcher"]()
        flow = LIFE["Workflow"]({}, self.project, vars(host))
        row = dict(id="q-1", version=self.binding["version"], dispatcher="root", restriction={"turn": "t"})
        marker, _ = dispatch["creation_marker"](row)
        failed = dict(type="collabAgentToolCall", id="f", tool="spawnAgent", senderThreadId="root",
                      status="failed", receiverThreadIds=[], agentsStates={}, prompt=marker)
        spawn = dict(id="spawn", type="collabAgentToolCall", tool="spawnAgent", senderThreadId="root",
                     startedAtMs=100250)
        load = self.history["sibling"][0]["item"]
        other = load["command"].replace("--request q-1", "--request q-2")

        def proof():
            return dispatch["failure_proof"](flow, row, restricted=True, since=self.binding["since"])

        for status in ("inProgress", "unknown", "completed", "failed"):
            for trace in (dict(receiverThreadIds=["sibling"]), dict(receiverThreadIds=[], agentsStates={"sibling": {}}),
                          dict(receiverThreadIds=[], agentsStates={}, agentThreadId="sibling")):
                outcome = dict(id="spawn", type=spawn["type"], status=status, **trace)
                for summary, detail in ((spawn, outcome), (outcome, spawn)):
                    with self.subTest(status=status, trace=trace, summary=summary):
                        self.parent_turns["root"] = [dict(id="now", status="inProgress", items=[]),
                                                     dict(id="then", status="completed", items=[summary])]
                        self.rows = [dict(turnId="now", item=failed), dict(turnId="then", item=detail)]
                        with patch.dict(self.history, sibling=[]), self.assertRaisesRegex(ValueError, "待查"):
                            proof()
                        with self.assertRaisesRegex(ValueError, "同单启动事件"):
                            proof()
                        with patch.dict(load, command=other):
                            self.assertEqual(proof(), "now/f")
                        with patch.dict(detail, status="conflict"), patch.dict(summary, status=status), \
                                self.assertRaisesRegex(ValueError, "不一致"):
                            proof()

    def test_unmarked_receiver_window_across_spawn_and_activity_pages(self):
        self.bound_event()
        start = self.plain_sibling()
        self.turn_limit = 1
        dispatch = LIFE["dispatcher"]()
        flow = LIFE["Workflow"]({}, self.project, vars(host))
        row = dict(id="q-1", version=self.binding["version"], dispatcher="root",
                   history=[dict(action="open", at=self.binding["since"])])
        marker, _ = dispatch["creation_marker"](row)
        failed = dict(type="collabAgentToolCall", id="failed", tool="spawnAgent", senderThreadId="root",
                      status="failed", receiverThreadIds=[], agentsStates={}, prompt=marker)
        spawn = dict(failed, id="call", status="completed", receiverThreadIds=["sibling"], prompt=None)
        command = self.history["sibling"][0]["item"]
        other = dict(command, command=command["command"].replace("q-1", "q-2"))

        def proof():
            return dispatch["failure_proof"](flow, row, restricted=bool(row["restriction"]))

        # Opening at 100.250. Each row names the activity observations
        # proving an old start when createdAt is 100 or missing.
        activities = {"old": (100249,), "current": (100250,), "undated": (None,), "absent": (),
                      "repeated": (100249, None, 100248), "conflicting": (100249, None, 100250)}
        completed_early = {"old", "repeated", "undated", "absent"}
        uncertain = {"old", "repeated"}
        calls = (
            (100200, 100249, completed_early),
            (100200, 100250, uncertain),
            (100200, 100260, uncertain),
            (100200, None, uncertain),
            (100250, 100260, set()),
            (100250, None, set()),
            (None, 100249, completed_early),
            (None, 100250, uncertain),
            (None, 100260, uncertain),
            (None, None, uncertain),
        )
        cases = ((begin, end, stamps, name in prior) for begin, end, prior in calls
                 for name, stamps in activities.items())
        for begin, end, stamps, old in cases:
            events = [dict(spawn, startedAtMs=begin, completedAtMs=end),
                      *(dict(start, id="start" + str(i), startedAtMs=t) for i, t in enumerate(stamps))]
            for reverse in (False, True):
                items = events[::-1] if reverse else events
                self.rows = [dict(turnId=e["id"], item=e) for e in [*items, failed]]
                for restricted in (False, True):
                    row["restriction"] = {"turn": "refusal"} if restricted else None
                    for created, prior in ((99, True), (100, old), (101, False), (None, old)):
                        with self.subTest(call=(begin, end), starts=stamps, reverse=reverse,
                                          restricted=restricted, created=created):
                            self.threads["sibling"]["createdAt"] = created
                            with patch.dict(self.history, sibling=[]):
                                if prior:
                                    self.assertEqual(proof(), "failed/failed")
                                else:
                                    with self.assertRaisesRegex(ValueError, "待查"):
                                        proof()
                            with patch.dict(self.history, sibling=[dict(turnId="first", item=other)]):
                                self.assertEqual(proof(), "failed/failed")
                            # An unrelated whole second can be skipped on
                            # a normal open. Restricted owners knew the ID.
                            if restricted or created != 99:
                                with self.assertRaisesRegex(ValueError, "同单启动事件"):
                                    proof()

    def test_receiver_start_precision_and_repeated_call_bounds(self):
        self.bound_event()
        start = self.plain_sibling()
        self.history["sibling"] = []
        binding = (self.binding["request"], self.binding["version"])
        spawn = dict(type="collabAgentToolCall", tool="spawnAgent", senderThreadId="root",
                     status="completed", receiverThreadIds=["sibling"])
        early = dict(spawn, startedAtMs=100200, completedAtMs=100250)
        crossing = dict(spawn, startedAtMs=100200, completedAtMs=100260)
        late = dict(spawn, startedAtMs=100251, completedAtMs=100260)
        for at, events, pending in (
                (100.250000, [early, crossing], True),
                (100.250001, [early, crossing], False),
                (100.250001, [early, crossing, late], True),
                (100.250001, [dict(start, startedAtMs=100250), crossing], False),
                (100.250001, [dict(start, startedAtMs=100251), crossing], True),
                (100.250000, [dict(start, startedAtMs=None), crossing], True)):
            for order in (events, events[::-1]):
                with self.subTest(at=at, events=order):
                    result = host._check_unmarked(self.call, self.project, "root", dict(enumerate(order)),
                                                  binding, identity="executor", earliest=at)
                    self.assertIs(result, pending)

    def test_unavailable_plain_start_needs_a_time_window_or_matching_failure(self):
        self.bound_event()
        event = self.plain_sibling()
        self.rows = [dict(turnId="other", item=event)]
        row = dict(id="q-1", version=self.binding["version"], dispatcher="root")
        dispatch = LIFE["dispatcher"]()
        flow = LIFE["Workflow"]({}, self.project, vars(host))
        marker, _ = dispatch["creation_marker"](row)
        failed = dict(type="collabAgentToolCall", id="failed", tool="spawnAgent", senderThreadId="root",
                      status="failed", receiverThreadIds=[], agentsStates={}, prompt=marker)

        def proof():
            return dispatch["failure_proof"](flow, row, restricted=True)

        # With no trustworthy lower bound a failed attempt is unnecessary:
        # the unreadable start is enough to disprove safe delegation.
        with self.assertRaisesRegex(ValueError, "同单启动事件"):
            proof()
        with patch.dict(self.threads, sibling=None):
            with self.assertRaisesRegex(ValueError, "待查"):
                proof()
            with patch.dict(event, prompt=marker.replace("q-1", "q-2")):
                self.assertIsNone(proof())
            self.rows.append(dict(turnId="attempt", item=failed))
            with self.assertRaisesRegex(ValueError, "待查"):
                proof()
            with patch.dict(failed, prompt=marker.replace("q-1", "q-2")):
                with self.assertRaisesRegex(ValueError, "待查"):
                    proof()
                with patch.dict(event, agentPath="/root/lw_" + "a" * 16):
                    self.assertIsNone(proof())
            row["history"] = [dict(action="open", at=self.binding["since"])]
            with patch.dict(event, startedAtMs=100249):
                self.assertEqual(proof(), "attempt/failed")
            with patch.dict(event, prompt=marker.replace("q-1", "q-2")):
                self.assertEqual(proof(), "attempt/failed")
        for change in (dict(parentThreadId="foreign"), dict(cwd=str(self.project.parent)), dict(createdAt=99)):
            with patch.dict(self.threads["sibling"], change):
                self.assertEqual(proof(), "attempt/failed")
        with patch.dict(self.history, sibling=[]):
            with self.assertRaisesRegex(ValueError, "待查"):
                proof()
            with patch.dict(self.parent_turns["sibling"][0], status="cancelled"):
                self.assertEqual(proof(), "attempt/failed")
        with patch.dict(self.history["sibling"][0]["item"], cwd=None), self.assertRaisesRegex(ValueError, "待查"):
            proof()
        # An undated repeat belongs to the same receiver. The opening is at
        # 100.250s, while the child exposes only whole seconds.
        repeat = dict(turnId="again", item=dict(event, id="repeat", startedAtMs=None))
        row["restriction"] = dict(turn="refusal")
        self.history["sibling"] = []
        for stamp, created, pending in ((100249, 100, False), (100249, 101, True), (100250, 100, True),
                                        (None, 99, False), (None, 100, True)):
            event["startedAtMs"] = stamp
            self.threads["sibling"]["createdAt"] = created
            for rows in ([repeat, *self.rows], [*self.rows, repeat]):
                with self.subTest(stamp=stamp, created=created), patch.object(self, "rows", rows):
                    if pending:
                        with self.assertRaisesRegex(ValueError, "待查"):
                            proof()
                    else:
                        self.assertEqual(proof(), "attempt/failed")

    def test_first_role_command_is_checked_in_both_orders_and_across_pages(self):
        self.bound_event()
        self.turn_limit = 1
        self.final["text"] = json.dumps(dict(request="q-1", version=self.binding["version"],
                                            role="lw-tester", report={"pass": False}))
        comment = dict(id="comment", type="agentMessage", phase="commentary", text="准备加载角色。")
        tool = dict(id="send", type="collabAgentToolCall", tool="sendInput", startedAtMs=101090)
        first = self.turns[0]
        self.turns.insert(0, dict(id="later", status="completed", startedAt=110, items=[tool]))

        def views(brief, detail):
            first["items"] = [comment, *brief, self.final]
            self.child_items = [dict(turnId="review", item=item) for item in [comment, *detail, self.final]]
            self.child_items.append(dict(turnId="later", item=tool))

        def register():
            return host.require_child(self.project, "executor", **self.binding)

        def receipt(previous=None):
            return host.require_receipt(self.project, "executor", self.final["text"], parent="root", previous=previous)

        original = receipt()
        partial = dict(id="cmd", type="commandExecution", status="completed", aggregatedOutput=None)
        for left, right in (([self.command], []), ([partial], [self.command]), ([self.command, tool], [self.command])):
            for brief, detail in ((left, right), (right, left)):
                views(brief, detail)
                self.assertEqual(register()["role"], "lw-tester")
                self.assertEqual(receipt(original), original)
        for wrong in ([tool, self.command], [tool], [dict(tool, startedAtMs=101001), self.command],
                      [self.command, dict(tool, startedAtMs=101001)], [dict(self.command, id="different")],
                      [dict(self.command, exitCode=1)], [dict(self.command, status="failed")],
                      [dict(self.command, command="other")], [dict(self.command, aggregatedOutput="{}")],
                      [dict(self.command, type="reasoning")], [dict(type="userMessage", id="prior"), self.command]):
            for brief, detail in ((wrong, [self.command]), ([self.command], wrong)):
                views(brief, detail)
                with self.subTest(wrong=wrong[0]["type"], side=brief is wrong):
                    with self.assertRaises(ValueError):
                        register()
                    with self.assertRaises(ValueError):
                        receipt(original)
        views([], [])
        with self.assertRaises(ValueError):
            register()

    def test_registration_requires_consistent_native_prompt_when_exposed(self):
        self.bound_event()
        token = "LW-REQUEST q-1 " + self.binding["version"]
        event = self.rows[0]["item"] = dict(type="collabAgentToolCall", tool="spawnAgent", id="tool",
                                              senderThreadId="root", receiverThreadIds=["executor"],
                                              status="completed", prompt=token, startedAtMs=100270)
        self.assertEqual(host.require_child(self.project, "executor", **self.binding)["createdAtMs"], 100270)
        for changed in ({"prompt": "quoted " + token}, {"prompt": token + "\n" + token}, {"status": "failed"},
                        {"senderThreadId": "other"}, {"receiverThreadIds": []}):
            with self.subTest(changed=changed), patch.dict(event, changed), self.assertRaises(ValueError):
                host.require_child(self.project, "executor", **self.binding)

    def test_connection_probe_uses_both_views_of_creation_and_first_tool_at_depth_two(self):
        verify = run_path(str(host.ROLE_TOOL.with_name("connect.py")))["verify"]
        self.root["cliVersion"] = "0.177.3"
        config = dict(codex=self.root["cliVersion"], before="config", layersHash="layers",
                      enabled=True, explicit=False)
        self.turn_limit = 1
        with patch.dict(verify.__globals__["host"], main_thread=host.main_thread, require_child=host.require_child,
                        require_receipt=host.require_receipt, session=host.session,
                        rpc=lambda project, method, params: self.call(method, params)):
            verify(self.project, self.project, config, None, None)
            request = config["request"]
            self.bound_event("lw-pm", "P0-1a", request=request)
            pm_command = self.command
            pm_start = dict(self.event, agentThreadId="pm", agentPath="/root/pm")
            self.threads["pm"] = {**self.child, "id": "pm", "source": {"subAgent": {
                "thread_spawn": {**self.spawn, "agent_path": "/root/pm"}}}}

            self.child_items = [dict(turnId="review", item=self.final)]
            self.bound_event("lw-pm-review", "P0-1a", request=request)
            self.child.update(parentThreadId="pm", createdAt=102)
            self.spawn.update(parent_thread_id="pm", depth=2, agent_path="/root/pm/reviewer")
            self.event.update(agentPath=self.spawn["agent_path"], startedAtMs=102300)
            self.turns[0]["startedAt"] = 103
            self.command["startedAtMs"] = 103020
            review = dict(request=request, candidate="P0-1a", findings=["跨店", "提示"])
            self.final["text"] = json.dumps(review)
            received = dict(self.final, id="ack", text=json.dumps(dict(reviewer="executor", result=review)))
            self.rows = [dict(turnId="entry", item=pm_start)]
            self.parent_turns["root"] = [dict(id="current", status="inProgress", items=[]),
                                         dict(id="entry", status="completed", items=[pm_start])]
            self.history["pm"] = [dict(turnId="pm-turn", item=i) for i in (pm_command, self.event, received)]
            parent = dict(id="pm-turn", startedAt=101, status="completed", items=[pm_command, self.event, received])
            self.parent_turns["pm"] = [parent]

            def check(expected="已验证可直派"):
                result = config.copy()
                verify(self.project, self.project, result, "pm", "executor")
                self.assertEqual(result["delegation"], expected)

            check()
            early = dict(type="collabAgentToolCall", tool="sendInput", id="early", startedAtMs=103010)
            with patch.dict(self.turns[0], items=[early, self.command, self.final]), self.assertRaises(ValueError):
                check()
            with patch.dict(parent, items=[pm_command, dict(self.event, agentPath="/wrong"), received]), \
                    self.assertRaises(ValueError):
                check()
            with patch.dict(self.parent_turns["root"][-1], items=[dict(pm_start, agentThreadId="other")]), \
                    self.assertRaises(ValueError):
                check()
            check()

            # With a confirmed limit the main thread creates both roles for
            # this probe. Their two successful tool calls share the marker.
            config.update(depth=1, supportsDepth=True, explicit=True, source={"type": "user"})
            self.child.update(parentThreadId="root")
            self.spawn.update(parent_thread_id="root", depth=1, agent_path="/root/reviewer")
            self.event.update(agentPath=self.spawn["agent_path"])
            self.parent_turns["root"][0]["items"] = [self.event]
            marker = "LW-REQUEST " + request + " P0-1a"
            create = dict(id="create", type="collabAgentToolCall", tool="spawnAgent", senderThreadId="root",
                          status="completed", prompt=marker)
            self.rows = [dict(turnId="current", item=dict(create, receiverThreadIds=["executor"], startedAtMs=102200)),
                         dict(turnId="entry", item=dict(create, receiverThreadIds=["pm"], startedAtMs=100250))]
            proposed = dict(request=request, candidate="P0-1a", reviewerRole="lw-pm-review",
                            delegation="unavailable", reason="depth-limit")
            refusal = dict(self.final, id="refusal", text=json.dumps(proposed), completedAtMs=101500)
            parent["items"] = [pm_command, refusal]
            self.parent_turns["pm"].insert(0, dict(id="ack", startedAt=104, status="completed", items=[received]))
            self.history["pm"] = [dict(turnId="pm-turn", item=pm_command), dict(turnId="pm-turn", item=refusal),
                                  dict(turnId="ack", item=received)]
            check("主会话代派")
            with self.assertRaisesRegex(ValueError, "同单"):
                host.require_child(self.project, "executor", parent="root", role="lw-pm-review",
                                   request=request, version="P0-1a")
            with patch.dict(pm_command, exitCode=1), self.assertRaises(ValueError):
                check("主会话代派")
            with patch.dict(self.command, exitCode=1), self.assertRaises(ValueError):
                check("主会话代派")
            self.rows.append(dict(turnId="entry", item=dict(create, id="extra", receiverThreadIds=["third"])))
            with self.assertRaisesRegex(ValueError, "同单"):
                check("主会话代派")
            self.rows.pop()
            check("主会话代派")
            self.rows.clear()
            check("主会话代派")  # The two authorized roles can also lack prompts.
            extra = self.plain_sibling()
            self.parent_turns["root"][0]["items"].append(extra)
            with self.assertRaisesRegex(ValueError, "同单"):
                check("主会话代派")
            self.parent_turns["root"][0]["items"].pop()
            check("主会话代派")

    def stopped(self):
        return host.require_unloaded(self.project, "executor", **self.binding)

    def cancelled_before_load(self):
        self.bound_event()
        self.marker = "LW-REQUEST q-1 " + self.binding["version"]
        self.tag = "lw_" + sha256(self.marker.encode()).hexdigest()[:16]
        self.spawn["agent_path"] = self.event["agentPath"] = "/root/" + self.tag
        self.turns[0].update(status="cancelled", items=[])
        self.child_items.clear()

    def test_cancelled_before_load_requires_bound_native_creation_and_terminal_evidence(self):
        self.cancelled_before_load()
        record = self.stopped()
        self.assertEqual(record["status"], "cancelled")
        self.assertEqual((record["thread"], record["parent"]), ("executor", "root"))
        self.assertEqual(record["isolation"], "fork_turns=none")
        with self.assertRaises(ValueError):
            host.require_child(self.project, "executor", **self.binding)
        for status in ("inProgress", "interrupted", "unknown", None):
            with self.subTest(status=status), patch.dict(self.turns[0], status=status), self.assertRaises(ValueError):
                self.stopped()
        for target, changes in ((self.binding, {"request": "q-2"}), (self.binding, {"version": "2" * 64}),
                                (self.binding, {"since": None}), (self.event, {"prompt": "LW-REQUEST q-1 wrong"}),
                                (self.event, {"agentThreadId": "other"}), (self.event, {"startedAtMs": 100100}),
                                (self.spawn, {"agent_role": "lw-developer"}), (self.spawn, {"fork_turns": "all"})):
            with self.subTest(changes=changes), patch.dict(target, changes), self.assertRaises(ValueError):
                self.stopped()
        self.child_items.append(decision("旧会话"))
        with self.assertRaises(ValueError):
            self.stopped()
        self.child_items.clear()
        with patch.dict(self.turns[0], items=[{"type": "fileChange", "id": "edit"}]), self.assertRaises(ValueError):
            self.stopped()
        self.spawn["agent_path"] = self.event["agentPath"] = "/root/arbitrary"
        with self.assertRaises(ValueError):
            self.stopped()
        self.event["prompt"] = self.marker
        self.assertEqual(self.stopped()["status"], "cancelled")
        self.spawn["agent_path"] = self.event["agentPath"] = "/root/lw_" + "f" * 16
        with self.assertRaises(ValueError):
            self.stopped()

    def test_failed_first_role_command_is_recoverable_but_never_substitutes_for_a_result(self):
        self.bound_event()
        self.turns[0].update(status="failed", items=[])
        self.child_items.pop()
        success = self.command["aggregatedOutput"]
        self.command.update(status="failed", exitCode=2, aggregatedOutput="failed to load")
        self.assertEqual(self.stopped()["status"], "failed")
        with patch.dict(self.turns[0], items=[self.command]):
            self.assertEqual(self.stopped()["unloaded"]["failedCommand"], "cmd")
        with patch.dict(self.turns[0], items=[{**self.command, "status": "completed", "exitCode": 0}]):
            with self.assertRaises(ValueError):
                self.stopped()
        for changes in ({"status": "inProgress"}, {"status": "completed", "exitCode": 0},
                        {"aggregatedOutput": success}, {"exitCode": None}, {"command": None},
                        {"command": self.command["command"].replace("q-1", "q-2")},
                        {"command": self.command["command"] + " && echo other"}):
            with self.subTest(changes=changes), patch.dict(self.command, changes), self.assertRaises(ValueError):
                self.stopped()
        self.final["text"] = json.dumps({"request": "q-1", "version": self.binding["version"],
                                         "report": {"pass": True}})
        self.child_items.append({"turnId": "review", "item": self.final})
        self.assertEqual(self.stopped()["unloaded"]["answers"], [self.final["text"]])
        self.child_items.pop()
        self.turns[0]["items"] = [self.final]
        self.assertEqual(self.stopped()["unloaded"]["answers"], [self.final["text"]])
        with self.assertRaises(ValueError):
            host.require_child(self.project, "executor", **self.binding)
        self.turns[0]["items"] = []
        self.child_items.append({"turnId": "review", "item": {**self.command, "id": "later", "exitCode": 0}})
        with self.assertRaises(ValueError):
            self.stopped()

    def test_first_load_error_is_not_a_receipt_but_either_native_view_can_block_retry(self):
        dispatch = run_path(str(SCRIPTS / "task_dispatch.py"))
        self.bound_event("lw-pm-review")
        self.command.update(status="failed", exitCode=2, aggregatedOutput="failed to load")
        row = dict(id="q-1", task="T1", role="lw-pm-review", stage="requirements", round=1,
                   version=self.binding["version"], dispatcher="root",
                   history=[dict(action="open", at=self.binding["since"])])
        valid = {k: dict(verdict="pass", basis="已核", issues=[], coverage={f: "已核" for f in checks})
                 for k, checks in dispatch["life"]["REQUIRED"].items()}
        envelope = dispatch["life"]["envelope"]
        flow = SimpleNamespace(project=self.project, host=vars(host))
        self.final["text"] = json.dumps(envelope(row, {"error": "角色加载失败"}))
        for status in ("failed", "completed", "cancelled"):
            self.turns[0]["status"] = status
            result = dispatch["terminal"](flow, row, None, {}, "executor")
            self.assertEqual(result["status"], status)
            self.assertTrue(result["unloaded"])
            self.assertNotIn("answers", result)
            for view in (self.final, self.turns[0]):
                answer = json.dumps(envelope(row, valid))
                change = {"text": answer} if view is self.final else {"items": [{**self.final, "text": answer}]}
                with self.subTest(status=status, summary=view is self.turns[0]), patch.dict(view, change), \
                        self.assertRaisesRegex(ValueError, "已有匹配"):
                    dispatch["terminal"](flow, row, None, {}, "executor")

    def test_subagent_path_cannot_hide_mismatched_creation_or_successful_lookup(self):
        self.cancelled_before_load()
        self.child_items.append({"turnId": "review", "item": self.command})
        with self.assertRaises(ValueError):
            self.stopped()
        self.child_items.clear()
        event = dict(type="collabAgentToolCall", tool="spawnAgent", id="tool",
                     senderThreadId="root", receiverThreadIds=["executor"], status="completed",
                     prompt=self.marker.replace("q-1", "older"), startedAtMs=100270)
        self.rows.append({"turnId": "create", "item": event})
        with self.assertRaises(ValueError):
            self.stopped()
        event["prompt"] = self.marker
        self.assertEqual(self.stopped()["status"], "cancelled")
        self.threads["second"] = {**self.root, "id": "second", "sessionId": "other"}
        with patch.dict(os.environ, CODEX_THREAD_ID="second", CODEX_SESSION_ID="other"):
            with self.assertRaises(ValueError):
                self.stopped()
            self.assertEqual(host.require_unloaded(self.project, "executor", **self.binding, history=True)["parent"],
                             "root")

    def test_role_cli_keeps_legacy_shape_and_requires_both_marker_fields(self):
        self.bound_event()
        legacy = [sys.executable, *self.cli[:4], "lw-tester"]
        old = json.loads(subprocess.check_output(legacy, cwd=self.project, text=True))
        expected = dict(old, request="q-1", version="1" * 64)
        self.assertNotIn("request", old)
        self.assertNotIn("version", old)
        self.assertEqual(json.loads(self.command["aggregatedOutput"]), expected)
        for flag in ("--version", "--request"):
            result = subprocess.run([*legacy, flag, "only"], cwd=self.project, capture_output=True)
            self.assertNotEqual(result.returncode, 0)

    def test_no_project_role_preserves_toml_through_restricted_pipe_encodings(self):
        role = SCRIPTS.parents[2] / "agents/lw-pm.toml"
        for encoding in ("cp1252:strict", "ascii:strict"):
            for args in ([], ["--request", "q1", "--version", "v1"]):
                with self.subTest(encoding=encoding, args=args):
                    output = subprocess.check_output(
                        [sys.executable, "-B", str(host.ROLE_TOOL), "--project", ".", *args, "lw-pm"],
                        cwd=self.project, env={**os.environ, "PYTHONIOENCODING": encoding})
                    data = json.loads(output.decode("ascii"))
                    self.assertFalse(data["project_file_matches"])
                    self.assertEqual(data["role_toml"], role.read_text(encoding="utf-8"))
                    self.assertEqual(data["sha256"], sha256(role.read_bytes()).hexdigest())
                    if args:
                        self.assertEqual((data["request"], data["version"]), ("q1", "v1"))

    def test_reject_self_foreign_project_and_mismatched_parent(self):
        for thread in ("root", "unknown"):
            with self.assertRaises(ValueError):
                host.require_child(self.project, thread, parent="root", role=None)
        for data in ({"parentThreadId": "other"}, {"cwd": str(self.project.parent)}, {"forkedFromId": "x"}):
            with patch.dict(self.child, data), self.assertRaises(ValueError):
                host.require_child(self.project, "executor", parent="root", role=None)
        for data in ({"fork_context": True}, {"fork_turns": "all"}, {"depth": 3}, {"parent_thread_id": "other"}):
            with patch.dict(self.spawn, data), self.assertRaises(ValueError):
                host.require_child(self.project, "executor", parent="root", role=None)

    def test_desktop_requires_creation_and_separate_history_when_switch_is_absent(self):
        del self.spawn["fork_turns"]
        with self.assertRaises(ValueError):
            host.require_child(self.project, "executor", parent="root", role=None)
        self.rows = [{"turnId": "t", "item": dict(type="subAgentActivity", kind="started", id="start",
                                                  agentThreadId="executor", agentPath="/root/reviewer",
                                                  startedAtMs=101000)}]
        self.assertEqual(host.require_child(self.project, "executor", parent="root", role=None)["isolation"],
                         "desktop-new-thread")
        self.child_items.append(decision("从其他会话继承的内容"))
        with self.assertRaises(ValueError):
            host.require_child(self.project, "executor", parent="root", role=None)
        self.child_items.pop()
        self.turns[0]["startedAt"] = 90
        with self.assertRaises(ValueError):
            host.require_child(self.project, "executor", parent="root", role=None)

    def test_receipt_checks_original_and_prevents_duplicate_json_fields(self):
        ref = host.require_receipt(self.project, "executor", '{ "ok" : true }')
        self.assertEqual(ref["item"], "i")
        self.assertEqual(host.require_receipt(self.project, "executor", self.final["text"], previous=ref), ref)
        for text in ('{"ok":false}', '{"ok":false,"ok":true}', '赞成', ""):
            with self.assertRaises(ValueError):
                host.require_receipt(self.project, "executor", text)
        self.final["phase"] = "commentary"
        with self.assertRaises(ValueError):
            host.require_receipt(self.project, "executor", '{"ok":true}')

    def test_previous_reference_allows_only_verified_history_on_handoff(self):
        ref = host.require_receipt(self.project, "executor", self.final["text"])
        self.threads["second"] = {**self.root, "id": "second", "sessionId": "other"}
        with patch.dict(os.environ, CODEX_THREAD_ID="second", CODEX_SESSION_ID="other"):
            self.assertEqual(host.require_receipt(self.project, "executor", self.final["text"],
                                                  parent="root", previous=ref), ref)
            with self.assertRaises(ValueError):
                host.require_receipt(self.project, "executor", self.final["text"], parent="root")
            with self.assertRaises(ValueError):
                host.require_receipt(self.project, "executor", self.final["text"],
                                     parent="root", previous={**ref, "sha256": "fake"})

    def test_previous_original_survives_ack_and_related_questions_but_not_a_new_result(self):
        self.turn_limit = 1
        envelope = {"request": "design-1", "version": "v1", "report": {"cases": ["跨店"]}}
        self.final["text"] = json.dumps(envelope, ensure_ascii=False, indent=2)
        canonical = json.dumps(envelope, sort_keys=True)
        ref = host.require_receipt(self.project, "executor", canonical)
        self.assertEqual(ref["sha256"], sha256(self.final["text"].encode()).hexdigest())
        for index, followup in enumerate((json.dumps({"request": "cases-1", "received": "a" * 64}),
                                          json.dumps({"request": "design-1", "received": ref["sha256"]}),
                                          "答复追问，继续等待人工核对。", canonical)):
            self.turns.insert(0, {"id": f"follow-{index}", "status": "completed",
                                  "items": [{**self.final, "id": f"msg-{index}", "text": followup}]})
            self.assertEqual(host.require_receipt(self.project, "executor", canonical, previous=ref), ref)
        for key in ("thread", "parent", "turn", "item", "sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                host.require_receipt(self.project, "executor", canonical, previous={**ref, key: "other"})
        for change in ({"version": "v2"}, {"report": {"cases": ["已改"]}}):
            other = json.dumps({**envelope, **change})
            with self.subTest(change=change), patch.dict(self.turns[0]["items"][0], text=other):
                with self.assertRaises(ValueError):
                    host.require_receipt(self.project, "executor", canonical, previous=ref)
                with self.assertRaises(ValueError):
                    host.require_receipt(self.project, "executor", canonical)
                with self.assertRaisesRegex(ValueError, "不同原件"):
                    host.require_receipt(self.project, "executor", other)

    def test_partial_answers_cannot_hide_an_original_or_resolve_ambiguous_fields(self):
        self.turn_limit = 1
        payload = dict(request="design-1", version="v1", report=dict(cases=["门店归属"]))
        text = self.final["text"] = json.dumps(payload, sort_keys=True)
        partial = '{"request":"design-1",'

        def read(previous=None):
            return host.require_receipt(self.project, "executor", text, previous=previous)

        ref = read()
        follow = dict(self.final, id="message", text=partial)
        for newer in (True, False):
            for summary in (True, False):
                with self.subTest(newer=newer, summary=summary):
                    turn = dict(id="follow", status="completed", startedAt=101, items=[follow] if summary else [])
                    self.turns.insert(0 if newer else 1, turn)
                    if not summary:
                        self.child_items.insert(0 if newer else 1, dict(turnId="follow", item=follow))
                    self.assertEqual(read(), ref)
                    self.assertEqual(read(ref), ref)
                    with patch.dict(self.final, text=partial), self.assertRaises(ValueError):
                        read(ref)
                    for bad in (json.dumps(dict(payload, version="v2")),
                                '{"request":"design-1","request":"other"}',
                                '{"request":"design-1","report":{"pass":false,"pass":true}}'):
                        with patch.dict(follow, text=bad):
                            for saved in (None, ref):
                                with self.assertRaisesRegex(ValueError, "不同原件|重复字段"):
                                    read(saved)
                    self.turns.remove(turn)
                    if not summary:
                        self.child_items.pop(0 if newer else 1)
        with self.assertRaises(ValueError):
            host.require_receipt(self.project, "executor", partial)

    def test_one_delivery_survives_partial_executor_and_owner_messages_across_pages(self):
        fixtures = run_path(str(Path(__file__).with_name("test_lifecycle.py")))
        f, report = fixtures["LifecycleTest"](), fixtures["DUAL"]
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.host["main_thread"] = lambda _: "root"
        f.threads["pm"]["parent"] = "root"
        self.project = f.root.resolve()
        self.root["cwd"] = self.child["cwd"] = str(self.project)
        f.add(req=None)
        f.cmd("draft", "T1", "--revision", 0, data=f.target)
        opened = f.dispatch("T1", "requirements")
        row = opened["request"]
        self.bound_event(row["role"], row["version"], request=row["id"])
        self.threads["pm"] = {**self.child, "id": "pm", "source": {"subAgent": {
            "thread_spawn": {**self.spawn, "agent_path": "/root/pm"}}}}
        created = int(host.datetime.fromisoformat(row["history"][0]["at"]).timestamp()) + 1
        self.child.update(parentThreadId="pm", createdAt=created)
        self.spawn.update(parent_thread_id="pm", depth=2, agent_path="/root/pm/reviewer")
        self.event.update(agentPath=self.spawn["agent_path"], startedAtMs=created * 1000)
        self.history["pm"] = self.rows
        self.turn_limit = 1
        self.turns[0]["startedAt"] = created + 1
        self.command["startedAtMs"] = (created + 1) * 1000
        self.final["text"] = '{"request":"q0",'
        valid = dict(self.final, id="valid", text=json.dumps(dict(opened["template"], report=report)))
        self.turns.insert(0, dict(id="original", status="completed", items=[valid]))
        f.host.update(require_receipt=host.require_receipt, require_terminal=host.require_terminal,
                      require_child=lambda p, t, **kw: (f.child if t == "pm" else host.require_child)(p, t, **kw))
        cmd = ("dispatch", "T1", "requirements", "--round", 1, "--request", "q0", "--action")
        f.cmd(*cmd, "created", "--thread", "executor")
        ambiguous = '{"request":"q0","request":"other"}'
        with patch.dict(valid, text=ambiguous):
            f.reject(*cmd, "stopped", message="重复字段")
        f.reject(*cmd, "stopped", message="已有匹配")
        pending = f.cmd(*cmd, "receipt", data=report)
        receipt = pending["request"]["receipt"]
        self.assertEqual(receipt["turn"], "original")
        self.assertEqual(receipt["sha256"], sha256(valid["text"].encode()).hexdigest())
        self.turns.insert(0, dict(id="copy", status="completed", items=[dict(valid, id="copy")]))
        self.turns.insert(0, dict(id="newer", status="failed", items=[dict(self.final, id="tail")]))
        f.receive(pending)
        original = f.events["pm"][0]
        f.events["pm"].insert(0, ("newer", dict(self.final, id="cut")))
        f.summaries["pm"] = [("older", dict(self.final, id="older"))]
        for bad in (ambiguous, '{"request":"q0","received":"a","received":"b"}',
                    json.dumps(dict(request="q0", received="b" * 64))):
            with patch.dict(f.events["pm"][0][1], text=bad):
                f.reject(*cmd, "inspect", message="重复字段|收讫")
        self.assertEqual(f.cmd(*cmd, "inspect")["targets"], ["root"])
        f.events["pm"].insert(0, ("copy", dict(original[1], id="copy")))
        with patch.dict(f.events, pm=f.events["pm"][:-1]):
            f.reject(*cmd, "ack", message="收讫")
        result = f.cmd(*cmd, "ack")
        self.assertEqual(result["effect"], "advance")
        self.assertEqual(f.cmd(*cmd, "ack")["effect"], "ignore")
        self.assertEqual(result["request"]["receipt"], receipt)
        self.assertEqual(result["request"]["acks"]["pm"]["proof"], original[0] + "/" + original[1]["id"])
        self.assertEqual(f.deliveries, 1)
        self.assertEqual(len(f.model()["tasks"][0]["drafts"][0]["reviews"]), 1)

    def test_valid_missing_and_wrong_version_across_all_confirmed_terminal_statuses(self):
        body = {"request": "q1", "version": "v1", "report": {"pass": True}}
        text = json.dumps(body)
        self.final["text"] = text
        for status in ("completed", "cancelled", "failed"):
            with self.subTest(status=status), patch.dict(self.turns[0], status=status):
                ref = host.require_receipt(self.project, "executor", text)
                self.assertEqual(host.require_receipt(self.project, "executor", text, previous=ref), ref)
                with self.assertRaises(ValueError):
                    host.require_receipt(self.project, "executor", json.dumps({**body, "version": "old"}))
                with patch.dict(self.turns[0], items=[]):
                    self.assertEqual(host.require_receipt(self.project, "executor", text), ref)
                    with patch.object(self, "child_items", []), self.assertRaises(ValueError):
                        host.require_receipt(self.project, "executor", text)
        for status in ("interrupted", "inProgress", "unknown"):
            with patch.dict(self.turns[0], status=status), self.assertRaises(ValueError):
                host.require_receipt(self.project, "executor", text)

    def test_incomplete_history_cannot_prove_that_a_result_is_uncontested(self):
        self.final["text"] = json.dumps({"request": "q1", "version": "v1", "report": {"pass": True}})
        read = self.call

        def partial(method, args):
            page = read(method, args)
            if method == "thread/turns/list" and args["limit"] > 1:
                page.pop("nextCursor")
            return page

        with patch.object(self, "call", partial), self.assertRaises(ValueError):
            host.require_receipt(self.project, "executor", self.final["text"])

    def test_independent_receipt_refuses_direct_memory_in_either_view(self):
        self.bound_event("lw-tester")
        text = self.final["text"] = json.dumps(dict(request="q-1", version=self.binding["version"], task="T1",
                                                     stage="test", role="lw-tester", round=1, phase="blind",
                                                     report={"observationFiles": []}))
        original = host.require_receipt(self.project, "executor", text, parent="root")
        for server, tool in (("hindsight", "hindsight_search_pages"), ("team", "hindsight_recall"),
                             ("basic-memory", "search_notes")):
            event = dict(id="memory", type="mcpToolCall", server=server, tool=tool, status="completed")
            for view in ("summary", "detail"):
                with self.subTest(server=server, view=view):
                    items = [self.command, event, self.final] if view == "summary" else [self.final]
                    detail = self.child_items.copy()
                    if view == "detail":
                        detail.insert(1, dict(turnId="review", item=event))
                    with patch.dict(self.turns[0], items=items), patch.object(self, "child_items", detail):
                        with self.assertRaisesRegex(ValueError, "记忆"):
                            host.require_receipt(self.project, "executor", text, parent="root")
                        with patch.dict(event, server="codegraph", tool="search"):
                            self.assertEqual(host.require_receipt(self.project, "executor", text, parent="root"), original)

    def test_pre_review_checks_memory_on_first_collection_only(self):
        self.bound_event("lw-code-reviewer")
        text = self.final["text"] = json.dumps(dict(request="q-1", version=self.binding["version"], task="T1",
                                                     stage="pre", role="lw-code-reviewer", round=1, report={}))
        event = dict(id="probe", type="mcpToolCall", server="hindsight", tool="hindsight_diagnose", status="completed")
        self.child_items.insert(1, dict(turnId="review", item=event))
        receipt = host.require_receipt(self.project, "executor", text, parent="root")
        event.update(tool="hindsight_read_page", status="failed")
        self.assertEqual(host.require_receipt(self.project, "executor", text, parent="root"), receipt)
        event.update(status="completed")
        with self.assertRaisesRegex(ValueError, "记忆"):
            host.require_receipt(self.project, "executor", text, parent="root", history=True)
        self.assertEqual(host.require_receipt(self.project, "executor", text, parent="root", previous=receipt), receipt)

    def test_developer_may_consult_project_memory(self):
        self.bound_event("lw-developer")
        text = self.final["text"] = json.dumps(dict(request="q-1", version=self.binding["version"], task="T1",
                                                     stage="develop", role="lw-developer", round=1, report={}))
        event = dict(id="read", type="mcpToolCall", server="hindsight", tool="hindsight_read_page", status="completed")
        self.child_items.insert(1, dict(turnId="review", item=event))
        self.assertEqual(host.require_receipt(self.project, "executor", text, parent="root")["thread"], "executor")

    def test_loaded_terminal_and_receipt_resolve_the_same_original_in_either_view(self):
        self.bound_event("lw-pm-review")
        body = dict(request="q-1", version=self.binding["version"], task="T1", stage="requirements",
                    role="lw-pm-review", round=1, report={"pass": True})
        original = self.final["text"] = json.dumps(body, indent=2)

        def terminal():
            return host.require_terminal(self.project, "executor", **self.binding)

        def receipt(previous=None):
            return host.require_receipt(self.project, "executor", json.dumps(body), parent="root", previous=previous)

        ref = receipt()
        for status in ("completed", "failed", "cancelled"):
            self.turns[0]["status"] = status
            for summary, items in ((True, True), (False, True), (True, False), (False, False)):
                rows = self.child_items if items else self.child_items[:1]
                with self.subTest(status=status, summary=summary, items=items), \
                        patch.dict(self.turns[0], items=[self.final] if summary else []), \
                        patch.object(self, "child_items", rows):
                    result = terminal()
                    self.assertEqual(result["status"], status)
                    self.assertEqual(result["answers"], [original] if summary or items else [])
                    if summary or items:
                        self.assertEqual(receipt(), ref)
                        self.assertEqual(receipt(ref), ref)
                    else:
                        with self.assertRaises(ValueError):
                            receipt(ref)
        for invalid in ({"id": "other"}, {"text": json.dumps({**body, "report": {"pass": False}})},
                        {"text": None}, {"phase": None}, {"phase": "commentary"}):
            with patch.dict(self.turns[0], items=[{**self.final, **invalid}]):
                for check in (terminal, receipt):
                    with self.assertRaises(ValueError):
                        check()
        for check in (terminal, receipt):
            with patch.dict(self.turns[0], status="interrupted"), self.assertRaises(ValueError):
                check()
            with patch.dict(self.child_items[-1], turnId="unknown"), self.assertRaises(ValueError):
                check()
            with patch.dict(self.command, exitCode=1), self.assertRaises(ValueError):
                check()

    def test_terminal_and_receipt_scan_summary_and_item_pages_past_a_match(self):
        self.bound_event()
        self.turn_limit = 1
        self.final["text"] = json.dumps({"request": "q1", "version": "v1", "report": {"pass": True}})
        self.turns.append(dict(id="older", status="completed", items=[]))
        self.child_items.append({"turnId": "older", "item": {"type": "reasoning", "id": "tail"}})
        read = self.call
        for api, offset in (("thread/turns/list", "1"), ("thread/items/list", "2")):
            def partial(method, args):
                page = read(method, args)
                if method == api and args["threadId"] == "executor" and args.get("cursor") == offset:
                    page.pop("nextCursor")
                return page

            with patch.object(self, "call", partial):
                with self.assertRaises(ValueError):
                    host.require_terminal(self.project, "executor", **self.binding)
                with self.assertRaises(ValueError):
                    host.require_receipt(self.project, "executor", self.final["text"])

    def test_first_or_latest_result_cannot_be_selected_across_conflicting_pages_or_native_views(self):
        self.bound_event("lw-pm-review")
        self.turn_limit = 1
        payload = dict(request="q-1", version=self.binding["version"], task="T1", stage="requirements",
                       role="lw-pm-review", round=1, report={"pass": False})
        self.final["text"] = json.dumps(payload, indent=2)
        canonical = json.dumps(payload, sort_keys=True)

        def check(text, previous=None):
            return host.require_receipt(self.project, "executor", text, parent="root",
                                        previous=previous, role="lw-pm-review")

        first = check(canonical)
        for i, answer in enumerate(("还有什么需要确认？", "仅讨论下一步。", canonical,
                                    json.dumps({"request": "q-1", "received": first["sha256"]}),
                                    json.dumps({**payload, "request": "other", "report": {"pass": True}}))):
            item = {**self.final, "id": "msg-" + str(i), "text": answer}
            self.turns.insert(0, {"id": "turn-" + str(i), "status": "completed", "items": [item]})
        self.assertEqual(check(canonical), first)
        self.assertEqual(check(canonical, first), first)
        for changes in ({"report": {"pass": True}}, {"round": 2}, {"version": "other"},
                        {"task": "T2"}, {"stage": "cases"}, {"role": "lw-ui"}):
            other = json.dumps({**payload, **changes})
            latest = {**self.final, "id": "different", "text": other}
            self.turns.insert(0, {"id": "opposite", "status": "completed", "items": [latest]})
            for requested, previous in ((canonical, None), (canonical, first), (other, None)):
                with self.subTest(changes=changes, requested=requested), self.assertRaises(ValueError):
                    check(requested, previous)
            self.turns.pop(0)
            self.child_items.append({"turnId": "missing-summary", "item": latest})
            with self.assertRaises(ValueError):
                check(canonical)
            self.child_items.pop()
            self.assertEqual(check(canonical, first), first)
        for change in ({"request": "q-2"}, {"version": "other"}):
            wrong = json.dumps({**payload, **change})
            with patch.dict(self.final, text=wrong), self.assertRaises(ValueError):
                check(wrong)

    def test_handoff_can_inspect_bound_child_and_collect_only_from_same_project_root(self):
        self.bound_event()
        self.threads["second"] = {**self.root, "id": "second", "sessionId": "other"}
        with patch.dict(os.environ, CODEX_THREAD_ID="second", CODEX_SESSION_ID="other"):
            self.assertEqual(host.require_main(self.project, "root"), "root")
            self.assertEqual(host.require_child(self.project, "executor", **self.binding, history=True)["depth"], 1)
            result = host.require_receipt(self.project, "executor", self.final["text"], parent="root",
                                          role="lw-tester", history=True)
            self.assertEqual(result["parent"], "root")
            with self.assertRaises(ValueError):
                host.require_child(self.project, "executor", **self.binding)
            with self.assertRaises(ValueError):
                host.require_main(self.project, "executor")
            for change in ({"source": "cli"}, {"cwd": str(self.project.parent)}, {"parentThreadId": "other"}):
                with self.subTest(change=change), patch.dict(self.root, change):
                    with self.assertRaises(ValueError):
                        host.require_main(self.project, "root")
                    with self.assertRaises(ValueError):
                        host.require_child(self.project, "executor", **self.binding, history=True)
                    with self.assertRaises(ValueError):
                        host.require_receipt(self.project, "executor", self.final["text"],
                                             parent="root", history=True)

    def test_final_before_failed_followup_and_unknown_status(self):
        self.turns.insert(0, {"id": "retry", "status": "failed", "items": []})
        ref = host.require_receipt(self.project, "executor", self.final["text"])
        self.assertEqual(ref["turn"], "review")
        for status in ("interrupted", "inProgress", "completed", "other"):
            self.turns[0]["status"] = status
            with self.assertRaises(ValueError):
                host.require_receipt(self.project, "executor", self.final["text"])


if __name__ == "__main__":
    unittest.main()
