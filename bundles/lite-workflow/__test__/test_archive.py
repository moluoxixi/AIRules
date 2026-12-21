"""Partial releases, deferral and reopening use the same isolated project fixture."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from test_lifecycle import AT, CASE, DUAL, PASS, LifecycleFixture, sha


class ArchiveTest(LifecycleFixture):
    def test_resume_recognizes_exact_release_and_still_checks_its_originals(self):
        self.start()
        self.plan_round()
        self.deliver()
        self.add("T2")
        self.plan_round("T2")
        self.deliver("T2")
        self.approved("archive", "T2", "task", "--round", 1)
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        before = self.snapshot()
        for task, status in (("T1", "delivered"), ("T2", "archived")):
            info = self.cmd("resume", task)
            gate = info["gate"]
            self.assertEqual(info["status"]["status"], status)
            self.assertEqual((gate["status"], gate["release"], gate["development"], gate["testing"]),
                             ("verified", 1, "已交付", "已通过"))
            self.assertIn("另开轮次", gate["next"])
            self.reject("dispatch", task, "develop", "--round", 1, "--request", "new", "--action", "open")
        self.assertEqual(before, self.snapshot())
        self.code("T1", "changed")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.code("T1", "1")
        line = next(k for k in self.auth if k.startswith("确认归档整项需求 "))
        with patch.dict(self.auth):
            self.auth.pop(line)
            self.assertIn("本人决定", self.cmd("resume", "T1")["gate"]["reason"])
        self.cmd("draft", "R17", "--revision", 1, data=dict(self.target, detail="另行调整撤回条件"))
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")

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
        deferred = self.cmd("resume", "T2")
        self.assertEqual(deferred["status"]["status"], "deferred")
        self.assertIn("reopen", deferred["gate"]["next"])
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

    def test_reopening_with_a_dependency_on_the_prior_release_verifies_both_periods(self):
        self.start()
        self.params["files"] = ["T1.py"]
        self.plan_round()
        self.deliver()
        self.add("T2")
        self.params.update(files=["T2.py"], dependencies=["T1"])
        prior = self.reopen_deferred()
        self.plan_round("T2", authorize=False)
        self.assertNotEqual(self.cmd("resume", "T2")["status"]["status"], "blocked")
        start = ("approve", "T2", "both", "--round", 2)
        self.permit(*start)
        original = (self.root / "T1.py").read_bytes()
        self.code("T1", "变化")
        self.reject(*start, "--preview", message="前置任务 T1")
        self.reject(*start, message="前置任务 T1")
        (self.root / "T1.py").write_bytes(original)
        with patch.dict(self.auth):
            self.auth.pop(next(k for k in self.auth if k.startswith("确认归档整项需求 ")))
            self.reject(*start, message="本人决定")
        self.cmd(*start)
        self.deliver("T2")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 2)
        self.assertEqual(self.model()["tasks"][0], prior["tasks"][0])
        self.assertEqual(self.model()["requirements"][0]["versions"][0], prior["requirements"][0]["versions"][0])
        before = self.snapshot()
        history = self.cmd("resume", "T1")["gate"]
        self.assertEqual(history["status"], "paused")
        self.assertIn("正式第1版", history["next"])
        self.assertNotIn("修订冲突", history["reason"])
        self.assertEqual(self.cmd("resume", "T2")["gate"]["status"], "verified")
        self.code("T1", "再次变化")
        self.assertIn("前置任务 T1", self.cmd("resume", "T2")["gate"]["reason"])
        self.assertEqual(self.snapshot(), before)

    def test_repair_rejects_a_forged_partial_or_complete_release_description(self):
        self.start()
        self.plan_round()
        self.deliver()
        self.add("T2")
        self.reopen_deferred()
        self.plan_round("T2")
        self.deliver("T2")
        self.stage("archive-requirement", DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 2)
        path = self.card / "model.json"
        initial = path.read_bytes()
        for index in (0, 1):
            model = self.model()
            model["requirements"][0]["versions"][index]["detail"] = "未经复核的说明"
            path.write_text(json.dumps(model), encoding="utf-8")
            self.reject("repair", "--revision", model["revision"], message="正式.*说明")
            self.reject("check", message="正式.*说明")
            path.write_bytes(initial)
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
        deferred = self.cmd("resume", "T2")
        self.assertEqual(deferred["status"]["status"], "deferred")
        self.assertIn("reopen", deferred["gate"]["next"])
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
        self.use_prefix(ArchiveTest.start)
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
        history = self.use_prefix(ArchiveTest.deferred_prefix, same_release)
        if before_plan:
            before_plan()
        self.plan_round("T2", authorize=authorize)
        if deliver:
            self.deliver("T2")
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
        self.use_prefix(ArchiveTest.start)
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


def load_tests(loader, tests, pattern):
    from suite_workers import isolated
    return isolated(tests, __name__, first=(
        ArchiveTest.test_same_scope_partial_deferral_requires_task_attribution_before_merging,
        ArchiveTest.test_reopened_delivery_must_prove_the_new_and_original_versions_of_shared_code,
        ArchiveTest.test_formally_released_dependencies_keep_their_original_target_during_later_delivery,
        ArchiveTest.test_reopened_delivery_cannot_replace_an_unrelated_prerequisite_on_the_same_path,
        ArchiveTest.test_shared_rules_need_every_applicable_endpoint_or_explicit_deferral,
    ))


if __name__ == "__main__":
    unittest.main()
