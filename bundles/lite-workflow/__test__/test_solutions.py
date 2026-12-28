"""Exercise technical decisions through the project CLI and the native host test double."""
from copy import deepcopy
import unittest
import test_lifecycle as base


class SolutionTests(base.LifecycleFixture):
    def test_shared_design_respects_the_authorizing_task_and_requested_review(self):
        self.register()
        for key in ("T1", "T2"):
            self.approved("open", "--key", key, "--title", "撤回接口", "--source", "spec.md",
                          "--requirement", "R17@0", data=self.terms(review=["solution"] if key == "T2" else []))
        self.cmd("draft", "T1", "--revision", 0, data=self.target)
        audit = self.goal_review()
        audit["goal"]["intents"].append(self.model()["tasks"][1]["intent"])
        self.stage("requirements", audit)
        self.reject("prepare", "T2", "--round", 1, data=self.params, message="指定技术方案")
        decision = next(line for line in self.auth if "需求并授权" in line and "T1" in line)
        ref = self.auth.pop(decision)
        self.reject("dispatch", "R17", "architecture", "--request", "A1", "--action", "open",
                    "--round", 1, message="本人决定")
        self.auth[decision] = ref
        self.design_solution()
        self.review_solution()
        self.params["solution"] = 1
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.reject("prepare", "T2", "--round", 1, data=self.params, message="技术方案采用")
        self.assertEqual(self.cmd("solutions", "T2")["solutions"][0]["status"], "待本人选择")
        self.approved("approve", "R17", "solution", "--revision", 1)
        self.cmd("prepare", "T2", "--round", 1, data=self.params)
        first, second = self.model()["tasks"]
        self.assertIn("solutionProof", first["rounds"][0])
        self.assertIn("solutionReceipt", second["rounds"][0])

    def test_intent_pins_reviewed_solution_only_for_the_authorized_round(self):
        self.start_intent()
        self.design_solution("T1")
        self.params["solution"] = 1
        self.reject("prepare", "T1", "--round", 1, data=self.params)
        self.review_solution("T1")
        self.assertEqual(self.cmd("solutions", "T1")["solutions"][0]["status"], "已独立通过")
        self.plan_round()
        self.assertEqual(len(self.auth), 1)
        self.assertNotIn("approval", self.model()["tasks"][0]["solutions"][0])
        self.deliver()
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.file("方案1.md", "未审核的新内容")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")

    def report(self, n=1):
        return dict(version=f"v{n}", detail="撤回的并发处理", baseline=["pc@123"],
                    options=[dict(id="A", title="覆盖更新", benefit="改动少", cost="需要人工恢复",
                                  risk="覆盖审核结论", reason="无法保证条件"),
                             dict(id="B", title="条件更新", benefit="保护最终态", cost="检查写入结果",
                                  risk="可能发生竞争", reason="原存储支持原子更新")],
                    choice="B", assumptions=["单库存储"], reconsider="写入跨库时",
                    verification="并发提交审核和撤回", **self.file(f"方案{n}.md", f"技术方案 {n}"))

    def design_solution(self, key="R17"):
        return self.stage("architecture", self.report(self.round), key)

    def review_solution(self, key="R17", passed=True):
        author = self.tools["life"]["subject"](self.model(), key)["solutions"][-1]["reviews"][0]
        report = dict(base.PASS, counterexample="审核先完成时不得撤回", verification="核对拒绝写入与回读")
        if not passed:
            report.update(verdict="fail", issues=["未约定后台任务行为"])
        return self.stage("architecture-review", report, key,
                          ("--owner", author["receipt"]["thread"], "--owner-role", "lw-architect"))

    def accept(self, key="R17"):
        self.design_solution(key)
        self.review_solution(key)
        return self.approved("approve", key, "solution", "--revision", self.round)

    def test_requirement_only_design_can_be_saved_before_any_work_is_started(self):
        self.register()
        self.cmd("draft", "R17", "--revision", 0, data=self.target)
        self.stage("requirements", base.DUAL, "R17")
        self.design_solution()
        self.reject("approve", "R17", "solution", "--revision", 1, "--preview", message="独立回执")
        review = self.review_solution()
        self.assertEqual(review["solution"]["choice"], "B")
        self.reject("archive", "R17", "solution", "--revision", 1, "--preview", message="先确认")
        before = self.snapshot()
        args = ("approve", "R17", "solution", "--revision", 1)
        p = self.permit(*args)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(p["selected"]["authorizesStart"])
        self.assertEqual(p["selected"]["review"]["verdict"], "pass")
        self.assertIn("选项B 不开工", p["decisions"][0])
        self.assertEqual(self.host["_decision"](p["decisions"][0], "bad")[0][0], "采用技术方案")
        self.cmd(*args)
        archive = ("archive", "R17", "solution", "--revision", 1)
        self.reject(*archive, message="缺本人决定")
        self.reject(*archive, "--when-passed", message="按版次")
        line = self.permit(*archive)["decisions"][0]
        self.assertEqual(self.host["_decision"](line, "bad")[0][0], "归档技术方案")
        self.cmd(*archive)
        saved = self.snapshot()
        self.cmd(*archive)
        self.assertEqual(saved, self.snapshot())
        self.assertEqual(self.model()["tasks"], [])
        self.assertEqual(self.model()["requirements"][0]["versions"], [])
        entry = self.cmd("solutions", "R17", "--revision", 1)["solutions"][0]
        self.assertEqual((entry["status"], entry["choice"]), ("已归档", "B"))
        self.assertIn("写入跨库时", saved["handbook.html"].decode())
        self.assertIn("审核先完成时不得撤回", saved["handbook.html"].decode())
        self.assertEqual(saved, self.snapshot())

    def test_design_review_is_separate_and_bound_to_the_actual_author(self):
        self.start()
        self.design_solution()
        self.reject("dispatch", "R17", "architecture-review", "--round", 1, "--request", "bad",
                    "--action", "open", message="实际发起人")
        self.reject("dispatch", "R17", "architecture-review", "--round", 1, "--request", "bad",
                    "--action", "open", "--owner", "wrong", "--owner-role", "lw-architect", message="交付人")
        self.review_solution(passed=False)
        self.reject("approve", "R17", "solution", "--revision", 1, "--preview", message="未独立通过")
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, solution=1), message="采用依据")
        self.round = 2
        self.accept()
        entries = self.cmd("solutions", "T1")["solutions"]
        self.assertEqual([x["status"] for x in entries], ["已采用", "需修订"])
        self.assertFalse(entries[1]["current"])
        self.reject("approve", "R17", "solution", "--revision", 1, message="最新版本")
        author, reviewer = self.model()["requirements"][0]["solutions"][-1]["reviews"]
        self.assertEqual(author["role"], reviewer["role"])
        self.assertNotEqual(author["receipt"]["thread"], reviewer["receipt"]["thread"])

    def test_design_blocker_survives_a_favourable_review_until_a_new_edition(self):
        self.start()
        issue = "旧端不能区分提交失败与 <结果未知>，接口负责人须确认回查方式"
        report = dict(self.report(), blockers=[issue], **self.file("方案1.md", issue))
        self.stage("architecture", report, "R17")
        # Preserve the independent receipt, even if the reviewer missed a declared gap.
        self.assertEqual(self.review_solution()["solution"]["blockers"], [issue])
        status = self.cmd("solutions", "R17")["solutions"][0]
        self.assertEqual(status["status"], "需修订")
        self.assertEqual(status["review"]["verdict"], "pass")
        self.assertIn(issue, self.cmd("resume", "T1")["solutions"][0]["blockers"])
        page = self.snapshot()["handbook.html"].decode()
        self.assertIn("本版采用前须解决", page)
        self.assertIn("独立评审通过也不能解除", page)
        self.assertIn("&lt;结果未知&gt;", page)
        self.assertNotIn("<结果未知>", page)
        for action in ("approve", "archive"):
            self.reject(action, "R17", "solution", "--revision", 1, "--preview", message="阻塞.*新版")
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, solution=1), message="采用依据")
        self.round = 2
        self.design_solution()
        self.reject("approve", "R17", "solution", "--revision", 2, "--preview", message="独立回执")
        self.review_solution()
        self.approved("approve", "R17", "solution", "--revision", 2)
        current, prior = self.cmd("solutions", "R17")["solutions"]
        self.assertEqual((current["status"], prior["blockers"]), ("已采用", [issue]))

    def test_plan_blocker_prevents_start_without_forcing_a_formal_design(self):
        self.start()
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        issue = "消息写入后丢失确认，后端负责人须明确 <去重键> 才能避免重复入账"
        self.stage("plan", dict(self.plan, blockers=[issue], **self.file("plan.md", issue)))
        page = self.snapshot()["handbook.html"].decode()
        self.assertIn("本稿开工前须解决", page)
        self.assertIn("&lt;去重键&gt;", page)
        self.assertNotIn("<去重键>", page)
        self.stage("design", self.design)
        self.stage("cases", base.PASS)
        self.reject("approve", "T1", "both", "--round", 1, "--preview", message="阻塞.*修订")
        self.approved("approve", "T1", "cases", "--round", 1)
        self.reject("approve", "T1", "start", "--round", 1, "--preview", message="阻塞")
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "early", "--action", "open",
                    message="阻塞")
        resume = self.cmd("resume", "T1")
        self.assertEqual(resume["gate"]["status"], "paused")
        self.assertIn("阻塞", resume["gate"]["reason"])
        self.assertEqual(resume["status"]["status"], "blocked")
        self.assertIn("修订", resume["status"]["next"])
        self.cmd("revise", "T1", "plan", "--round", 1, "--generation", 1)
        changes = "按租户与流水号防重。上线前须由值班人核实告警窗口，尚未演练"
        updated = self.file("plan2.md", changes)
        self.stage("plan", dict(self.plan, detail=changes, version="p2", blockers=[], **updated))
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "still-early", "--action", "open",
                    message="人工决定")
        self.approved("approve", "T1", "start", "--round", 1)
        self.stage("develop", self.code())

    def test_replayed_design_is_recorded_but_needs_a_changed_original_and_a_fresh_review(self):
        self.start()
        issue = "旧端无法识别写入结果，客户端负责人须给出兼容分支"
        self.stage("architecture", dict(self.report(), blockers=[issue], **self.file("方案1.md", issue)), "R17")
        self.review_solution()
        self.round = 2
        self.stage("architecture", dict(self.report(2), **self.file("方案2.md", issue)), "R17")
        self.review_solution()
        # Preserve both receipts exactly. The decision has to account for past blockers, too.
        author = self.model()["requirements"][0]["solutions"][-1]["reviews"][0]["report"]
        self.assertNotIn("blockers", author)
        current = self.cmd("solutions", "R17")["solutions"][0]
        self.assertEqual(current["status"], "需修订")
        self.assertIn("原件", current["blockers"][0])
        self.reject("approve", "R17", "solution", "--revision", 2, "--preview", message="阻塞")
        self.round = 3
        self.accept()
        page = self.snapshot()["handbook.html"].decode()
        self.assertIn("历史阻塞", page)
        self.assertNotIn("请提交新版", page)

    def test_plan_replay_and_overwrite_remain_revisable_on_the_same_round(self):
        self.start()
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        self.stage("design", self.design)
        self.stage("cases", base.PASS)
        self.approved("approve", "T1", "cases", "--round", 1)
        issue = "消费确认丢失时有重复入账风险，需明确去重键"
        self.stage("plan", dict(self.plan, blockers=[issue], **self.file("plan.md", issue)))
        for version, path, body in (("p2", "again.md", issue), ("p3", "plan.md", "覆盖了旧计划")):
            self.cmd("revise", "T1", "plan", "--round", 1, "--generation", int(version[1]) - 1)
            self.stage("plan", dict(self.plan, version=version, blockers=[], **self.file(path, body)))
            self.assertEqual(self.cmd("resume", "T1")["status"]["status"], "blocked")
            self.reject("approve", "T1", "start", "--round", 1, "--preview", message="阻塞")
        self.cmd("revise", "T1", "plan", "--round", 1, "--generation", 3)
        self.stage("plan", dict(self.plan, version="p4", **self.file("ready.md", "已明确租户和单据号防重")))
        self.approved("approve", "T1", "start", "--round", 1)
        page = self.snapshot()["handbook.html"].decode()
        self.assertIn("历史稿 · p1", page)
        self.assertIn("当前稿 · p4", page)
        self.assertNotIn("本稿开工前须解决", page)

    def test_plan_blockers_follow_the_same_goal_across_rounds_only(self):
        self.start()
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        issue = "提交超时后能否重发未定，须由产品明确"
        plan = dict(self.plan, **self.file("plan.md", "读回当前记录，不自动重发"))
        self.stage("plan", dict(plan, blockers=[issue]))
        self.round = 2
        self.cmd("prepare", "T1", "--round", 2, data=dict(self.params, reason="复核失败重试"))
        self.stage("plan", dict(plan, version="p2"))
        self.assertEqual(self.cmd("resume", "T1")["status"]["status"], "blocked")
        self.cmd("draft", "R17", "--revision", 1, data=dict(self.target, detail="超时后只允许回查，不能重发"))
        self.stage("requirements", base.DUAL, "R17")
        self.round = 3
        self.cmd("prepare", "T1", "--round", 3, data=self.params)
        self.stage("plan", dict(plan, version="p3"))
        self.assertEqual(self.cmd("resume", "T1")["status"]["status"], "active")

    def test_blocker_descriptions_must_be_lists_of_non_blank_text(self):
        self.start()
        flow = self.tools["life"]["Workflow"](self.model(), self.root, self.host)
        for stage in ("architecture", "plan"):
            for bad in (False, None, "没有", [""], ["  "], [42]):
                with self.subTest(stage=stage, bad=bad), self.assertRaises(ValueError):
                    report = self.report() if stage == "architecture" else self.plan
                    self.tools["life"]["dispatcher"]()["check_report"](
                        flow, {"stage": stage, "round": 1},
                        dict(report, blockers=bad), None, {})

    def test_blockers_are_visible_only_with_the_matching_selected_source(self):
        from test_atlas import atlas
        self.start()
        self.cmd("prepare", "T1", "--round", 1, data=self.params)
        plan_gap, solution_gap = "重复消费没有去重依据", "旧版无法回读新写入"
        self.stage("plan", dict(self.plan, blockers=[plan_gap]))
        self.stage("architecture", dict(self.report(), blockers=[solution_gap]), "R17")
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html"}

        def check(exposed):
            graph = atlas.Atlas(self.root.resolve(), scope, {})
            plan = graph.data["tasks"][0]["rounds"][0]
            solution = graph.data["requirements"][0]["solutions"][0]
            for record, reason in ((plan, plan_gap), (solution, solution_gap)):
                self.assertEqual(record.get("blockers", []), [reason] if exposed else [])
                self.assertEqual(reason in graph.body.decode(), exposed)
            if not exposed:
                self.assertNotIn("file", solution["source"])
                self.assertFalse(any(ref.get("file") for ref in plan["materials"]))

        check(False)
        scope.update(plan="plan.md", solution="方案1.md")
        check(True)
        self.file("plan.md", "新一版实施稿")
        self.file("方案1.md", "新一版设计稿")
        check(False)

    def test_selected_design_cannot_be_dropped_or_grant_start_permission(self):
        self.start()
        self.accept()
        self.reject("prepare", "T1", "--round", 1, data=self.params, message="须明确引用")
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, solution=1, baseline=["pc@456"]),
                    message="适用基线")
        self.params["solution"] = 1
        self.plan_round(authorize=False)
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "early", "--action", "open",
                    message="人工决定")
        self.assertEqual(self.cmd("solutions", "T1")["solutions"][0]["status"], "已采用")
        p = self.permit("approve", "T1", "both", "--round", 1)
        self.assertIn("技术方案1 选项B", p["decisions"][1])
        self.assertEqual(self.host["_decision"](p["decisions"][1], "bad")[0][0], "按方案开工")
        self.cmd("approve", "T1", "both", "--round", 1)
        self.deliver()
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.assertIn("依据技术方案 1", self.snapshot()["handbook.html"].decode())
        self.file("方案1.md", "变更后")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.reject("archive", "T1", "task", "--round", 1, "--preview", message="原件已变化")

    def test_changed_inputs_keep_history_and_require_new_review(self):
        self.start()
        self.accept()
        self.assertIn("尚未开工", self.cmd("resume", "T1")["gate"]["next"])
        self.cmd("draft", "R17", "--revision", 1, data=dict(self.target, detail="新的业务条件"))
        self.assertFalse(self.cmd("solutions")["solutions"][0]["current"])
        self.reject("archive", "R17", "solution", "--revision", 1, "--preview")
        self.stage("requirements", base.DUAL)
        self.reject("prepare", "T1", "--round", 1, data=dict(self.params, solution=1))
        self.reject("approve", "R17", "solution", "--revision", 1, message="目标或技术方案已变")

    def test_independent_task_design_and_input_tampering(self):
        self.start(None)
        self.accept("T1")
        current = self.model()
        self.assertEqual(self.cmd("solutions", "T1")["solutions"][0]["choice"], "B")
        for name, value in (("choice", "A"), ("options", []), ("baseline", ["other"])):
            model = deepcopy(current)
            model["tasks"][0]["solutions"][0]["reviews"][0]["report"][name] = value
            with self.assertRaises(ValueError):
                self.tools["validate"](model)
        self.reject("approve", "T1", "solution", "--round", 1, message="按版次")
        self.reject("approve", "T1", "start", "--revision", 1, message="明确轮次")
        self.file("方案1.md", "另一方案")
        self.reject("archive", "T1", "solution", "--revision", 1, "--preview", message="原件已变化")

    def test_without_a_goal_only_offline_discovery_is_available(self):
        self.assertEqual(self.cmd("solutions")["solutions"], [])
        self.assertFalse(self.card.exists())
        self.reject("solutions", "--revision", 1, message="所属对象")
        self.register()
        self.cmd("draft", "R17", "--revision", 0, data=self.target)
        self.reject("dispatch", "R17", "architecture", "--round", 1, "--request", "design",
                    "--action", "open", message="独立回执")

    def test_author_cannot_review_and_review_cannot_follow_changed_sources(self):
        self.start()
        self.design_solution()
        args = ("dispatch", "R17", "architecture-review", "--round", 1, "--request", "check", "--action")
        author = self.model()["requirements"][0]["solutions"][0]["reviews"][0]["receipt"]["thread"]
        opened = self.cmd(*args, "open", "--owner", author, "--owner-role", "lw-architect")
        self.reject(*args, "created", "--thread", author, message="独立会话")
        self.reject("dispatch", "R17", "architecture", "--round", 2, "--request", "overlap",
                    "--action", "open", message="在途委派")
        report = dict(base.PASS, counterexample="先审后撤", verification="核对读回")
        self.threads["reviewer"] = dict(thread="reviewer", parent=author, role="lw-architect",
                                        status="completed", isolation="fork_turns=none",
                                        created=self.creation(opened), answer={**opened["template"], "report": report})
        self.cmd(*args, "created", "--thread", "reviewer")
        self.file("方案1.md", "审阅期间原文已变")
        pending = self.cmd(*args, "receipt", data=report)
        self.receive(pending)
        self.assertEqual(self.cmd(*args, "ack")["effect"], "blocked")
        self.assertEqual(len(self.model()["requirements"][0]["solutions"][0]["reviews"]), 1)
        self.reject("approve", "R17", "solution", "--revision", 1, "--preview", message="原件已变化")
        self.round = 2
        self.accept()

    def test_design_retry_requires_the_original_stop_and_handoff(self):
        self.start()
        design = self.report()
        request = self.create("R17", "architecture", design)["request"]["id"]
        before = self.snapshot()
        history = self.cmd("solutions", "R17", "--revision", 1)
        self.assertEqual(history["solutions"], [])
        self.assertEqual(history["solutionRequests"][0]["request"], request)
        self.assertIn(request, self.cmd("resume", "T1")["gate"]["next"])
        self.assertEqual(before, self.snapshot())
        args = ("dispatch", "R17", "architecture", "--round", 1, "--request", "again", "--action", "retry",
                "--previous", request, "--progress", "spec.md")
        self.reject(*args, message="终结")
        self.reject("dispatch", "R17", "architecture", "--round", 1, "--request", request, "--action",
                    "stopped", message="原始回执")
        writer = self.threads["t" + str(self.n)]
        writer.pop("answer")
        writer["status"] = "failed"
        self.dispatch("R17", "architecture", action="stopped")
        replacement = self.cmd(*args)
        self.assertEqual(replacement["effect"], "create")
        self.assertEqual(self.cmd(*args)["effect"], "lookup")
        self.assertEqual([r["request"] for r in self.cmd("solutions")["solutionRequests"]], ["again"])
        self.threads["next"] = dict(thread="next", parent="main", role="lw-architect",
                                    status="completed", isolation="fork_turns=none",
                                    created=self.creation(replacement), answer={**replacement["template"], "report": design})
        self.dispatch("R17", "architecture", request="again", action="created", more=("--thread", "next"))
        self.dispatch("R17", "architecture", request="again", action="receipt", data=design)
        self.dispatch("R17", "architecture", request="again", action="ack")
        self.assertEqual(self.cmd("solutions")["solutionRequests"], [])
        self.review_solution()
        self.approved("approve", "R17", "solution", "--revision", 1)

    def test_new_edition_cannot_inherit_an_unstarted_approval(self):
        self.start()
        self.accept()
        self.params["solution"] = 1
        self.plan_round()
        self.round = 2
        self.accept()
        self.reject("dispatch", "T1", "develop", "--round", 1, "--request", "old",
                    "--action", "open", message="技术方案已更新")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="须明确引用")
        self.params["solution"] = 2
        self.plan_round()
        self.deliver()
        self.assertEqual(self.model()["tasks"][0]["rounds"][-1]["solution"], 2)

    def check_split_revision(self, first, peer):
        self.target["scope"] = ["PC", "服务端"]
        self.start()
        self.accept()
        self.params.update(solution=1, scope=self.target["scope"], integration="required",
                           files=["front.py", "back.py"])
        self.plan_round()
        opened = self.dispatch("T1", "develop", request=first, data={**base.SPLIT, "part": first})
        base.LifecycleTest.part_writer(self, opened, self.code(first))
        self.round = 2
        report = dict(self.report(2), choice="A")
        self.stage("architecture", report, "R17")
        self.review_solution()
        self.approved("approve", "R17", "solution", "--revision", 2)
        self.round = 1
        self.assertEqual(self.dispatch("T1", "develop", request=first, action="inspect")["effect"], "lookup")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        command = ("dispatch", "T1", "develop", "--round", 1, "--request", peer, "--action", "open")
        self.reject(*command, "--preview", data={"part": peer}, message="技术方案已更新")
        self.assertIsNone(base.LifecycleTest.part_ack(self, first))
        self.reject(*command, data={"part": peer}, message="技术方案已更新")
        self.assertNotIn(peer, self.model()["tasks"][0]["dispatches"])
        self.round = 2
        self.params["solution"] = 2
        self.plan_round()
        new = self.dispatch("T1", "develop", request=peer, data={**base.SPLIT, "part": peer})
        self.assertEqual((new["effect"], new["solution"]["choice"]), ("create", "A"))

    def test_new_solution_blocks_first_backend_dispatch_but_keeps_frontend_receipt(self):
        self.check_split_revision("front", "back")

    def test_new_solution_blocks_first_frontend_dispatch_but_keeps_backend_receipt(self):
        self.check_split_revision("back", "front")

    def test_launched_work_keeps_its_own_version_while_a_new_one_is_reviewed(self):
        self.start()
        self.accept()
        self.params["solution"] = 1
        self.plan_round()
        code = self.code()
        req = self.create("T1", "develop", code)["request"]["id"]
        self.round = 2
        self.accept()
        self.round = 1
        self.dispatch("T1", "develop", request=req, action="receipt", data=code)
        self.dispatch("T1", "develop", request=req, action="ack")
        self.stage("pre", base.PASS)
        self.stage("test", self.observations())
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "verified")
        self.assertEqual(self.model()["tasks"][0]["rounds"][0]["solution"], 1)
        self.stage("archive-requirement", base.DUAL, "R17")
        self.approved("archive", "R17", "requirement", "--revision", 1)
        self.assertEqual(self.cmd("solutions", "R17", "--revision", 1)["solutions"][0]["status"], "已采用")

    def test_read_only_atlas_requires_the_selected_design_for_option_text_and_evidence(self):
        from test_atlas import atlas, atlas_facts
        self.start()
        self.accept()
        self.params["solution"] = 1
        self.plan_round()
        self.deliver()
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                 "code": "T1.py", "plan": "plan.md", "cases": "cases.md"}
        for i, obs in enumerate(self.model()["tasks"][0]["rounds"][0]["reviews"][-1]["report"]["observations"]):
            scope[f"proof{i}"] = obs["source"]

        def check(visible):
            before = self.snapshot()
            graph = atlas.Atlas(self.root.resolve(), scope, {})
            row = graph.data["requirements"][0]["solutions"][0]
            rd = graph.data["tasks"][0]["rounds"][0]
            self.assertEqual((rd["solution"], rd["verified"]), (1, visible))
            self.assertEqual("options" in row, visible)
            summary = atlas_facts.brief(graph.data)
            self.assertIn("技术方案第 1 版", summary)
            self.assertEqual("写入跨库时" in summary, visible)
            self.assertEqual("note" in row["source"], not visible)
            key = "model/model.json"
            raw = atlas.render_text(key, graph.selected.original(key), graph.selected)[0]
            for phrase in ("条件更新", "写入跨库时", "审核先完成时不得撤回"):
                self.assertEqual(phrase in graph.body.decode(), visible)
                if "design" not in scope:
                    self.assertNotIn(phrase, raw)
            self.assertEqual(before, self.snapshot())
        check(False)
        scope["design"] = "方案1.md"
        check(True)
        self.file("方案1.md", "修改原件")
        check(False)


if __name__ == "__main__":
    unittest.main()
