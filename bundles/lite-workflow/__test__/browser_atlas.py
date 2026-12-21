"""Exercise the selected-source reader against isolated temporary files in the existing Chromium gate."""
import base64
import json
import os
from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit

from playwright.sync_api import expect

from browser_compat import ChromiumEnvironment
import test_atlas


class AtlasBrowserCompatibility(ChromiumEnvironment):
    def setUp(self):
        self.fixture = test_atlas.AtlasTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        sample = self.fixture
        sample.guide["summary"] = "店长提交申请后，电脑和手机应看到相同的结果。"
        sample.guide["why"] = "沿提交到刷新核对两端。"
        sample.guide["changes"] = [dict(title="增加提交结果回读", date="2026-12-12", feature="save",
                                        source="product/spec.md#L2")]
        sample.guide["flows"][0]["steps"][0].update({"from": "草稿", "to": "待审", "method": "save",
                                                     "exception": "中途取消仍为草稿"})
        sample.guide["flows"][0]["steps"][1].update({"from": "待审", "to": "已保存", "method": "post"})
        sample.file("rules/flow.md", """# 申请说明
[原文](spec.md)
[越界](../other/avoid-me.md)
![外链](https://example.invalid/never.png)
<script>bad()</script>
```mermaid
flowchart TD
A[保存] --> B[刷新]
```
""")
        sample.file("rules/sample.pdf", b"%PDF-1.4\n% fixture")
        source = sample.pin("product/spec.md")
        tasks = [dict(id=f"T{i:02}", title=f"核对提交结果 {i:02}", detail="测试用历史任务",
                      recordedAt=f"2026-11-{i:02}T12:00:00+08:00", contexts=[], results=[],
                      source="rules/spec.md", sourceBinding=dict(status="bound", sha256=source["sha256"]))
                 for i in range(1, 29)]
        sample.file("history/model.json", json.dumps({"schema": "project-panorama/1", "revision": 1,
                                                      "requirements": [], "features": [], "tasks": tasks}))
        sample.source["history"] = "history/model.json"
        sample.clause["tasks"] = ["T01"]
        sample.guide["requirements"][0]["clauses"].append({
            "id": "history", "title": "核对历史进度", "feature": "save", "source": "product/spec.md#L1",
            "tasks": [t["id"] for t in tasks[1:-1]], "targets": ["电脑"],
        })
        sample.observation("电脑", "pass", task="T01", case="TC01")
        sample.observation("手机", "fail", task="T01", case="TC01")
        self.before = sample.snapshot()
        self.model = sample.open()
        sample.server(self.model)
        self.root = sample.base
        self.context = self.browser.new_context(viewport={"width": 806, "height": 934})
        self.addCleanup(self.context.close)
        self.context.set_default_timeout(5500)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        def intercept(route):
            target = urlsplit(route.request.url)
            if target.scheme == "http" and target.netloc == urlsplit(self.root).netloc:
                route.continue_()
            else:
                self.errors.append("unexpected external resource")
                route.abort()
        self.context.route("**/*", intercept)

    def tearDown(self):
        self.assertFalse(self.errors)
        self.assertEqual(self.fixture.snapshot(), self.before)

    def view(self, route, title):
        self.page.goto(self.root + "/#" + route)
        expect(self.page.locator(".title h1")).to_have_text(title)

    def capture(self, label):
        """Optional acceptance captures of this isolated fixture only."""
        folder = os.getenv("RF_ATLAS_CAPTURE")
        if folder:
            dest = Path(folder)
            if not dest.is_absolute() or not dest.is_dir():
                self.fail("RF_ATLAS_CAPTURE must be an existing absolute directory")
            self.page.screenshot(path=dest / f"atlas-{label}.jpg", type="jpeg", quality=91, animations="disabled")

    def file_route(self, name):
        return "file/" + self.model.selected.files[name]["key"]

    def hidden(self, value):
        self.page.evaluate("""value => {
            Object.defineProperty(document, 'hidden', {value, configurable: true})
            document.dispatchEvent(new Event('visibilitychange'))
        }""", value)

    def long_source(self):
        sample = self.fixture
        sample.file("client/trail.ts", "\n".join(f"// {i} " + "reading-position " * 18 for i in range(1, 361)))
        sample.guide["features"][0]["refs"].append("client/trail.ts#L70")
        self.before = sample.snapshot()
        self.use_map(sample.root, sample.source, sample.guide)
        return self.file_route("client/trail.ts")

    def tall_files(self):
        sample = self.fixture
        png = base64.b64decode(self.page.evaluate("""() => {
            const canvas = document.createElement('canvas')
            canvas.width = 520
            canvas.height = 6200
            canvas.getContext('2d').fillRect(0, 0, canvas.width, canvas.height)
            return canvas.toDataURL().split(',')[1]
        }"""))
        sample.file("rules/tall.png", png)
        diagram = "\n```mermaid\nflowchart TD\n A-->B-->C-->D-->E-->F-->G\n```\n"
        sample.file("rules/tall.md", "# 流程\n" + diagram * 4)
        self.before = sample.snapshot()
        self.use_map(sample.root, sample.source, sample.guide)
        return png

    def use_map(self, root, scope, guide):
        self.model = test_atlas.atlas.Atlas(root.resolve(), scope, guide)
        self.fixture.server(self.model)
        self.root = self.fixture.base

    def project_sample(self, duplicate=False):
        """Only local fixtures and simulated receipts. No host or project access."""
        case = self.fixture.project_case()
        case.file("source.py", "rule='原规则'")
        fid = case.approved("feature", "--title", "门店申请", "--detail", "原规则", "--source", "spec.md",
                            "--role", "本人", "--baseline", "pc@1", "--environment", "本地隔离",
                            "--proof", "source.py:1", "--quote", "rule='原规则'")["id"]
        case.target.update(title="审核前撤回", features=[fid])
        case.start()
        case.approved("link", "T1", "--feature", fid + "@1")
        case.plan_round()
        case.deliver()
        case.register("R18")
        case.approved("open", "--key", "T2", "--title", "总部审核后保护原单", "--source", "spec.md",
                      "--requirement", "R18@0")
        case.cmd("draft", "T2", "--revision", 0,
                 data=dict(case.target, title="总部审核", acceptance=["总部审核后原单不可改"]))
        case.approved("open", "--key", "T3", "--title", "修正文案", "--source", "spec.md")
        if duplicate:
            case.approved("open", "--key", "T4", "--title", "总部审核后保护原单", "--source", "spec.md",
                          "--requirement", "R18@0")
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                 "code": "T1.py", "origin": "source.py", "plan": "plan.md", "cases": "cases.md"}
        self.fixture.proofs(case, scope)
        guide = dict(title="星禾 · 隔离样本", roles=["店长", "审核人", "申请人", "店长、 申请人"],
                     summary="门店提交申请，总部审核。",
                     sources=[dict(id="product", kind="product"), dict(id="code", kind="service")],
                     flows=[dict(id="flow", feature=fid, title="提交申请",
                                 steps=[dict(actor="店长", title="提交", source="code/T1.py")])])
        before = case.snapshot()
        self.addCleanup(lambda: self.assertEqual(before, case.snapshot()))
        self.use_map(case.root, scope, guide)

    def test_technical_decisions_are_searchable_only_with_their_selected_original(self):
        from test_solutions import SolutionTests
        case = SolutionTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.start()
        case.accept()
        before = case.snapshot()
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html"}
        self.use_map(case.root, scope, {})
        page = self.page
        self.view("req/R17", "撤回")
        expect(page.locator("main")).not_to_contain_text("条件更新")
        page.keyboard.press("Control+k")
        page.locator("#query").fill("写入跨库时")
        expect(page.locator('#matches a[href="#req/R17"]')).to_have_count(0)
        self.use_map(case.root, dict(scope, solution="方案1.md"), {})
        self.view("tasks", "任务中心")
        page.keyboard.press("Control+k")
        page.locator("#query").fill("写入跨库时")
        page.locator('#matches a[href="#req/R17"]').click()
        design = page.locator("details").filter(has_text="技术方案第 1 版")
        expect(design).to_contain_text("已采用")
        for text in ("覆盖更新", "未选理由", "条件更新", "原存储支持原子更新", "审核先完成时不得撤回"):
            expect(design.get_by_text(text, exact=False).first).to_be_visible()
        expect(page.locator("main")).to_contain_text("不会授权开工")
        page.set_viewport_size({"width": 375, "height": 800})
        self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth"))
        design.scroll_into_view_if_needed()
        self.capture("technical-decision")
        design.get_by_role("link", name=re.compile("技术方案原件")).click()
        expect(page.locator(".title h1")).to_have_text("方案1.md")
        self.assertEqual(before, case.snapshot())

    def test_unresolved_design_and_plan_appear_at_the_right_decision(self):
        from test_solutions import SolutionTests
        case = SolutionTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.start()
        case.cmd("prepare", "T1", "--round", 1, data=case.params)
        plan_gap = "消费已写入但确认丢失，后端负责人须明确去重键"
        design_gap = "旧客户端遇到 <未知状态> 可能重复提交"
        case.stage("plan", dict(case.plan, blockers=[plan_gap], **case.file("plan.md", plan_gap)))
        case.stage("architecture", dict(case.report(), blockers=[design_gap],
                                        **case.file("方案1.md", design_gap)), "R17")
        case.review_solution()
        before = case.snapshot()
        scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html",
                     solution="方案1.md", plan="plan.md")
        self.use_map(case.root, scope, {})
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.view("req/R17", "撤回")
        decision = self.page.locator("details").filter(has_text="技术方案第 1 版")
        for phrase in ("需修订", "采用前须解决", design_gap, "重新独立评审", "通过，原稿仍有阻塞项"):
            expect(decision).to_contain_text(phrase)
        expect(decision).not_to_contain_text("待本人选择")
        self.assertFalse(self.page.evaluate("document.documentElement.scrollWidth > innerWidth"))
        decision.scroll_into_view_if_needed()
        self.capture("decision-blockers")
        self.view("progress", "项目进展")
        revisions = self.page.locator(".next-actions > div").filter(has_text="待修订")
        expect(revisions).to_contain_text(design_gap)
        expect(revisions).to_contain_text(plan_gap)
        expect(self.page.locator(".next-actions").get_by_text("可选下一步")).to_have_count(0)
        self.assertFalse(self.page.evaluate("document.documentElement.scrollWidth > innerWidth"))
        self.view("task/T1", "撤回接口")
        plan = self.page.locator("details").filter(has_text="第 1 轮 · 目标 1")
        expect(plan).to_contain_text("开工前须解决")
        expect(plan).to_contain_text(plan_gap)
        self.assertFalse(self.page.evaluate("document.documentElement.scrollWidth > innerWidth"))
        self.assertEqual(before, case.snapshot())

    def test_changed_design_sources_and_earlier_plans_are_not_current_actions(self):
        from test_solutions import SolutionTests
        case = SolutionTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.start()
        case.cmd("prepare", "T1", "--round", 1, data=case.params)
        old = "旧目标的开工阻塞"
        case.stage("plan", dict(case.plan, blockers=[old]))
        case.stage("architecture", dict(case.report(), blockers=["旧端无法识别状态"]), "R17")
        scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html", plan="plan.md")
        self.use_map(case.root, scope, {})
        self.view("progress", "项目进展")
        actions = self.page.locator(".next-actions > div").filter(has_text="待修订")
        expect(actions).to_contain_text("技术方案第 1 版")
        expect(actions).to_contain_text("未选择")
        expect(actions).not_to_contain_text("旧端无法识别状态")
        case.file("方案1.md", "无关的新内容")
        scope["solution"] = "方案1.md"
        self.use_map(case.root, scope, {})
        self.view("req/R17", "撤回")
        card = self.page.locator("details").filter(has_text="技术方案第 1 版")
        card.locator("summary").first.click()
        expect(card).to_contain_text("原件已变")
        expect(card.get_by_role("link")).to_have_count(0)
        case.cmd("draft", "R17", "--revision", 1, data=dict(case.target, detail="新目标待审"))
        self.use_map(case.root, scope, {})
        self.view("progress", "项目进展")
        expect(self.page.locator(".next-actions")).not_to_contain_text(old)
        self.view("task/T1", "撤回接口")
        plan = self.page.locator("details").filter(has_text="第 1 轮 · 目标 1")
        expect(plan).to_contain_text("历史阻塞")
        expect(plan).not_to_contain_text("开工前须解决")

    def test_adjacent_references_render_and_navigate(self):
        sample = self.fixture
        sample.file("public.md", "# 公开原件")
        sample.file("private.md", "# 核销原件")
        docs = {
            "reference.md": (
                "[核销限额八万][公开说明][可查]",
                "[核销限额八万]: private.md\n"
                "[限额]: private.md\n[可查]: public.md",
            ),
            "shortcut.md": (
                "[核销限额八万] [公开说明]",
                "[核销限额八万]: private.md\n"
                "[限额]: private.md\n[公开说明]: public.md",
            ),
            "comment.md": (
                "[公开说明]<!-- 普通注释 -->[核销限额八万][限额]",
                "[公开说明]: public.md\n"
                "[核销限额八万]: public.md\n[限额]: private.md",
            ),
            "unique.md": (
                "[公开说明]<!-- 普通注释 -->[核销限额八万][限额]",
                "[公开说明]: public.md\n[限额]: private.md",
            ),
        }
        docs.update(test_atlas.adjacent_reference_cases())
        for name, (heading, definitions) in docs.items():
            sample.file(name, f"# {heading}\n\n{definitions}\n末行")
        self.before = sample.snapshot()

        for selected in (False, True, False):
            names = [*docs, "public.md"] + (["private.md"] if selected else [])
            guide = {"sources": [{"id": "product", "files": names}]}
            self.use_map(sample.root, {"product": "."}, guide)
            public = self.file_route("product/public.md")

            for name, (raw_heading, definitions) in docs.items():
                with self.subTest(name=name, selected=selected):
                    key = "product/" + name
                    route = self.file_route(key)
                    self.page.goto(self.root + "/#" + route)
                    article = self.page.locator("article.document")
                    heading = article.locator("h1").first
                    if "\n" in raw_heading:
                        heading = article
                    expect(heading).to_contain_text("公开说明")
                    if selected:
                        expect(heading).to_contain_text("核销限额八万")
                    else:
                        expect(heading).not_to_contain_text("核销限额八万")
                        expect(heading).to_contain_text(test_atlas.atlas.OUTSIDE)

                    link = heading.get_by_role("link", name="公开说明", exact=True)
                    expect(link).to_have_count(1)
                    expect(link).to_have_attribute("href", "#" + public)
                    link.click()
                    expect(self.page).to_have_url(self.root + "/#" + public)
                    expect(self.page.locator("article.document h1")).to_have_text(
                        "公开原件"
                    )

                    self.page.goto(self.root + "/#" + route + "/1")
                    lines = self.page.locator(".code-view .line code")
                    expect(lines).to_have_count(
                        4 + definitions.count("\n") + raw_heading.count("\n")
                    )
                    expect(lines.last).to_have_text("末行")
                    if not selected:
                        restricted = next(
                            i for i, line in enumerate(raw_heading.splitlines())
                            if "核销限额八万" in line
                        )
                        expect(lines.nth(restricted)).not_to_contain_text("核销限额八万")
                        expect(lines.nth(restricted)).to_contain_text(test_atlas.atlas.OUTSIDE)

    def test_responsive_layout_centering_and_navigation(self):
        page = self.page
        for width in (1440, 1061, 940, 806, 751, 720, 590, 390, 360, 320):
            page.set_viewport_size({"width": width, "height": 934})
            for route, title in (("overview", "业务地图"), ("tasks", "任务中心"), ("req/R17", "保存")):
                self.view(route, title)
                metrics = page.evaluate("""() => {
                    const head = document.querySelector('.heading')
                    const grid = head.nextElementSibling
                    const controls = innerWidth <= 590 ? 'h1,.views a' : 'h1,select,.views a'
                    const center = [...head.querySelectorAll(controls)].map(el=>{
                        const box = el.getBoundingClientRect()
                        return box.y + box.height / 2
                    })
                    return {width: document.documentElement.scrollWidth,
                            gap: grid.getBoundingClientRect().top - head.getBoundingClientRect().bottom,
                            offset: Math.max(...center) - Math.min(...center)}
                }""")
                with self.subTest(width=width, route=route):
                    self.assertLessEqual(metrics["width"], width)
                    self.assertGreaterEqual(metrics["gap"], 16)
                    if route == "tasks":
                        self.assertLessEqual(metrics["offset"], 1.1)
                if width == 806 and route == "tasks":
                    print(json.dumps({"center": metrics, "viewport": [width, 934]}))
                    tabs = page.locator(".tabs").bounding_box()
                    self.assertGreaterEqual(page.locator(".worktable").bounding_box()["y"]
                                            - tabs["y"] - tabs["height"], 16)
                    row = page.locator('.workrow:has(a[href="#task/T08"])')
                    audit = row.locator(".audit-brief")
                    expect(audit).to_contain_text("暂停")
                    expect(audit).to_have_attribute("title", re.compile("状态机 待审核.*前后端逻辑闭环 待审核"))
                    self.assertLess(audit.bounding_box()["height"], 27)
                    identity = row.locator("a").first
                    self.assertLess(abs(identity.locator("small").bounding_box()["y"]
                                        - identity.locator("b").bounding_box()["y"]), 6)
                if width == 806 and route == "overview":
                    self.assertEqual(page.locator(".failures").bounding_box()["y"],
                                     page.locator(".recent").bounding_box()["y"])
                if (width, route) in ((806, "tasks"), (390, "overview"), (1440, "overview"),
                                      (806, "req/R17"), (806, "overview")):
                    self.capture(f"{route.split('/')[0]}-{width}")
        page.locator(".tooltip").focus()
        expect(page.get_by_role("tooltip")).to_contain_text("独立审核")
        expect(page.get_by_role("tooltip")).to_be_visible()
        page.evaluate("window.scrollTo(0,600)")
        self.assertEqual(page.locator("#top").bounding_box()["y"], 0)

    def test_flow_shows_only_matching_clauses_or_requirements_with_clauses(self):
        sample = self.fixture
        for key in ("single", "choice", "empty", "missing"):
            sample.guide["features"].append(dict(id=key, title="保存申请"))
            sample.guide["flows"].append(dict(id=key, title="保存申请", feature=key,
                                              steps=[dict(title="确认", actor="店长")]))
        sample.guide["requirements"].extend([
            dict(id="R18", title="核对结果", features=["single", "save"], clauses=[
                dict(id="one", title="重新打开申请", feature="single"),
                dict(id="other", title="尚未对应的条款")]),
            dict(id="R19", title="提交后留存", features=["empty", "choice"]),
            dict(id="R20", title="显示申请号", features=["choice"], clauses=[dict(id="c", title="显示号码")]),
        ])
        self.use_map(sample.root, sample.source, sample.guide)
        page = self.page
        for key, destinations, hint in (
            ("start", ["#clause/R17/c", "#clause/R17/history"], "查看条款"),
            ("single", ["#clause/R18/one"], "查看条款"),
            ("choice", ["#req/R20"], "打开关联需求"),
            ("empty", [], "尚未列出验收条款"),
            ("missing", [], "尚未关联需求"),
        ):
            with self.subTest(feature=key):
                self.view("flow/" + key, "保存" if key == "start" else "保存申请")
                expect(page.locator("main")).to_contain_text(hint)
                # The breadcrumb still returns to the feature. No clause shortcut should.
                self.assertEqual(page.locator("main a:not(.crumb a,.tabs a,.node)").evaluate_all(
                    "links => links.map(a => a.hash)"), destinations)
        self.view("flow/start/state", "保存")
        page.locator('.board a[href="#clause/R17/c"]').click()
        expect(page.locator(".title h1")).to_have_text("刷新列表")
        page.get_by_role("button", name="返回").click()
        expect(page.locator(".tabs [aria-current]")).to_have_text("状态变化")
        expect(page.locator('.board a[href="#clause/R17/c"]')).to_be_focused()

    def test_repair_progress_links_only_open_selected_originals(self):
        case = self.fixture.project_case()
        case.finish_consecutive_repair()
        scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html", plan="plan.md",
                     cases="cases.md", code="T1.py", extra="extra.py", second="third.json", finding="evidence.log")
        self.fixture.proofs(case, scope)
        before = case.snapshot()
        self.use_map(case.root.resolve(), scope, {})
        self.view("task/T1", "撤回接口")
        panel = self.page.locator("section.panel").filter(
            has=self.page.get_by_role("heading", name="修复接手", exact=True))
        expect(panel).to_contain_text("接手单 third")
        expect(panel).to_contain_text("未核实")
        link = panel.get_by_role("link", name=re.compile("修复进展原件"))
        expect(link).to_have_count(1)
        link.click()
        self.assertIn("#" + self.file_route("second/third.json") + "/", self.page.url)
        reverse = self.page.locator('aside a[href="#task/T1"]')
        expect(reverse).to_have_count(1)
        reverse.click()
        issue = self.page.locator("section.panel").filter(
            has=self.page.get_by_role("heading", name="缺陷记录", exact=True))
        issue.get_by_role("link", name=re.compile("evidence.log")).first.click()
        expect(self.page.locator(".code-view")).to_be_visible()
        expect(reverse).to_have_count(1)
        self.assertEqual(case.snapshot(), before)

        scope["first"] = "second.json"
        case.file("second.json", '{"task": "T_OTHER"}')
        case.file("evidence.log", "其他任务的证据")
        self.use_map(case.root.resolve(), scope, {})
        self.view("task/T1", "撤回接口")
        expect(panel).to_contain_text("原件已变")
        expect(link).to_have_count(1)
        expect(panel.get_by_role("link", name=re.compile("second.json"))).to_have_count(0)
        expect(issue.get_by_role("link", name=re.compile("evidence.log"))).to_have_count(0)
        for key in ("first/second.json", "finding/evidence.log"):
            self.view(self.file_route(key) + "/0", key.split("/")[1])
            expect(reverse).to_have_count(0)

    def test_project_roles_blocker_actions_and_exact_card(self):
        self.project_sample()
        page = self.page
        self.assertEqual(self.model.data["progress"], dict(done=1, total=3, history=0))
        self.assertEqual(self.model.data["riskLinks"], [[dict(kind="task", id="T2")]])
        derived = {"riskLinks", "requirementProgress", "taskReferences", "snapshot"}
        original = {k: v for k, v in self.model.data.items() if k not in derived}
        self.assertEqual(self.model.data["requirementProgress"], {"R17": "已交付待归档", "R18": "进行中"})
        self.assertEqual(self.model.version, test_atlas.atlas_sources.digest(
            dict(guide=self.model.guide, files=self.model.selected.fingerprint, facts=original)))
        self.view("overview", "业务地图")
        roles = ["店长", "审核人", "申请人", "本人"]
        expect(page.locator(".role-index")).to_have_text("、".join(roles))
        self.assertIn("参与角色  " + "、".join(roles), test_atlas.atlas_facts.brief(self.model.data).splitlines())
        expect(page.locator(".next-actions")).to_contain_text(
            re.compile("待本人决定.*暂无记录.*待独立审核.*R18.*可选下一步.*T1.*归档范围", re.S))
        self.capture("project-806")
        page.locator(".role-index").click()
        expect(page.locator(".roles dt")).to_have_text(roles)
        expect(page.locator(".roles>div").nth(1)).to_contain_text("具体分工待核实")
        expect(page.locator(".roles>div").nth(1).locator("a")).to_have_count(0)
        page.locator('.risks a[href="#risk/0"]').click()
        expect(page.locator(".title h1")).to_have_text("待核对事项 1")
        self.capture("risk-806")
        for route in ("req/R18", "task/T2", "review/R18/state", "review/R18/logic"):
            expect(page.locator(f'main a[href="#{route}"]')).to_have_count(1)
        expect(page.locator('main a[href="#task/T1"], main a[href^="#sources/"]')).to_have_count(0)
        page.locator('a[href="#review/R18/logic"]').click()
        expect(page.locator(".heading")).to_contain_text("待审核")
        page.keyboard.press("Control+k")
        page.locator("#query").fill("R18")
        expect(page.locator("#matches a").first).to_have_attribute("href", "#req/R18")
        page.keyboard.press("Enter")
        expect(page.locator(".title h1")).to_have_text("总部审核")
        expect(page.locator('a[href="#task/T2"]')).to_be_visible()
        page.locator('a[href="#clause/R18/1"]').click()
        expect(page.locator('a.item[href="#req/R18"]')).to_contain_text("本条款未单独关联任务")
        page.keyboard.press("Control+k")
        page.locator("#query").fill("r18")
        page.keyboard.press("Enter")
        expect(page.locator(".title h1")).to_have_text("总部审核")
        self.view(self.file_route("product/spec.md"), "spec.md")
        expect(page.locator('aside a[href="#req/R17"]')).to_contain_text("需求 · R17")
        expect(page.locator('aside a[href="#clause/R17/1"]')).to_contain_text("验收条款 · R17")
        for path in ("task/T1", "task/T1/context/1"):
            self.view(path, "撤回接口")
            expect(page.locator(".proof").first).to_contain_text("C1")
            expect(page.locator("main")).not_to_contain_text(re.compile("暂无结果|没有关联结果"))

    def test_flow_without_clause_mapping_and_role_guidance_by_progress(self):
        self.project_sample()
        page = self.page
        for width in (1440, 806, 390, 320):
            page.set_viewport_size({"width": width, "height": 844})
            self.view("flow/flow", "提交申请")
            expect(page.locator(".board")).to_contain_text("打开关联需求")
            expect(page.locator('main a[href^="#clause/"]')).to_have_count(0)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            self.assertGreaterEqual(page.locator(".heading").evaluate(
                "h => h.nextElementSibling.getBoundingClientRect().top - h.getBoundingClientRect().bottom"), 16)
            for rid in ("R17", "R18"):
                expect(page.locator(f'.board a[href="#req/{rid}"]')).to_be_in_viewport()
        page.locator('.board a[href="#req/R17"]').click()
        expect(page.locator(".title")).to_contain_text("已交付待归档")
        expect(page.locator('a[href="#clause/R17/1"]')).to_be_visible()
        expect(page.locator("section").first).to_contain_text("可以继续迭代，或选择归档范围")
        expect(page.locator("section").first).not_to_contain_text(re.compile("执行前|开工前"))
        page.go_back()
        page.locator('.board a[href="#req/R18"]').click()
        expect(page.locator(".title h1")).to_have_text("总部审核")
        expect(page.locator('a[href="#clause/R18/1"]')).to_be_visible()
        expect(page.locator("section").first).to_contain_text("产品经理")
        for key in ("state", "logic"):
            page.locator(f'a[href="#review/R18/{key}"]').click()
            expect(page.locator("section").first).to_contain_text(re.compile("产品经理.*独立需求审核员"))
            page.get_by_role("button", name="返回").click()
        page.locator('a[href="#task/T2"]').click()
        expect(page.locator("section").first).to_contain_text("产品经理")
        self.view("task/T3", "修正文案")
        expect(page.locator("section").first).to_contain_text("产品经理先补充目标和验收条件")

    def check_stage_filters(self):
        page = self.page
        tabs = page.locator(".tabs").bounding_box()
        self.assertGreaterEqual(page.locator(".worktable").bounding_box()["y"] - tabs["y"] - tabs["height"], 16)
        self.assertTrue(page.locator(".tabs").evaluate("""nav => {
            const bounds = nav.getBoundingClientRect()
            return nav.scrollWidth <= nav.clientWidth && [...nav.children].every(link => {
                const box = link.getBoundingClientRect()
                const count = link.querySelector('small').getBoundingClientRect()
                return box.left >= bounds.left && box.right <= bounds.right && box.bottom <= bounds.bottom
                    && box.bottom <= innerHeight && count.right <= box.right && count.left >= box.left
                    && link.contains(document.elementFromPoint(count.x + count.width/2, count.y + count.height/2))
            })
        }"""))

    def test_wrapped_task_stages_keep_long_counts_visible(self):
        page = self.page
        # Simulate a large task list without changing the underlying files.
        stages = ("history", "pending", "active", "blocked", "delivered", "archived", "deferred")
        tasks = [dict(self.model.data["tasks"][-1], id=f"X{i}", requirements=[], status=stages[i % len(stages)])
                 for i in range(1001)]
        page.route("**/api/atlas", lambda route: route.fulfill(json=dict(self.model.data, tasks=tasks)))
        for width in (320, 390, 806):
            with self.subTest(width=width):
                page.set_viewport_size({"width": width, "height": 640})
                self.view("tasks?stage=active", "任务中心")
                expect(page.locator(".tabs small")).to_have_text(["1001", "572", "286"] + ["143"] * 7 + ["1001"])
                self.capture(f"task-stages-{width}")
                self.check_stage_filters()
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                self.assertEqual(page.evaluate("scrollY"), 0)

    def test_mobile_deep_links_and_both_version_returns(self):
        self.project_sample()
        page = self.page
        page.set_viewport_size({"width": 390, "height": 844})
        for key, label, task in (("pending", "未开始", "T3"), ("delivered", "已交付", "T1")):
            self.view("progress", "项目进展")
            page.locator(f'.task-counts a[href="#tasks?stage={key}"]').click()
            expect(page.locator(".tabs [aria-current]")).to_contain_text(label)
            expect(page.locator(".tabs [aria-current] small")).to_have_text("1")
            expect(page.locator(".workrow")).to_have_count(1)
            expect(page.locator(f'.workrow a[href="#task/{task}"]').first).to_be_visible()
        self.capture("task-stages-before-selection-390")
        self.check_stage_filters()
        page.get_by_role("link", name=re.compile("^独立任务")).click()
        for back in (False, True):
            if back:
                page.locator('.workrow a[href="#task/T3"]').first.click()
                page.get_by_role("button", name="返回").click()
            active = page.locator(".tabs [aria-current]")
            expect(active).to_contain_text("独立任务")
            self.assertTrue(active.evaluate("""a => {
                const tab = a.getBoundingClientRect(), nav = a.parentElement.getBoundingClientRect()
                return tab.x >= nav.x - 1 && tab.right <= nav.right + 1
            }"""))
        self.capture("independent-return-390")
        for height, route, title in ((928, "review/R18/logic", "前后端逻辑闭环"),
                                     (900, "req/R18", "总部审核"), (900, "req/R17", "审核前撤回")):
            with self.subTest(height=height, route=route):
                page.set_viewport_size({"width": 1440, "height": height})
                self.view(route, title)
                page.evaluate("scrollTo(0, document.body.scrollHeight)")
                edge = page.locator("#top").bounding_box()["height"]
                self.assertGreaterEqual(page.locator(".title").bounding_box()["y"], edge + 16)
                back = page.get_by_role("button", name="返回")
                page.keyboard.press("Tab")
                expect(back).to_be_focused()
                self.assertGreaterEqual(back.bounding_box()["y"], edge)
        page.locator("details summary").first.click()
        page.evaluate("scrollTo(0, document.body.scrollHeight)")
        before = page.evaluate("scrollY")
        self.assertGreater(before, 0)
        version = page.get_by_role("link", name="查看本版")
        for browser_back in (True, False):
            version.click()
            expect(page.get_by_role("heading", name="本版依据")).to_be_visible()
            if browser_back:
                page.go_back()
            else:
                page.get_by_role("button", name="返回").click()
            expect(version).to_be_in_viewport()
            expect(page.locator("details[open]")).to_have_count(1)
            self.assertAlmostEqual(page.evaluate("scrollY"), before, delta=1)
            self.assertGreater(version.bounding_box()["y"], page.locator("#top").bounding_box()["height"] + 16)
        self.capture("draft-return-1440")

    def test_ongoing_requirement_links_to_a_filtered_list_and_back(self):
        from test_lifecycle import DUAL
        case, scope = self.fixture.lifecycle_case()
        case.stage("archive-requirement", DUAL)
        case.approved("archive", "R17", "requirement", "--revision", 1)
        case.register("R18")
        case.add("T2", "R18")
        title = "总部审核前跨多家门店撤回申请并回读核对状态"
        case.cmd("draft", "T2", "--revision", 0, data={**case.target, "title": title})
        case.stage("requirements", DUAL, "T2")
        case.plan_round("T2")
        case.stage("develop", case.code("T2"), "T2")
        scope["code2"] = "T2.py"
        before = case.snapshot()
        self.addCleanup(lambda: self.assertEqual(before, case.snapshot()))
        self.use_map(case.root, scope, {})
        self.assertTrue(all(r["state"] == r["logic"] == "pass" for r in self.model.data["requirements"]))
        chat = test_atlas.atlas_facts.brief(self.model.data).splitlines()
        self.assertIn("进行中需求  1 项　R18 · " + title, chat)
        page = self.page
        for width in (320, 390, 806, 1440):
            page.set_viewport_size({"width": width, "height": 844})
            self.view("overview", "业务地图")
            summary = page.locator(".ongoing")
            expect(summary).to_contain_text("进行中需求")
            expect(summary.locator('a[href="#req/R18"]')).to_contain_text("R18 · " + title)
            expect(summary).not_to_contain_text("R17")
            listing = summary.locator('a[href="#requirements?stage=active"]')
            expect(listing).to_contain_text("1 项")
            expect(listing).to_be_in_viewport()
            self.assertLessEqual(listing.bounding_box()["x"] + listing.bounding_box()["width"], width)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            self.capture(f"ongoing-{width}")
            listing.click()
            expect(page.locator(".tabs [aria-current]")).to_contain_text("进行中")
            expect(page.locator(".req-row")).to_have_count(1)
            expect(page.locator(".req-row")).to_contain_text("总部审核")
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            gap, dy = page.evaluate("""() => {
                const head = document.querySelector('.heading')
                const center = el => el.getBoundingClientRect().y + el.getBoundingClientRect().height / 2
                return [head.nextElementSibling.getBoundingClientRect().y - head.getBoundingClientRect().bottom,
                        Math.abs(center(head.querySelector('h1')) - center(head.querySelector('select')))]
            }""")
            self.assertGreaterEqual(gap, 16)
            self.assertLessEqual(dy, 1)
            self.capture(f"ongoing-list-{width}")
            page.get_by_label("按审核结论筛选").select_option("pass")
            expect(page.locator(".req-row")).to_have_count(1)
            page.locator('.req-row a[href="#req/R18"]').click()
            expect(page.locator(".title")).to_contain_text("进行中")
            expect(page.locator("section").first).to_contain_text("各项进度和下一步")
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            self.assertTrue(page.locator(".req-state .badge").evaluate_all(
                "badges => badges.every(b => b.getBoundingClientRect().height <= 27)"))
            page.get_by_role("button", name="返回").click()
            expect(page.locator(".tabs [aria-current]")).to_contain_text("进行中")
            expect(page.get_by_label("按审核结论筛选")).to_have_value("pass")
            page.get_by_role("link", name=re.compile("^全部需求")).click()
            expect(page.locator(".req-row")).to_have_count(2)
            expect(page.locator('.req-row:has(a[href="#req/R17"])')).to_contain_text("整项已归档")
        page.locator('.req-row a[href="#req/R17"]').click()
        expect(page.locator("section").first).to_contain_text("整项已归档")
        expect(page.locator("section").first).not_to_contain_text(re.compile("执行前|开工前|选择归档范围"))

    def test_matching_card_respects_exact_identifier_case(self):
        sample = self.fixture
        sample.guide["requirements"].extend([dict(id="R18", title="总部审核"), dict(id="r18", title="门店审核")])
        sample.guide["features"].extend([dict(id="Save", title="另存申请"), dict(id="t01", title="查提交记录")])
        self.use_map(sample.root, sample.source, sample.guide)
        self.view("overview", "业务地图")
        page = self.page
        for query, route, title in (("r18", "req/r18", "门店审核"), ("R18", "req/R18", "总部审核"),
                                    ("Save", "feature/Save", "另存申请"), ("t01", "feature/t01", "查提交记录"),
                                    ("T01", "task/T01", "核对提交结果 01"), ("r17", "req/R17", "保存")):
            page.keyboard.press("Control+k")
            page.locator("#query").fill(query)
            expect(page.locator("#matches a").first).to_have_attribute("href", "#" + route)
            page.keyboard.press("Enter")
            expect(page.locator(".title h1")).to_have_text(title)

    def test_all_is_a_valid_requirement_and_feature_filter(self):
        sample = self.fixture
        sample.guide["features"].append(dict(id="all", title="归集申请"))
        original = sample.guide["requirements"][0]["clauses"]
        original[-1]["tasks"] = original[-1]["tasks"][:-2]
        original.append(dict(id="a", title="归集", feature="all", tasks=["T26"]))
        sample.guide["requirements"].append(dict(id="all", title="汇总", clauses=[
            dict(id="b", title="核对汇总", feature="all", tasks=["T27"]),
            dict(id="c", title="保存汇总", feature="save", tasks=["T28"])]))
        self.use_map(sample.root, sample.source, sample.guide)
        page = self.page
        self.view("tasks", "任务中心")
        self.assertEqual(self.model.data["requirementProgress"], {"R17": "历史记录", "all": "历史记录"})
        expect(page.locator(".title h1")).to_have_text("任务中心")
        req, feature = page.get_by_label("筛选需求"), page.get_by_label("筛选功能")
        rows = page.locator(".workrow>a:first-child small")
        expect(rows).to_have_count(28)
        feature.select_option("all")
        expect(rows).to_have_text(["T27", "T26"])
        req.select_option("all")
        expect(rows).to_have_text(["T27"])
        page.get_by_role("link", name=re.compile("^历史记录")).click()
        expect(page.locator(".tabs [aria-current]")).to_contain_text("历史记录")
        page.locator('.workrow a[href="#task/T27"]').first.click()
        page.get_by_role("button", name="返回").click()
        expect(req).to_have_value("all")
        expect(feature).to_have_value("all")
        expect(rows).to_have_text(["T27"])
        feature.select_option(label="全部功能")
        expect(rows).to_have_text(["T28", "T27"])
        req.select_option(label="全部需求")
        expect(rows).to_have_count(28)
        self.assertEqual(urlsplit(page.url).fragment, "tasks?stage=history")

    def test_visibility_restores_latest_disclosure_only_after_snapshot_check(self):
        self.project_sample()
        page = self.page
        page.set_viewport_size({"width": 390, "height": 700})
        self.view("req/R17", "审核前撤回")
        page.locator("[data-pin]").click()
        page.locator("details summary").first.click()
        page.evaluate("scrollTo(0, document.body.scrollHeight)")
        before = page.evaluate("scrollY")
        self.assertGreater(before, 0)
        self.hidden(True)
        expect(page.locator("main")).to_be_empty()
        expect(page.locator("#top")).to_be_empty()
        self.hidden(False)
        expect(page.locator("details[open]")).to_have_count(1)
        expect(page.locator("[data-pin]")).to_have_attribute("aria-pressed", "true")
        self.assertAlmostEqual(page.evaluate("scrollY"), before, delta=1)
        page.locator("details summary").first.click()
        self.hidden(True)
        self.hidden(False)
        expect(page.locator("details:not([open])")).to_have_count(1)
        for response in (dict(status=403), dict(json={"snapshot": "changed"})):
            page.locator("details summary").first.click()
            self.hidden(True)
            page.route("**/api/atlas", lambda route: route.fulfill(**response), times=1)
            self.hidden(False)
            expect(page.locator("main")).to_contain_text("资料已暂停显示")
            expect(page.locator("body")).not_to_contain_text("审核前撤回")
            expect(page.locator("#top")).to_be_empty()
            page.locator("[data-retry]").click()
            expect(page.locator("details:not([open])")).to_have_count(1)
            expect(page.locator("[data-pin]")).to_have_attribute("aria-pressed", "false")
        self.assertEqual(page.evaluate("[localStorage.length,sessionStorage.length]"), [0, 0])

    def test_source_line_jump_keeps_back_title_and_target_visible(self):
        sample = self.fixture
        sample.file("server/withdraw.ts", "\n".join(f"// 处理撤回申请 {i}" for i in range(1, 201)))
        sample.file("server/short.ts", "\n".join(f"// 核对申请 {i}" for i in range(1, 9)))
        sample.guide["flows"][0]["steps"].extend([
            dict(actor="店长", title="申请撤回"),
            dict(actor="服务端", title="处理撤回", source="api/withdraw.ts#L115"),
        ])
        self.before = sample.snapshot()
        self.use_map(sample.root, sample.source, sample.guide)
        page = self.page
        route = self.file_route("api/withdraw.ts")
        for width, height, line in ((1440, 900, 115), (806, 934, 115), (390, 844, 115),
                                    (667, 320, 115), (390, 400, 200), (390, 400, 8)):
            with self.subTest(width=width, height=height, line=line):
                page.set_viewport_size({"width": width, "height": height})
                if line == 115:
                    self.view("overview", "业务地图")
                    page.locator(".steps .node").nth(3).click()
                    entry = page.locator(f'.ref a[href="#{route}/115"]')
                    entry.click()
                elif line == 8:
                    self.view(self.file_route("api/short.ts") + "/8", "short.ts")
                else:
                    self.view(f"{route}/{line}", "withdraw.ts")
                expect(page.locator("#target a")).to_have_text(str(line))
                self.capture(f"line-{line}-{width}x{height}")
                metrics = page.evaluate("""() => {
                    const rect = selector => document.querySelector(selector).getBoundingClientRect()
                    const back = document.querySelector('[data-back]')
                    const button = back.getBoundingClientRect()
                    const code = document.querySelector('.code-view')
                    const target = rect('#target a')
                    return {edge: rect('#top').bottom, back: button.y, title: rect('.title').y,
                            hit: [.15, .5, .85].every(x => back.contains(document.elementFromPoint(
                                button.left + button.width * x, button.y + button.height / 2))),
                            gap: rect('.read-file').top - rect('.heading').bottom,
                            visible: target.top >= rect('.code-view').top && target.bottom <= innerHeight
                                && target.bottom <= rect('.code-view').top + code.clientTop + code.clientHeight + 1,
                            inner: code.scrollTop, outer: scrollY}
                }""")
                print(json.dumps({"viewport": [width, height], "line": line, **metrics}))
                self.assertGreaterEqual(metrics["back"], metrics["edge"] + 16)
                self.assertGreaterEqual(metrics["title"], metrics["edge"] + 16)
                self.assertGreaterEqual(metrics["gap"], 16)
                self.assertTrue(metrics["hit"] and metrics["visible"])
                self.assertGreater(metrics["inner"], 0)
                self.assertEqual(metrics["outer"], 0)
                if line == 115:
                    page.keyboard.press("Tab")
                    expect(page.locator("[data-back]")).to_be_focused()
                    page.keyboard.press("Enter")
                    expect(entry).to_be_focused()
                else:
                    code = page.locator(".code-view")
                    code.evaluate("el => { el.scrollTop -= 40; window.scrollTo(0, 52) }")
                    before = code.evaluate("el => [el.scrollTop, scrollY]")
                    self.assertLess(before[0], metrics["inner"])
                    self.hidden(True)
                    self.hidden(False)
                    self.assertEqual(code.evaluate("el => [el.scrollTop, scrollY]"), before)

    def test_source_position_after_visibility_and_detail_return(self):
        page = self.page
        route = self.long_source()
        code = page.locator(".code-view")
        related = page.locator('aside a[href="#feature/save"]')
        def position():
            return code.evaluate("el => [el.scrollLeft, el.scrollTop, scrollY]")
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 700})
            for line in ("", "/70"):
                with self.subTest(width=width, line=line):
                    page.goto(self.root + ("/#feature/save" if line else "/#sources/client"))
                    page.locator(f'main a[href="#{route}{line}"]').first.click()
                    expect(code).to_be_visible()
                    if line:
                        expect(page.locator("#target")).to_be_in_viewport()
                        self.assertGreater(position()[1], 0)
                        self.assertGreaterEqual(page.locator(".title").bounding_box()["y"]
                                                - page.locator("#top").bounding_box()["height"], 16)
                    else:
                        self.assertEqual(position()[:2], [0, 0])
                    code.focus()
                    code.evaluate("""el => {
                        el.scrollLeft = 328
                        el.scrollTop = el.children[149].offsetTop - el.firstChild.offsetTop
                        window.scrollTo(0, 35)
                    }""")
                    before = position()
                    self.assertGreater(before[0], 300)
                    self.assertGreater(before[1], 3000)
                    self.assertGreater(before[2], 0)
                    self.hidden(True)
                    expect(page.locator("main")).to_be_empty()
                    self.hidden(False)
                    self.assertEqual(position(), before)
                    expect(code).to_be_focused()
                    page.go_back()
                    expect(page.locator(f'main a[href="#{route}{line}"]').first).to_be_focused()
                    page.go_forward()
                    expect(code).to_be_focused()
                    self.assertEqual(position(), before)
                    related.focus()
                    before = position()
                    page.keyboard.press("Enter")
                    expect(page.locator(".title h1")).to_have_text("保存申请")
                    page.go_back()
                    expect(related).to_be_focused()
                    self.assertEqual(position(), before)

    def test_tall_image_and_diagrams_restore_after_loading(self):
        self.tall_files()
        page = self.page
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 700})
            for name in ("tall.png", "tall.md"):
                with self.subTest(width=width, name=name):
                    route = self.file_route("product/" + name)
                    link = page.locator(f'main a[href="#{route}"]')
                    def position():
                        if name == "tall.png":
                            expect(page.locator(".attachment")).to_have_js_property("naturalHeight", 6200)
                        else:
                            expect(page.locator(".graph svg")).to_have_count(4)
                        return page.evaluate("scrollY")
                    page.goto(self.root + "/#sources/product")
                    link.click()
                    self.assertEqual(position(), 0)
                    page.evaluate("scrollTo(0, document.documentElement.scrollHeight - 800)")
                    before = position()
                    self.assertGreater(before, 1800)
                    self.hidden(True)
                    expect(page.locator("main")).to_be_empty()
                    self.hidden(False)
                    self.assertAlmostEqual(position(), before, delta=1)
                    page.go_back()
                    expect(link).to_be_focused()
                    page.go_forward()
                    self.assertAlmostEqual(position(), before, delta=1)
                    for back in (page.go_back, page.locator("[data-back]").click):
                        source = page.locator('.crumb a[href="#sources/product"]')
                        source.evaluate("a => a.focus({preventScroll: true})")
                        page.keyboard.press("Enter")
                        expect(link).to_be_visible()
                        back()
                        self.assertAlmostEqual(position(), before, delta=1)
                        expect(source).to_be_focused()

    def test_late_image_does_not_move_another_view_or_override_user_scroll(self):
        png = self.tall_files()
        page = self.page
        route = self.file_route("product/tall.png")
        image = page.locator(".attachment")
        # Only delay the image load, after the reader has verified and fetched the file.
        delayed = []
        page.route("**/delayed.png?*", lambda pending: delayed.append(pending))
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 700})
            self.view(route, "tall.png")
            expect(image).to_have_js_property("naturalHeight", 6200)
            page.evaluate("""() => {
                window.originalBlobUrl = URL.createObjectURL
                URL.createObjectURL = () => '/delayed.png?' + crypto.randomUUID()
            }""")
            for action in ("scroll", "navigate", "revoke"):
                with self.subTest(width=width, action=action):
                    page.evaluate("scrollTo(0, 2400)")
                    self.hidden(True)
                    with page.expect_request("**/delayed.png?*"):
                        self.hidden(False)
                    expect(image).to_be_attached()
                    self.assertEqual(image.evaluate("img => img.naturalHeight"), 0)
                    self.assertEqual(page.evaluate("scrollY"), 2400)
                    image.evaluate("img => { window.imageSettled = img.decode().catch(() => {}) }")
                    if action == "navigate":
                        page.locator('#top a[href="#tasks"]').evaluate("a => a.focus({preventScroll: true})")
                        page.keyboard.press("Enter")
                        expect(page.locator(".workrow")).to_have_count(28)
                    elif action == "revoke":
                        page.route("**/api/atlas/check?*", lambda r: r.fulfill(status=403), times=1)
                        page.keyboard.press("Control+k")
                        expect(page.locator("main")).to_contain_text("资料已暂停显示")
                    page.evaluate("scrollTo(0, 182)")
                    expected = page.evaluate("scrollY")
                    self.assertEqual(len(delayed), 1)
                    delayed.pop().fulfill(content_type="image/png", body=png)
                    page.evaluate("window.imageSettled")
                    if action == "scroll":
                        expect(image).to_have_js_property("naturalHeight", 6200)
                        self.assertEqual(expected, 182)
                    else:
                        expect(image).to_have_count(0)
                    self.assertEqual(page.evaluate("scrollY"), expected)
                    if action == "navigate":
                        with page.expect_request("**/delayed.png?*"):
                            page.go_back()
                        expect(image).to_be_attached()
                        self.assertEqual(page.evaluate("scrollY"), 2400)
                        delayed.pop().fulfill(content_type="image/png", body=png)
                        expect(image).to_have_js_property("naturalHeight", 6200)
                        self.assertEqual(page.evaluate("scrollY"), 2400)
                    elif action == "revoke":
                        expect(page.locator("body")).not_to_contain_text("tall.png")
                        page.evaluate("() => { URL.createObjectURL = window.originalBlobUrl }")
                        page.locator("[data-retry]").click()
                        expect(image).to_have_js_property("naturalHeight", 6200)
                        self.assertEqual(page.evaluate("scrollY"), 0)

    def test_native_history_restores_each_visit_and_last_focus(self):
        self.project_sample()
        page = self.page
        row = page.locator('.req-row a[href="#req/R17"]')
        summary = page.locator("details summary").first
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 700})
            self.view("requirements", "需求中心")
            row.click()
            summary.click()
            bottom = page.evaluate("() => {scrollTo(0, document.body.scrollHeight); return scrollY}")
            self.assertGreater(bottom, 0)
            page.go_back()
            expect(row).to_be_visible()
            page.go_forward()
            expect(page.locator("details[open]")).to_have_count(1)
            expect(summary).to_be_focused()
            self.assertAlmostEqual(page.evaluate("scrollY"), bottom, delta=1)
            listing = page.locator('#top a[href="#requirements"]')
            listing.evaluate("a => a.focus({preventScroll: true})")
            page.keyboard.press("Enter")
            row.click()
            expect(page.locator("details:not([open])")).to_have_count(1)
            summary.focus()
            page.evaluate("scrollTo(0, 32)")
            for _ in range(2):
                page.go_back()
                expect(row).to_be_focused()
                page.go_back()
                expect(page.locator("details[open]")).to_have_count(1)
                expect(listing).to_be_focused()
                self.assertAlmostEqual(page.evaluate("scrollY"), bottom, delta=1)
                page.go_forward()
                expect(row).to_be_focused()
                page.go_forward()
                expect(page.locator("details:not([open])")).to_have_count(1)
                expect(summary).to_be_focused()
                self.assertAlmostEqual(page.evaluate("scrollY"), 32, delta=1)
            # A traversal between two visits to the same URL has no hashchange.
            page.evaluate("history.go(-2)")
            expect(page.locator("details[open]")).to_have_count(1)
            expect(listing).to_be_focused()
            self.assertAlmostEqual(page.evaluate("scrollY"), bottom, delta=1)
            page.evaluate("history.go(2)")
            expect(page.locator("details:not([open])")).to_have_count(1)
            expect(summary).to_be_focused()
            self.assertAlmostEqual(page.evaluate("scrollY"), 32, delta=1)
            summary.click()
            page.locator("[data-back]").click()
            expect(row).to_be_visible()
            page.go_forward()
            expect(page.locator("details[open]")).to_have_count(1)
            expect(page.locator("[data-back]")).to_be_focused()

    def test_revocation_discards_position_for_current_and_earlier_visits(self):
        page = self.page
        route = self.long_source()
        code = page.locator(".code-view")
        for response in (dict(status=403), dict(json={"snapshot": "changed"})):
            self.view(route, "trail.ts")
            code.evaluate("el => el.scrollTo(320, 3100)")
            page.locator('aside a[href="#feature/save"]').click()
            page.locator(f'main a[href="#{route}/70"]').first.click()
            expect(page.locator("#target")).to_be_in_viewport()
            code.focus()
            code.evaluate("el => el.scrollTo(330, 3200)")
            self.hidden(True)
            page.route("**/api/atlas", lambda r: r.fulfill(**response), times=1)
            self.hidden(False)
            expect(page.locator("main")).to_contain_text("资料已暂停显示")
            expect(page.locator("body")).not_to_contain_text("reading-position")
            expect(page.locator("#top")).to_be_empty()
            page.locator("[data-retry]").click()
            expect(page.locator("#target")).to_be_in_viewport()
            self.assertEqual(code.evaluate("el => el.scrollLeft"), 0)
            expect(code).not_to_be_focused()
            page.go_back()
            expect(page.locator(".title h1")).to_have_text("保存申请")
            page.go_back()
            expect(code).to_be_visible()
            self.assertEqual(code.evaluate("el => [el.scrollLeft,el.scrollTop]"), [0, 0])
            self.assertEqual(page.evaluate("[localStorage.length,sessionStorage.length]"), [0, 0])

    def test_risk_opens_only_its_explicit_line_and_back(self):
        sample = self.fixture
        sample.file("client/position.ts", "\n".join(f"// 核对申请 {i}" for i in range(1, 401)))
        note = dict(title="旧行 515 对应当前 320，仍需核对 R17", source="client/position.ts#L320")
        sample.guide["risks"] = ["请核对第 515 行", note, note,
                                 dict(title="不应显示的说明", source="other/avoid-me.md#L42")]
        self.before = sample.snapshot()
        self.use_map(sample.root, sample.source, sample.guide)
        page = self.page
        page.set_viewport_size({"width": 390, "height": 844})
        self.view("progress", "项目进展")
        issue = page.locator('.risks a[href="#risk/1"]')
        issue.click()
        expect(page.locator(".heading")).to_contain_text(note["title"])
        expect(page.locator('main a[href^="#clause/"], main a[href^="#req/"]')).to_have_count(0)
        entry = page.locator(".ref a")
        expect(entry).to_have_attribute("href", "#" + self.file_route("client/position.ts") + "/320")
        entry.click()
        expect(page.locator("#target")).to_contain_text("核对申请 320")
        page.locator("[data-back]").click()
        expect(entry).to_be_focused()
        page.locator("[data-back]").click()
        expect(issue).to_be_focused()
        page.locator('.risks a[href="#risk/2"]').click()
        expect(page.locator(".break")).to_contain_text("未选择这份资料")
        expect(page.locator("main")).not_to_contain_text("不应显示的说明")
        expect(page.locator('main a[href^="#file/"]')).to_have_count(0)

    def test_map_opens_first_unverified_clause_for_this_feature_only(self):
        sample = self.fixture
        roles = ["店长", "审核人", "申请人", "总部复核负责人", "区域运营", "服务端"]
        sample.guide["roles"] = roles
        sample.guide["features"].append(dict(id="other", title="其他操作"))
        sample.guide["flows"].append(dict(id="other", feature="other", title="其他操作", steps=[dict(title="取消")]))
        req = sample.guide["requirements"][0]
        req["features"].append("other")
        req["clauses"].insert(0, dict(id="free", title="尚未对应到功能"))
        req["clauses"].append(dict(id="more", title="核对保存结果", feature="save"))
        self.use_map(sample.root, sample.source, sample.guide)
        page = self.page
        entry = page.locator(".board .check-clause")
        for width in (1440, 390, 320):
            page.set_viewport_size({"width": width, "height": 844})
            self.view("overview/flow/start", "业务地图")
            expect(page.locator(".role-index")).to_have_text("角色分工 · 6 个角色")
            expect(page.locator(".route-name")).to_contain_text("未验证 2 条")
            expect(entry).to_have_text("查看首条未验证条款")
            expect(entry).to_have_attribute("href", "#clause/R17/history")
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            entry.evaluate("a => a.scrollIntoView({block:'center'})")
            before = page.evaluate("scrollY")
            entry.click()
            expect(page.locator(".title h1")).to_have_text("核对历史进度")
            expect(page.locator(".heading")).to_contain_text("未验证")
            page.locator("[data-back]").click()
            expect(entry).to_be_focused()
            self.assertEqual(page.evaluate("scrollY"), before)
        page.locator(".role-index").click()
        expect(page.locator(".roles dt")).to_have_text(roles)
        self.view("overview/state/start", "业务地图")
        expect(entry).to_have_attribute("href", "#clause/R17/history")
        self.view("overview/flow/other", "业务地图")
        expect(page.locator(".route-name")).to_contain_text("尚未实测")
        expect(entry).to_have_count(0)

    def test_equal_risk_titles_keep_all_tasks_and_source_gaps_stay_scoped(self):
        self.project_sample(duplicate=True)
        page = self.page
        self.assertEqual(len(self.model.data["risks"]), 1)
        self.view("risk/0", "待核对事项 1")
        for route in ("req/R18", "task/T2", "task/T4", "review/R18/state", "review/R18/logic"):
            expect(page.locator(f'main a[href="#{route}"]')).to_have_count(1)
        self.use_map(self.fixture.root, {"client": "client"}, {"risks": ["请核对 R18 和 T2"]})
        self.view("risk/0", "待核对事项 1")
        expect(page.locator("main")).to_contain_text("未指定关联对象")
        expect(page.locator('main a[href^="#task/"], main a[href^="#req/"]')).to_have_count(0)
        self.view("risk/1", "待核对事项 2")
        expect(page.locator("main")).to_contain_text("补充需求原文")
        self.view("risk/2", "待核对事项 3")
        expect(page.locator("main")).to_contain_text("补充对应接口")
        expect(page.locator('main a[href="#sources/client"]')).to_have_count(0)

        # Two modules share a hidden record. Only count it once in the registry.
        sample = self.fixture
        hidden = [f"F{i}" for i in range(17)]
        hidden[10] = "F" + "9" * 149
        visible = [f"A{i}" for i in range(7)]
        private = "other/avoid-me.md"
        missing = [dict(id=k, title="未选入的内容", detail="未选入的说明", role="未选入的角色", source=private)
                   for k in hidden]
        missing[0]["versions"] = [dict(version=1, title="旧版申请", detail="历史说明", source="product/spec.md"),
                                  dict(version=2, title="未选入的内容", detail="未选入的说明", source=private)]
        missing[1].update(title=private, source="product/spec.md", detail="可见的说明", role="已有角色")
        missing[10].update(title=private, source="product/spec.md", detail=private,
                           role=private, environment=private, baseline=private)
        sample.guide["features"].extend(missing)
        sample.guide["features"].extend(dict(id=k, title="核对申请 " + k) for k in visible)
        sample.guide["flows"].append(dict(id="notify", title="通知流程", feature="F0", steps=[
            dict(title="未选入的步骤", source=private), dict(title="查看结果")]))
        sample.guide["requirements"].append(dict(id="R0", title="未选入的需求", source=private, features=["F0"],
                                                  clauses=[dict(id="C0", title="未选入的条款", feature="F0", source=private)]))
        sample.guide["modules"] = [dict(title="通知", features=hidden[:12]),
                                   dict(title="申请", features=hidden[11:] + ["save"] + visible)]
        self.use_map(sample.root, sample.source, sample.guide)
        summary = "已登记 25 个功能，8 个名称可见，17 个待核对"
        for width in (1440, 806, 320):
            page.set_viewport_size({"width": width, "height": 480 if width == 320 else 860})
            self.view("overview", "业务地图")
            expect(page.locator(".directory")).to_contain_text(summary)
            expect(page.locator(".module").first).to_contain_text("保存申请")
            expect(page.locator(".directory")).not_to_contain_text(re.compile("引用超出|未选入的内容"))
            page.locator('.directory a[href="#features"]').click()
            expect(page.locator(".heading")).to_contain_text(summary)
            expect(page.locator(".feature-list a")).to_have_count(8)
            expect(page.locator(".feature-gap")).to_have_count(2)
            expect(page.locator(".feature-gap").first).to_contain_text("6 个功能")
            expect(page.locator("main")).not_to_contain_text(re.compile("引用超出|未选入的内容"))
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            page.locator('.tabs a[href="#features/0"]').click()
            expect(page.locator("h2")).to_have_text("通知")
            expect(page.locator(".feature-gap")).to_contain_text("12 个功能")
            page.locator("summary").press("Enter")
            expect(page.locator("details a")).to_have_count(12)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            for key in (hidden[0], hidden[1], hidden[10]):
                entry = page.locator(f'details a[href="#feature/{key}"]')
                entry.focus()
                before = page.evaluate("scrollY")
                if key == hidden[0]:
                    entry.click()
                else:
                    entry.press("Enter")
                expect(page.locator(".title h1")).to_contain_text("功能名称待核对")
                expect(page).to_have_title(f"功能名称待核对 · {key} · 门店申请")
                number = page.locator(".feature-number code")
                expect(number).to_have_text(key)
                number.click()
                self.assertEqual(page.evaluate("getSelection().toString()"), key)
                expect(page.locator(".heading")).to_contain_text("核对原件和版本")
                expect(page.locator("main")).not_to_contain_text(re.compile("引用超出|未选入的|avoid-me|private-string"))
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                if key == hidden[0]:
                    expect(page.locator("main")).to_contain_text("未选择这份资料")
                    expect(page.locator("main")).not_to_contain_text("未选入的内容")
                    expect(page.locator(".heading")).not_to_contain_text("旧版申请")
                    expect(page.locator('main a[href="#flow/notify"]')).to_contain_text("步骤待核对 → 查看结果")
                    expect(page.locator('main a[href="#req/R0"]')).to_contain_text("需求名称待核对")
                    expect(page.locator('main a[href="#clause/R0/C0"]')).to_contain_text("条款待核对")
                    expect(page.locator("details summary")).to_have_count(2)
                    page.locator("details summary").last.click()
                    expect(page.locator("details[open]")).to_contain_text("历史说明")
                    page.locator("details[open] a.blue").click()
                    expect(page.locator(".title h1")).to_have_text("旧版申请")
                    expect(page.locator(".crumb")).not_to_contain_text("引用超出")
                    page.go_back()
                    expect(page.locator("details[open]")).to_contain_text("历史说明")
                elif key == hidden[1]:
                    expect(page.locator(".crumb")).to_contain_text("已有角色")
                    expect(page.locator(".heading")).to_contain_text("可见的说明")
                    expect(page.locator(".ref a")).to_be_visible()
                else:
                    if width == 320:
                        self.assertGreater(number.bounding_box()["height"], 40)
                        self.assertGreater(before, 0)
                    page.locator('.heading a[href="#sources"]').press("Enter")
                    expect(page.locator(".title h1")).to_have_text("项目资料")
                    page.go_back()
                    expect(number).to_have_text(key)
                if key == hidden[0]:
                    page.go_back()
                else:
                    page.get_by_role("button", name="返回").press("Enter")
                expect(page.locator(".tabs [aria-current]")).to_contain_text("通知")
                expect(page.locator("details[open]")).to_have_count(1)
                expect(entry).to_be_focused()
                self.assertAlmostEqual(page.evaluate("scrollY"), before, delta=1)
        page.locator('.feature-gap a[href="#sources"]').click()
        expect(page.locator(".title h1")).to_have_text("项目资料")
        self.view("feature/save", "保存申请")
        expect(page.locator(".feature-number")).to_have_count(0)

    def test_disputed_filter_and_keyboard_navigation_include_clause_only_conflicts(self):
        sample, page = self.fixture, self.page
        sample.clause["conflict"] = "分店与总部通知对象不一致"
        sample.guide["requirements"].extend([
            dict(id="R18", title="撤回", conflict="撤回期限未定"),
            dict(id="R19", title="归档", conflict="归档方式未定",
                 clauses=[dict(id="rule", title="归档载体", conflict="格式未定")]),
            dict(id="R20", title="无争议"),
        ])
        self.use_map(sample.root, sample.source, sample.guide)
        self.view("overview", "业务地图")
        expect(page.locator(".next-actions")).to_contain_text("R17 · 确认业务规则")
        page.get_by_role("link", name="需求中心", exact=True).press("Enter")
        expect(page.locator(".req-row")).to_have_count(4)
        audit = page.get_by_label("按审核结论筛选")
        audit.select_option("disputed")
        expect(page.locator(".req-row")).to_have_count(3)
        expect(page.locator(".tabs a").first).to_contain_text("全部需求3")
        for rid in ("R17", "R18", "R19"):
            row = page.locator(f'.req-row:has(a[href="#req/{rid}"])')
            expect(row.locator(".req-meta .badge", has_text="待确认")).to_have_count(1)
        expect(page.locator('.req-row a[href="#req/R20"]')).to_have_count(0)
        page.locator('.req-row a[href="#req/R17"]').press("Enter")
        expect(page.locator("main")).to_contain_text("业务规则待确认")
        page.locator(".tooltip").focus()
        expect(page.get_by_role("tooltip")).to_contain_text("确认口径")
        page.locator('a[href="#clause/R17/c"]').press("Enter")
        expect(page.locator(".heading")).to_contain_text("分店与总部通知对象不一致")
        page.get_by_role("button", name="返回").press("Enter")
        page.get_by_role("button", name="返回").press("Enter")
        expect(audit).to_have_value("disputed")
        audit.select_option("pending")
        expect(page.locator(".req-row")).to_have_count(4)
        self.view("tasks", "任务中心")
        expect(page.locator(".audit-brief").first).to_contain_text("规则待确认")

    def test_task_references_survive_missing_or_partial_model_selection(self):
        sample, page = self.fixture, self.page
        sample.guide["requirements"][0]["clauses"] = [sample.clause]
        scope = {k: v for k, v in sample.source.items() if k != "history"}
        self.use_map(sample.root, scope, sample.guide)
        self.assertEqual(self.model.data["tasks"], [])
        self.assertEqual(self.model.data["progress"]["total"], 0)
        self.view("overview", "业务地图")
        metric = page.locator('.metric[href="#tasks"]')
        expect(metric).to_contain_text("缺少 1 项任务原件")
        expect(metric).not_to_contain_text("还未拆分任务")
        metric.press("Enter")
        expect(page.locator(".task-gap")).to_contain_text("T01")
        expect(page.locator("main")).not_to_contain_text("没有符合条件的任务")
        page.keyboard.press("Control+k")
        page.locator("#query").fill("T01")
        page.locator('#matches a[href="#clause/R17/c"]').press("Enter")
        expect(page.locator(".title h1")).to_have_text("刷新列表")
        page.set_viewport_size({"width": 320, "height": 820})
        for route, title in (("clause/R17/c", "刷新列表"), ("req/R17", "保存"), ("feature/save", "保存申请")):
            self.view(route, title)
            expect(page.locator(".task-gap")).to_contain_text("T01")
            expect(page.locator(".task-gap")).to_contain_text(".requirements/panorama/model.json")
            expect(page.locator("main")).not_to_contain_text("没有关联任务")
            expect(page.locator('main a[href^="#task/"]')).to_have_count(0)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        page.locator('.task-gap a[href="#sources"]').press("Enter")
        expect(page.locator(".title h1")).to_have_text("项目资料")
        expect(page.locator("main")).not_to_contain_text("history")
        self.view("requirements", "需求中心")
        expect(page.locator(".req-meta")).to_contain_text("1 项任务缺少原件")
        sample.clause["tasks"] = ["T01", "T-077"]
        self.use_map(sample.root, sample.source, sample.guide)
        self.view("clause/R17/c", "刷新列表")
        expect(page.locator(".task-gap")).to_contain_text("T-077")
        expect(page.locator(".task-gap")).not_to_contain_text("T01")
        expect(page.locator('a[href="#task/T-077"]')).to_have_count(0)
        page.locator('a[href="#task/T01"]').press("Enter")
        expect(page.locator(".title h1")).to_have_text("核对提交结果 01")
        sample.clause["tasks"] = ["T01"]
        self.use_map(sample.root, sample.source, sample.guide)
        self.view("clause/R17/c", "刷新列表")
        expect(page.locator(".task-gap")).to_have_count(0)
        expect(page.locator('a[href="#task/T01"]')).to_have_count(1)
        sample.clause["tasks"] = []
        self.use_map(sample.root, scope, sample.guide)
        self.view("clause/R17/c", "刷新列表")
        expect(page.locator(".task-gap")).to_contain_text("T01")
        sample.clause["evidence"] = []
        self.use_map(sample.root, scope, sample.guide)
        self.view("clause/R17/c", "刷新列表")
        expect(page.locator(".task-gap")).to_have_count(0)
        expect(page.locator("main")).to_contain_text("此范围还没有关联任务")

    def test_evidence_only_links_survive_selection_without_assigning_the_task(self):
        sample, page = self.fixture, self.page
        sample.guide["requirements"][0]["clauses"] = [sample.clause]
        sample.clause["tasks"] = []
        sample.guide["features"].append(dict(id="other", title="其他功能"))
        sample.guide["requirements"].append(dict(id="R18", title="其他需求"))
        self.use_map(sample.root, sample.source, sample.guide)
        req = self.model.data["requirements"][0]
        self.assertEqual(req["tasks"], [])
        self.assertEqual(self.model.data["tasks"][0]["requirements"], [])
        self.assertEqual(self.model.data["tasks"][0]["features"], [])
        self.assertEqual(self.model.data["progress"], dict(total=0, done=0, history=28))
        self.assertIn("条款引用 · T01", test_atlas.atlas_facts.brief(self.model.data))
        page.set_viewport_size({"width": 320, "height": 820})
        self.view("requirements", "需求中心")
        expect(page.locator(".req-meta").first).to_contain_text("1 项任务可查")
        for route, title in (("req/R17", "保存"), ("feature/save", "保存申请"), ("risk/0", "待核对事项 1"),
                             ("clause/R17/c", "刷新列表")):
            self.view(route, title)
            expect(page.locator('main a[href="#task/T01"]')).to_contain_text("条款引用")
            expect(page.locator(".task-gap")).to_have_count(0)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        page.locator('main a[href="#task/T01"]').press("Enter")
        expect(page.locator(".title h1")).to_have_text("核对提交结果 01")
        expect(page.locator('main a[href="#clause/R17/c"]')).to_have_count(1)
        for destination in ("req/R17", "feature/save"):
            expect(page.locator(f'main a[href="#{destination}"]')).to_contain_text("条款引用")
        expect(page.locator("main")).not_to_contain_text("独立任务，尚未关联需求")
        self.view("tasks?req=R17&feature=save", "任务中心")
        expect(page.locator(".workrow>a:first-child small")).to_have_text(["T01"])
        expect(page.locator(".workrow")).to_contain_text("条款引用")
        page.get_by_label("筛选功能").select_option("other")
        expect(page.locator(".workrow")).to_have_count(0)
        page.get_by_label("筛选需求").select_option("R18")
        page.get_by_label("筛选功能").select_option("save")
        expect(page.locator(".workrow")).to_have_count(0)

    def test_unverified_evidence_only_mentions_never_link_or_count_as_delivery(self):
        sample, page = self.fixture, self.page
        sample.guide["requirements"][0]["clauses"] = [sample.clause]
        sample.clause["tasks"] = []
        for proof in sample.clause["evidence"]:
            proof.update(task="T01", case="TC01", round=2)
        scope = {k: v for k, v in sample.source.items() if k not in ("history", "evidence")}
        for history in (False, True):
            if history:
                scope["history"] = sample.source["history"]
            self.use_map(sample.root, scope, sample.guide)
            self.assertEqual(self.model.data["progress"]["total"], 0)
            self.assertIn("任务引用待核对 · T01", test_atlas.atlas_facts.brief(self.model.data))
            self.view("overview", "业务地图")
            expect(page.locator('.metric[href="#tasks"]')).to_contain_text("任务引用待核对")
            self.view("requirements", "需求中心")
            expect(page.locator(".req-meta")).to_contain_text("1 项任务引用待核对")
            for route, title in (("req/R17", "保存"), ("feature/save", "保存申请"), ("clause/R17/c", "刷新列表"),
                                 ("tasks?req=R17&feature=save", "任务中心"), ("progress", "项目进展")):
                self.view(route, title)
                expect(page.locator(".task-gap")).to_contain_text("任务引用待核对 · T01")
                expect(page.locator('main a[href="#task/T01"]')).to_have_count(0)
                expect(page.locator("main")).not_to_contain_text("没有关联任务")

    def test_parent_dispute_keeps_the_passing_clause_and_explains_the_hold_on_deep_links(self):
        sample, page = self.fixture, self.page
        sample.guide["requirements"][0].update(clauses=[sample.clause], conflict="是否应通知总店仍未确认")
        sample.clause.update(targets=["电脑"], evidence=sample.clause["evidence"][:1])
        self.use_map(sample.root, sample.source, sample.guide)
        clause = self.model.data["requirements"][0]["clauses"][0]
        self.assertEqual((clause["status"], clause["conflict"]), ("已满足", ""))
        for route, title in (("feature/save", "保存申请"), ("step/start/0", "保存"),
                             ("task/T01", "核对提交结果 01"), ("clause/R17/c", "刷新列表")):
            self.view(route, title)
            expect(page.locator("main")).to_contain_text("已满足")
            expect(page.locator("main")).to_contain_text("R17 的业务规则待确认")
            expect(page.locator("main")).to_contain_text("是否应通知总店仍未确认")
            expect(page.locator("main")).to_contain_text("暂停执行")
        expect(page.locator(".proof")).to_contain_text("通过")

    def test_sibling_dispute_pauses_only_its_requirement_on_deep_links(self):
        sample, page = self.fixture, self.page
        page.set_viewport_size({"width": 320, "height": 820})
        sample.clause.update(targets=["电脑"], evidence=sample.clause["evidence"][:1])
        sample.guide["features"].extend([dict(id="alert", title="触发通知"), dict(id="cancel", title="取消")])
        sample.guide["requirements"][0]["clauses"] = [
            sample.clause,
            dict(id="again", title="再次提交", feature="save", refs=["client/save.ts#L1"], tasks=["T01"]),
            dict(id="notice", title="通知收件人", feature="alert", conflict="是否通知总部存在争议"),
        ]
        sample.guide["requirements"].append(dict(id="R18", title="其他需求", clauses=[
            dict(id="cancel", title="取消提交", feature="cancel", tasks=["T02"]),
        ]))
        self.use_map(sample.root, sample.source, sample.guide)
        main = page.locator("main")
        hold = main.locator(".issue", has_text="R17 的业务规则待确认")
        for route, title in (("feature/save", "保存申请"), ("flow/start", "保存"), ("task/T01", "核对提交结果 01"),
                             ("step/start/0", "保存"), ("clause/R17/c", "刷新列表")):
            self.view(route, title)
            expect(main).to_contain_text("已满足")
            expect(hold).to_have_count(1)
            expect(hold).to_contain_text("验收条款存在争议")
            expect(hold).to_contain_text("整项需求暂停执行")
            expect(hold).to_contain_text("独立复审")
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        expect(page.locator(".proof")).to_contain_text("通过")
        self.view("clause/R17/notice", "通知收件人")
        expect(page.locator(".heading")).to_contain_text("是否通知总部存在争议")
        for route, title in (("feature/cancel", "取消"), ("clause/R18/cancel", "取消提交"),
                             ("task/T02", "核对提交结果 02")):
            self.view(route, title)
            expect(main).not_to_contain_text("业务规则待确认")
            expect(main).not_to_contain_text("暂停执行")

    def test_conflict_is_one_decision_with_direct_clause_evidence(self):
        case, scope = self.fixture.failed_round(kind="rule", verdict="fail")
        self.use_map(case.root, scope, {})
        self.view("overview", "业务地图")
        expect(self.page.locator(".next-actions")).to_contain_text("待本人决定")
        expect(self.page.locator('.next-actions a[href="#req/R17"]')).to_have_count(1)
        target = next(i for i, links in enumerate(self.model.data["riskLinks"])
                      if any(row["kind"] == "clause" for row in links))
        self.view(f"risk/{target}", f"待核对事项 {target + 1}")
        self.page.locator('a[href="#clause/R17/1"]').click()
        expect(self.page.locator(".heading")).to_contain_text("待确认")
        expect(self.page.locator("main")).to_contain_text("重复通知")

    def test_pending_approval_is_distinct_from_independent_review(self):
        case = self.fixture.project_case()
        case.start()
        case.plan_round(authorize=False)
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                 "plan": "plan.md", "cases": "cases.md"}
        self.use_map(case.root, scope, {})
        self.view("overview", "业务地图")
        actions = self.page.locator(".next-actions")
        expect(actions).to_contain_text("待本人决定")
        expect(actions.locator('a[href="#task/T1"]')).to_contain_text("等待本人确认")
        expect(actions).not_to_contain_text("待独立审核")
        expect(actions).not_to_contain_text("选择归档范围")

    def test_graph_and_original_are_linked_in_both_directions(self):
        page = self.page
        self.view("overview", "业务地图")
        expect(page.locator(".route-name")).to_contain_text("存在缺口")
        expect(page.locator(".route-name")).to_contain_text("未验证 1 条")
        pending = page.locator(".route-name .check-clause")
        expect(pending).to_have_text("查看未验证条款")
        expect(pending).to_have_attribute("href", "#clause/R17/history")
        expect(page.locator(".quick .priority")).to_have_attribute("href", "#clause/R17/c")
        expect(page.locator(".failures")).to_contain_text("手机实测失败")
        page.locator(".steps .node").first.click()
        expect(page.locator("main")).to_contain_text("中途取消仍为草稿")
        page.locator('a[href^="#file/"]').first.click()
        expect(page.locator("#target")).to_contain_text("/apply/save")
        expect(page.locator("aside")).to_contain_text("刷新列表")
        page.locator('aside a[href="#clause/R17/c"]').click()
        expect(page.locator(".heading")).to_contain_text("存在缺口")
        expect(page.locator(".outcomes")).to_contain_text(re.compile("电脑.*通过.*手机.*失败", re.S))
        expect(page.locator(".proof").first).to_contain_text("手机")
        expect(page.locator(".proof").first).to_contain_text("显示旧值")
        self.capture("gap-806")
        self.view("overview/state/start", "业务地图")
        expect(page.locator(".graph svg")).to_contain_text("草稿")
        self.view("overview/system/start", "业务地图")
        expect(page.locator(".graph svg")).to_be_visible()
        self.view(self.file_route("product/flow.md"), "申请说明")
        expect(page.locator(".document svg")).to_contain_text("刷新")
        expect(page.locator(".document")).not_to_contain_text("avoid-me")
        expect(page.locator(".document img, .document script")).to_have_count(0)

    def test_search_and_review_use_matching_conclusions(self):
        page = self.page
        self.view("progress", "项目进展")
        expect(page.locator("main")).to_contain_text("实测发现的缺口")
        page.keyboard.press("Control+k")
        page.locator("#query").fill("刷新列表")
        result = page.locator('#matches a[href="#clause/R17/c"]')
        expect(result).to_contain_text("存在缺口")
        result.click()
        expect(page.locator(".heading")).to_contain_text("存在缺口")
        page.locator('a[href="#req/R17"]').first.click()
        page.locator('a[href="#review/R17/logic"]').click()
        expect(page.locator(".heading")).to_contain_text("待审核")
        page.locator('a[href="#review/R17/state"]').click()
        expect(page.locator("main")).to_contain_text("取消")
        expect(page.locator("main")).to_contain_text("并发")
        self.assertEqual(page.evaluate("[localStorage.length,sessionStorage.length]"), [0, 0])

    def test_filters_restore_scroll_and_selection(self):
        page = self.page
        self.view("tasks", "任务中心")
        page.get_by_label("筛选需求").select_option("R17")
        expect(page.locator(".workrow")).to_have_count(27)
        page.get_by_label("筛选功能").select_option("save")
        expect(page.get_by_label("筛选功能")).to_have_value("save")
        page.get_by_role("link", name=re.compile("^历史记录")).click()
        expect(page.locator(".workrow")).to_have_count(27)
        target = page.locator('.workrow a[href="#task/T08"]').first
        target.scroll_into_view_if_needed()
        before = page.evaluate("scrollY")
        self.assertGreater(before, 0)
        target.click()
        expect(page.locator(".title h1")).to_contain_text("08")
        page.get_by_role("button", name="返回").click()
        expect(page.get_by_label("筛选需求")).to_have_value("R17")
        expect(page.get_by_label("筛选功能")).to_have_value("save")
        expect(page.locator('.tabs [aria-current]')).to_contain_text("历史记录")
        page.wait_for_function("y => Math.abs(scrollY-y)<2", arg=before)
        page.get_by_role("link", name="卡片", exact=True).click()
        expect(page.locator(".cards .workrow")).to_have_count(27)
        page.locator(".cards .audit-brief").first.click()
        expect(page.locator(".title h1")).to_have_text("保存")
        expect(page.locator(".audit")).to_have_count(2)
        page.get_by_role("button", name="返回").click()
        expect(page.locator(".cards .workrow")).to_have_count(27)
        expect(page.get_by_label("筛选功能")).to_have_value("save")

    def test_first_denial_pins_version_until_each_window_explicitly_rechecks(self):
        page = self.page
        product = self.fixture.product
        old = product.read_bytes()
        version = self.model.version
        retry = self.root + "/api/atlas?reselect=" + version
        requests = []
        page.on("request", lambda req: requests.append(req.url) if "/api/atlas" in req.url else None)
        try:
            product.unlink()
            with page.expect_response("**/api/atlas") as first:
                page.goto(self.root + "/#req/R17")
            self.assertEqual(first.value.status, 409)
            self.assertEqual(first.value.json(), {"error": test_atlas.atlas.LOST, "snapshot": version})
            self.assertEqual(first.value.headers["cache-control"], "no-store")
            expect(page.locator("main")).to_contain_text(version[:12])
            expect(page.locator("#top")).to_be_empty()
            product.write_bytes(b"# different version")
            for _ in range(2):
                with page.expect_response(retry) as changed:
                    page.locator("[data-retry]").click()
                self.assertEqual(changed.value.status, 409)
                expect(page.locator("main")).to_contain_text("资料已暂停显示")
                expect(page.locator("body")).not_to_contain_text("店长")
        finally:
            product.write_bytes(old)

        other = self.context.new_page()
        other.goto(self.root + "/#req/R17")
        expect(other.locator("main")).to_contain_text(version[:12])
        with other.expect_response(retry) as restored:
            other.locator("[data-retry]").click()
        self.assertEqual(restored.value.status, 200)
        expect(other.locator(".title h1")).to_have_text("保存")
        # A different window unlocking the server cannot switch this window's
        # version or clear its pause, even after a visibility change.
        self.fixture.get("/api/atlas?reselect=" + "0" * 64, 409)
        self.hidden(True)
        self.hidden(False)
        expect(page.locator("main")).to_contain_text("资料已暂停显示")
        self.assertEqual(requests, [self.root + "/api/atlas", retry, retry])
        page.route(retry, lambda r: r.fulfill(json=dict(self.model.data, snapshot="0" * 64)), times=1)
        page.locator("[data-retry]").click()
        expect(page.locator("main")).to_contain_text("地图已更新")
        expect(page.locator("main")).to_contain_text(version[:12])
        with page.expect_response(retry) as final:
            page.locator("[data-retry]").click()
        self.assertEqual(final.value.status, 200)
        expect(page.locator(".title h1")).to_have_text("保存")
        self.assertEqual(page.evaluate("[localStorage.length,sessionStorage.length]"), [0, 0])

    def test_late_first_map_cannot_reopen_after_denial(self):
        page = self.page
        # Hold a successfully read body beyond abort, not an unstarted request.
        page.add_init_script("""{
            const read = Response.prototype.json
            Response.prototype.json = async function () {
                const data = await read.call(this)
                if (this.ok && this.url.endsWith('/api/atlas') && !window.releaseMap)
                    await new Promise(resolve => {
                        window.releaseMap = resolve
                        document.documentElement.dataset.firstMap = 'held'
                    })
                return data
            }
        }""")
        # Observe the real response even when it arrives during navigation.
        # The race starts only once the entire first JSON body is in hand.
        first = []
        page.on("response", lambda r: first.append(r.status) if r.url == self.root + "/api/atlas" else None)
        page.goto(self.root + "/#req/R17")
        expect(page.locator("html")).to_have_attribute("data-first-map", "held", timeout=5500)
        self.assertEqual(first, [200])
        self.hidden(True)
        product = self.fixture.product
        old = product.read_bytes()
        try:
            product.write_bytes(b"# changed")
            self.hidden(False)
            expect(page.locator("main")).to_contain_text(self.model.version[:12])
            page.evaluate("releaseMap()")
            expect(page.locator("main")).to_contain_text("资料已暂停显示")
            expect(page.locator("#top")).to_be_empty()
            expect(page.locator("body")).not_to_contain_text("店长")
        finally:
            product.write_bytes(old)
        page.locator("[data-retry]").click()
        expect(page.locator(".title h1")).to_have_text("保存")

    def test_search_timer_preserves_second_link_and_clears_revoked_results(self):
        page = self.page
        # Trigger the actual 15-second callback at chosen points in the lookup.
        page.add_init_script("""{
            const schedule = window.setInterval
            window.setInterval = (fn, delay, ...args) => {
                if (delay === 15000) window.checkNow = fn
                else return schedule(fn, delay, ...args)
            }
            // Hold complete server responses so a later abort cannot erase the race.
            const request = window.fetch
            window.fetch = (...args) => {
                const response = request(...args)
                if (!window.heldChecks || !String(args[0]).startsWith('/api/atlas/check?')) return response
                const ready = response.then(async r => new Response(await r.arrayBuffer(), r))
                return new Promise(resolve => heldChecks.push({
                    status: ready.then(r => r.status), release: () => resolve(ready)
                }))
            }
        }""")
        product = self.fixture.product
        old = product.read_bytes()
        for width in (806, 390):
            with self.subTest(width=width):
                page.set_viewport_size({"width": width, "height": 844})
                self.view("req/R17", "保存")
                page.keyboard.press("Control+k")
                # A tick in the input event must not supersede its pending lookup.
                page.locator("#query").evaluate("q => q.addEventListener('input', checkNow, {once:true})")
                page.locator("#query").fill("核对提交结果")
                second = page.locator("#matches a").nth(1)
                expect(second).to_have_attribute("href", "#task/T02")
                page.keyboard.press("ArrowDown")
                page.keyboard.press("Tab")
                expect(second).to_be_focused()
                with page.expect_response("**/api/atlas/check?*") as check:
                    page.evaluate("checkNow()")
                self.assertEqual(check.value.status, 200)
                expect(second).to_be_focused()
                page.keyboard.press("Enter")
                expect(page).to_have_url(self.root + "/#task/T02")
                expect(page.locator(".title h1")).to_contain_text("核对提交结果 02")
                page.keyboard.press("Control+k")
                page.locator("#query").fill("核对提交结果")
                second.focus()
                try:
                    product.unlink()
                    with page.expect_response("**/api/atlas/check?*") as revoked:
                        page.evaluate("checkNow()")
                    self.assertEqual(revoked.value.status, 409)
                    expect(page.locator("main")).to_contain_text("资料已暂停显示")
                    expect(page.locator("#matches")).to_be_empty()
                    expect(page.locator("#query")).to_have_value("")
                    expect(page.locator("body")).not_to_contain_text("核对提交结果")
                finally:
                    product.write_bytes(old)
                page.locator("[data-retry]").click()
                expect(page.locator(".title h1")).to_contain_text("核对提交结果 02")

                for first in ("timer", "input"):
                    with self.subTest(first_denial=first):
                        page.keyboard.press("Control+k")
                        query = page.locator("#query")
                        query.fill("核对提交结果")
                        expect(second).to_have_attribute("href", "#task/T02")
                        page.evaluate("window.heldChecks = []")
                        if first == "input":
                            query.fill("核对提交结果 01")
                            self.assertEqual(page.evaluate("heldChecks[0].status"), 200)
                        try:
                            product.unlink()
                            if first == "timer":
                                page.evaluate("checkNow()")
                            else:
                                query.fill("核对提交结果 02")
                            self.assertEqual(page.evaluate("heldChecks.at(-1).status"), 409)
                            query.fill("核对提交结果 03")
                            self.assertEqual(page.evaluate("heldChecks.at(-1).status"), 409)
                            page.evaluate("heldChecks.at(-2).release()")
                            expect(page.locator("main")).to_contain_text("资料已暂停显示")
                            expect(page.locator("#search")).not_to_be_visible()
                            expect(page.locator("#matches")).to_be_empty()
                            expect(query).to_have_value("")
                            expect(page.locator("#top")).to_be_empty()
                            if first == "input":
                                page.evaluate("heldChecks[0].release()")
                                expect(page.locator("main")).to_contain_text("资料已暂停显示")
                                expect(page.locator("body")).not_to_contain_text("核对提交结果")
                        finally:
                            product.write_bytes(old)
                        page.locator("[data-retry]").click()
                        expect(page.locator(".title h1")).to_contain_text("核对提交结果 02")
                        page.evaluate("heldChecks.at(-1).release(); window.heldChecks = null")
                        expect(page.locator(".title h1")).to_contain_text("核对提交结果 02")

    def test_changed_content_closes_search_then_explicit_recheck(self):
        page = self.page
        self.view("req/R17", "保存")
        page.locator("[data-pin]").click()
        self.assertEqual(page.locator("[data-pin]").get_attribute("aria-pressed"), "true")
        old = self.fixture.product.read_bytes()
        try:
            self.fixture.product.write_bytes(b"# Changed")
            page.keyboard.press("Control+k")
            expect(page.locator("main")).to_contain_text("资料已暂停显示")
            expect(page.locator("#matches")).to_be_empty()
            expect(page.locator("body")).not_to_contain_text("店长")
            expect(page.locator("#top")).to_be_empty()
        finally:
            self.fixture.product.write_bytes(old)
        page.locator("[data-retry]").click()
        expect(page.locator(".title h1")).to_have_text("保存")
        self.assertEqual(page.locator("[data-pin]").get_attribute("aria-pressed"), "false")

    def test_late_reply_cannot_restore_file_after_navigation(self):
        page = self.page
        self.view("req/R17", "保存")
        delayed = []
        def intercept(route):
            delayed.append((route, route.fetch()))
        page.route("**/api/atlas/file?*", intercept)
        with page.expect_request("**/api/atlas/file?*"):
            page.locator('main a[href^="#file/"]').first.click()
        expect(page.locator("#top")).to_contain_text("项目进展")
        page.get_by_role("link", name="任务中心", exact=True).click()
        expect(page.locator(".workrow")).to_have_count(28)
        self.assertEqual(len(delayed), 1)
        for route, response in delayed:
            route.fulfill(response=response)
        expect(page.locator(".title h1")).to_have_text("任务中心")
        self.assertFalse(page.locator(".read-file").count())

    def test_offline_and_reselect(self):
        page = self.page
        self.view("overview", "业务地图")
        # A loopback-only Linux namespace can start with navigator.onLine
        # already false. Exercise a real failed read in that state first.
        if not page.evaluate("navigator.onLine"):
            self.context.set_offline(True)
            page.get_by_role("link", name="任务中心", exact=True).click()
            expect(page.locator("main")).to_contain_text("资料已暂停显示")
            expect(page.locator("body")).not_to_contain_text("门店申请")
            self.context.set_offline(False)
            page.locator("[data-retry]").click()
            expect(page.locator(".title h1")).to_have_text("任务中心")
            self.view("overview", "业务地图")

        # Establish the renderer's online starting state for the transition.
        # Keep OS routes and request blocking intact. Chromium must issue
        # the offline event itself when the context loses connectivity.
        client = self.context.new_cdp_session(page)
        client.send("Network.overrideNetworkState", {
            "offline": False, "latency": 1, "downloadThroughput": 10000000,
            "uploadThroughput": 10000000, "connectionType": "wifi",
        })
        self.assertTrue(page.evaluate("navigator.onLine"))
        self.context.set_offline(True)
        expect(page.locator("main")).to_contain_text("资料已暂停显示")
        expect(page.locator("main")).to_contain_text("网络连接已中断")
        self.assertFalse(page.evaluate("navigator.onLine"))
        expect(page.locator("body")).not_to_contain_text("门店申请")
        self.context.set_offline(False)
        page.locator("[data-retry]").click()
        expect(page.locator(".title h1")).to_have_text("业务地图")

    def test_revoked_attachment_and_replaced_snapshot(self):
        page = self.page
        self.view(self.file_route("product/sample.pdf"), "sample.pdf")
        expect(page.get_by_role("link", name=re.compile("下载.*PDF"))).to_be_visible()
        page.route("**/api/atlas/check?*", lambda route: route.fulfill(json={"snapshot": "other"}))
        page.get_by_role("link", name="需求中心", exact=True).click()
        expect(page.locator("main")).to_contain_text("资料已暂停显示")
        expect(page.locator('a[download]')).to_have_count(0)
        self.assertEqual(page.evaluate("[localStorage.length,sessionStorage.length]"), [0, 0])


def load_tests(loader, tests, pattern):
    from suite_workers import isolated
    return isolated(tests, __name__)


if __name__ == "__main__":
    # Use a stable module path in both the parent and spawned Chromium workers.
    unittest.main(module="browser_atlas")
