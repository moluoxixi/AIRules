import concurrent.futures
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


# Only this test process substitutes the host. The installed script has no test switch.
RUN = r"""
from runpy import run_path
from hashlib import sha256
from pathlib import Path
import sys
tools = run_path(sys.argv[1])
def decide(project, sentence, *, previous=None):
    return {"thread":"main", "turn":"turn", "item":"item", "sha256":sha256(sentence.encode()).hexdigest()}
tools["host"]().update(main_thread=lambda project: "main", require_decision=decide)
raise SystemExit(tools["main"](sys.argv[2:]))
"""


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.card = self.root / ".requirements/panorama"

    def cmd(self, *args, error=None):
        if args[0] in ("requirement", "feature") and "--proof" not in args:
            detail = args[args.index("--detail") + 1]
            quote = "observed = " + repr(detail)
            path = "checked-" + sha256(quote.encode()).hexdigest()[:12] + ".py"
            (self.root / path).write_text(quote, encoding="utf8")
            args = (*args, "--proof", path + ":1", "--quote", quote)
        run = subprocess.run([sys.executable, "-B", "-c", RUN, str(SCRIPT), "--project", str(self.root), *args],
                             text=True, encoding="utf8", capture_output=True)
        if error:
            self.assertEqual(run.returncode, 1, run.stdout)
            self.assertIn(error, run.stderr)
            return
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def model(self):
        return json.loads((self.card / "model.json").read_text(encoding="utf8"))

    def interrupt_first_write(self, args, checkpoint):
        injection = r"""
import os
original_fsync = os.fsync
sync_count = 0

def interrupted_fsync(fd):
    global sync_count
    original_fsync(fd)
    sync_count += 1
    if sync_count == CHECKPOINT:
        os._exit(86)

os.fsync = interrupted_fsync
"""
        marker = 'raise SystemExit(tools["main"](sys.argv[2:]))'
        self.assertEqual(RUN.count(marker), 1)
        script = RUN.replace(
            marker,
            injection.replace("CHECKPOINT", str(checkpoint)) + "\n" + marker,
        )
        run = subprocess.run(
            [sys.executable, "-B", "-c", script, str(SCRIPT),
             "--project", str(self.root), *args],
            capture_output=True, timeout=30,
        )
        self.assertEqual(run.returncode, 86, (run.stdout, run.stderr))

    def test_first_model_process_death_can_retry_original_open(self):
        args = ("open", "--title", "首次建卡中断", "--source", "本次对话")
        self.interrupt_first_write(args, 1)
        self.assertTrue(self.card.is_dir())
        self.assertEqual(list(self.card.iterdir()), [])
        staged = list(self.card.parent.glob(".panorama-*"))
        self.assertEqual(len(staged), 1)
        original = staged[0].read_bytes()
        self.assertEqual(json.loads(original)["revision"], 1)

        created = self.cmd(*args)
        self.assertEqual(created["projectRevision"], 1)
        self.assertEqual(self.cmd(*args), created)
        self.assertEqual(self.cmd("check")["projectRevision"], 1)
        model = self.model()
        self.assertEqual([task["id"] for task in model["tasks"]], [created["id"]])
        self.assertEqual(len(model["receipts"]), 1)
        self.assertEqual(staged[0].read_bytes(), original)
        self.assertEqual(
            {path.name for path in self.card.iterdir()},
            {"model.json", "handbook.html"},
        )

    def test_first_page_process_death_repairs_committed_model(self):
        args = ("open", "--title", "首次图页中断", "--source", "本次对话")
        self.interrupt_first_write(args, 2)
        model_path = self.card / "model.json"
        original = model_path.read_bytes()
        model = json.loads(original)
        self.assertEqual(model["revision"], 1)
        self.assertEqual(len(model["tasks"]), 1)
        self.assertEqual(len(model["receipts"]), 1)
        self.assertFalse((self.card / "handbook.html").exists())
        self.assertEqual(
            {path.name for path in self.card.iterdir()},
            {"model.json"},
        )

        self.cmd(*args, error="repair")
        self.assertEqual(model_path.read_bytes(), original)
        self.assertEqual(self.cmd("repair", "--revision", "1")["projectRevision"], 1)
        recovered = self.cmd(*args)
        self.assertEqual(recovered["id"], model["tasks"][0]["id"])
        self.assertEqual(recovered["projectRevision"], 1)
        self.assertEqual(model_path.read_bytes(), original)
        self.assertEqual(self.cmd("check")["projectRevision"], 1)

    def test_first_write_preserves_unproven_directory_contents(self):
        self.card.mkdir(parents=True)
        for name in (".panorama-unknown", "user.txt"):
            with self.subTest(name=name):
                path = self.card / name
                path.write_bytes(b"existing user content")
                self.cmd("open", "--title", "拒绝接管", "--source", "本次对话",
                         error="全景目录已有其他文件")
                self.assertEqual(path.read_bytes(), b"existing user content")
                self.assertEqual(list(self.card.iterdir()), [path])
                path.unlink()

    def test_first_publication_never_replaces_existing_destination(self):
        self.card.mkdir(parents=True)
        atomic = run_path(str(SCRIPT))["common"]["atomic"]
        for name in ("model.json", "handbook.html"):
            with self.subTest(name=name):
                path = self.card / name
                path.write_bytes(b"existing user content")
                with self.assertRaises(FileExistsError):
                    atomic(path, b"candidate", create_only=True)
                self.assertEqual(path.read_bytes(), b"existing user content")
        self.assertEqual(list(self.card.parent.glob(".panorama-*")), [])

    def test_current_execution_receipt_does_not_make_simulation_or_http_a_business_fact(self):
        samples = [({"environment": "mock"}, "模拟"), ({"environment": "本地模拟"}, "模拟"),
                   ({"environment": "Stub API"}, "模拟"), ({"mode": "mock"}, "模拟"),
                   ({"environment": "测试桩"}, "模拟"), ({"environment": "隔离环境-桩服务"}, "模拟"),
                   ({"actual": "HTTP 200 OK, 0 bytes"}, "业务"), ({"actual": "Connection: keep-alive"}, "业务"),
                   ({"actual": '{"status":200,"connection":"keep-alive"}'}, "业务"),
                   ({"kind": "mock"}, "模拟"), ({"actual": "HTTP 200，耗时 0.2 秒"}, "业务"),
                   ({"actual": "GET /list 返回 HTTP 200 Content-Type: application/json"}, "业务"),
                   ({}, None)]
        lines = []
        for changes, _ in samples:
            row = dict(environment="隔离测试", version="v1", input="待审核", actual="待审可撤回")
            row.update(changes)
            lines.append(json.dumps(dict(row, expected=row["actual"])))
        (self.root / "actual.py").write_text("print(" + repr("\n".join(lines)) + ")", encoding="utf8")
        run = subprocess.run([sys.executable, "-B", str(SCRIPT.with_name("evidence.py")), "run",
                              "--project", str(self.root), "--output", "result.json", "--input", "actual.py",
                              "--", sys.executable, "-B", "actual.py"], check=True, capture_output=True)
        self.assertEqual(json.loads(run.stdout)["execution"], "succeeded")
        for n, (quote, (_, error)) in enumerate(zip(lines, samples), 1):
            values = json.loads(quote)
            args = ("--title", "撤回", "--source", "actual.py", "--detail", values["actual"],
                    "--proof", f"result.json:{n}", "--quote", quote)
            with self.subTest(line=n):
                self.cmd("requirement", *args, error=error)
                self.cmd("feature", *args, "--role", "申请人", "--environment", values["environment"],
                         "--baseline", "v1", error=error)
                if error:
                    self.assertFalse(self.card.exists())
        for key in ("requirements", "features"):
            self.assertEqual(self.model()[key][0]["versions"][0]["detail"], "待审可撤回")

    def test_resume_preserves_original_mixed_newlines_across_checkout(self):
        text = "门店原话\r\n收银说明\r业务异常\n待确认"
        task = self.cmd("open", "--title", "多行描述", "--source", "本次对话", "--detail", text)["id"]
        page = self.card / "handbook.html"
        before = (self.card / "model.json").read_bytes()
        self.assertEqual(self.cmd("resume", task)["task"]["detail"], text)
        for newline in (b"\r\n", b"\n", b"\r"):
            html = page.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            page.write_bytes(html.replace(b"\n", newline))
            self.cmd("check")
            self.assertEqual(self.cmd("resume", task)["task"]["detail"], text)
        self.assertEqual((self.card / "model.json").read_bytes(), before)

    def test_redirected_legacy_codepage_returns_lossless_json_after_a_single_open(self):
        root = self.root / "中文项目"
        root.mkdir()
        env = {**os.environ, "PYTHONIOENCODING": "cp1252:strict"}
        command = [sys.executable, "-B", "-c", RUN, str(SCRIPT), "--project", str(root)]
        created = subprocess.run([*command, "open", "--title", "核对🧪", "--source", "本次对话"],
                                 env=env, capture_output=True)
        self.assertEqual(created.returncode, 0, created.stderr)
        receipt = json.loads(created.stdout.decode("cp1252"))
        model = json.loads(Path(receipt["model"]).read_text(encoding="utf8"))
        self.assertEqual([(x["id"], x["title"]) for x in model["tasks"]], [(receipt["id"], "核对🧪")])
        resume = subprocess.run([*command, "resume", receipt["id"]], env=env, capture_output=True)
        self.assertEqual(resume.returncode, 0, resume.stderr)
        self.assertEqual(json.loads(resume.stdout.decode("cp1252"))["task"]["title"], "核对🧪")
        missing = subprocess.run([*command, "resume", "不存在"], env=env, capture_output=True)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("旧卡", missing.stderr.decode("unicode-escape"))

    def test_existing_offline_handbook_stays_readable_until_next_publication(self):
        (self.root / "rule.txt").write_text("原始条款", encoding="utf8")
        task = self.cmd("open", "--title", "阅读", "--source", "rule.txt")["id"]
        model = self.model()
        model["schema"] = "project-panorama/1"
        del model["receipts"], model["tasks"][0]["requirement"]
        (self.card / "model.json").write_text(json.dumps(model, ensure_ascii=False), encoding="utf8")
        page = self.card / "handbook.html"
        render = run_path(str(SCRIPT.with_name("project_view.py")))["render"]
        current = render(model).encode()
        previous = render(model, offline_notice=False).encode()
        self.assertNotEqual(previous, current)
        page.write_bytes(previous)
        self.assertEqual(self.cmd("resume", task)["task"]["source"], "rule.txt")
        self.cmd("check")
        self.assertEqual(page.read_bytes(), previous)
        page.write_bytes(previous + b"X")
        self.cmd("resume", task, error="不一致")
        self.cmd("repair", "--revision", "1")
        self.assertEqual(page.read_bytes(), current)

    def test_product_iteration_keeps_work_context_and_scoped_evidence(self):
        old = self.root / ".requirements/active/legacy"
        old.mkdir(parents=True)
        (old / "model.json").write_text('{"old":true}')
        source = self.root / "需求.md"
        source.write_text("第一版规则", encoding="utf8")
        task = self.cmd("open", "--title", "撤回验证", "--source", "本地对话")["id"]
        feature = ("feature", "--title", "门店撤回", "--detail", "源码有撤回和回读", "--source", "需求.md",
                   "--environment", "源码 H5 main", "--role", "门店", "--baseline", "h5@123")
        first = self.cmd(*feature)
        self.assertEqual(self.cmd(*feature), first)
        fid = first["id"]
        second = self.cmd("feature", "--id", fid, "--revision", "1", "--title", "门店撤回", "--detail", "UAT待核实",
                          "--source", "核对记录", "--environment", "UAT", "--role", "门店", "--baseline", "部署号未知")
        self.assertEqual(second["revision"], 2)
        repeated = self.cmd(*feature, "--id", fid, "--revision", "2")
        self.assertEqual((repeated["revision"], repeated["latestRevision"]), (1, 2))
        self.assertEqual(repeated["projectRevision"], second["projectRevision"])
        self.assertTrue(repeated["handbook"].endswith("#feature-" + fid + "@v1"))
        req = self.cmd("requirement", "--title", "撤回要求", "--detail", "审核前可撤回",
                       "--source", "需求.md", "--feature", fid)["id"]
        link = self.cmd("link", task, "--feature", fid + "@1", "--requirement", req + "@1", "--baseline", "H5@123")
        self.assertEqual(link["context"], 1)
        self.cmd("result", task, "--detail", "源码分支已核对", "--source", "本轮调研", "--gap", "UAT待核实")
        source.write_text("第二版规则", encoding="utf8")
        self.cmd("requirement", "--id", req, "--revision", "1", "--title", "撤回要求", "--detail",
                 "限首次提交", "--source", "需求.md")
        handoff = self.cmd("resume", task)
        current = handoff["current"]["requirements"][req]
        pinned = handoff["pinned"]["requirements"][req + "@1"]
        self.assertEqual((current["features"], pinned["features"]), ([fid], [fid]))
        self.assertEqual((pinned["detail"], current["detail"]), ("审核前可撤回", "限首次提交"))
        self.assertNotEqual(pinned["sourceBinding"]["sha256"], current["sourceBinding"]["sha256"])
        self.assertEqual({x["revision"] for x in handoff["current"]["features"][fid]}, {1, 2})
        self.cmd("link", task, "--requirement", req + "@2")
        self.cmd("result", task, "--detail", "新证据", "--source", "回读记录", error="--context")
        receipt = self.cmd("result", task, "--detail", "新证据", "--source", "回读记录", "--context", "1")
        self.assertEqual(receipt["context"], 1)
        repeated_result = self.cmd("result", task, "--detail", "新证据", "--source", "回读记录", "--context", "1")
        self.assertEqual(receipt, repeated_result)
        handoff = self.cmd("resume", task)
        self.assertEqual(handoff["task"]["contexts"][1]["features"], [{"id": fid, "revision": 1}])
        self.assertEqual(handoff["task"]["results"][-1]["context"], 1)
        self.assertEqual(self.cmd("resume", "撤回验证")["id"], task)
        self.assertTrue(handoff["handbook"].endswith("#task-" + task))
        self.cmd("feature", "--id", fid, "--revision", "2", "--title", "申请撤回入口", "--detail", "UAT已核实",
                 "--source", "核对记录", "--environment", "UAT", "--role", "门店", "--baseline", "UAT@3")
        self.cmd("check")
        page = (self.card / "handbook.html").read_text(encoding="utf8")
        canonical = json.dumps(self.model(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertIn(sha256(canonical.encode()).hexdigest(), page)
        self.assertIn('id="' + repeated["handbook"].split("#")[-1] + '"', page)
        self.assertIn(f'功能目录（当前名称）</strong> · <a href="#feature-{fid}">申请撤回入口</a>', page)
        self.assertIn(f'当时的产品功能</strong> · <a href="#feature-{fid}@v1">门店撤回 · v1</a>', page)
        # Keep previously published handbooks verifiable without rewriting them.
        old_page = page.replace("累计修复 0 批", "任务修复已用 0 轮，剩余 2 轮")
        self.assertNotEqual(page, old_page)
        handbook = self.card / "handbook.html"
        for previous in (old_page, old_page.replace("功能目录（当前名称）", "涉及功能")):
            handbook.write_text(previous, encoding="utf8")
            self.cmd("check")
            self.assertEqual(handbook.read_text(encoding="utf8"), previous)
        handbook.write_text(previous.replace("涉及功能", "不明功能"), encoding="utf8")
        self.cmd("check", error="不一致")
        for detail in ("审核前可撤回", "限首次提交", "源码有撤回和回读", "UAT待核实"):
            self.assertIn(detail, page)
        self.assertEqual((old / "model.json").read_text(), '{"old":true}')

    def test_recovery_rejects_wrong_revisions_dangling_links_and_foreign_data(self):
        task = self.cmd("open", "--title", "卡", "--source", "用户对话", "--baseline", "app@abc")["id"]
        self.cmd("link", task, "--feature", "missing@1", error="没有找到")
        self.cmd("result", task, "--detail", "", "--source", "对话", error="需要非空")
        self.cmd("requirement", "--title", "审核", "--detail", "只负责审核", "--source", "口述", "--feature", "absent",
                 error="没有找到")
        self.assertEqual(self.model()["revision"], 1)
        self.cmd("resume", "其它卡", error="旧卡")
        self.assertEqual(len(self.cmd("resume")["candidates"]), 1)
        p = self.card / "handbook.html"
        p.write_text("broken")
        self.cmd("check", error="不一致")
        self.cmd("repair", "--revision", "2", error="修订冲突")
        self.cmd("repair", "--revision", "1")
        self.cmd("check")
        (self.card / "model.json").write_text('{"work":{"id":"legacy"}}')
        before = p.read_bytes()
        self.cmd("open", "--title", "新卡", "--source", "对话", error="缺少字段")
        self.assertEqual(p.read_bytes(), before)

    def test_resume_checks_full_pair_for_named_tasks_and_candidate_lists(self):
        self.assertEqual(self.cmd("resume"), {"candidates": []})
        task = self.cmd("open", "--title", "接续任务", "--source", "对话")["id"]
        page = self.card / "handbook.html"
        model = self.card / "model.json"
        original = model.read_bytes()
        good = page.read_text(encoding="utf8")
        page.write_text(good.replace("接续任务", "过时任务"), encoding="utf8")
        for args in ((), (task,), ("接续任务",)):
            self.cmd("resume", *args, error="可单独读取")
        page.unlink()
        for args in ((), (task,)):
            self.cmd("resume", *args, error="repair --revision 1")
        self.assertEqual(model.read_bytes(), original)
        self.cmd("repair", "--revision", "1")
        self.assertEqual(self.cmd("resume", task)["id"], task)
        self.assertEqual(self.cmd("resume")["candidates"][0]["id"], task)
        model.unlink()
        for args in ((), (task,)):
            self.cmd("resume", *args, error="缺少配对模型")

    def test_resume_expands_current_feature_scope_without_changing_pins(self):
        common = ("--source", "业务描述", "--detail", "源码观察", "--baseline", "src@abc", "--role", "门店")
        old = self.cmd("feature", "--title", "旧撤回", "--environment", "源码", *common)["id"]
        new = self.cmd("feature", "--title", "新撤回", "--environment", "源码", *common)["id"]
        self.cmd("feature", "--id", new, "--revision", "1", "--title", "新撤回", "--environment", "UAT", *common)
        self.cmd("feature", "--title", "无关功能", "--environment", "源码", *common)
        req = self.cmd("requirement", "--title", "撤回规则", "--detail", "旧流程", "--source", "评审一",
                       "--feature", old)["id"]
        task = self.cmd("open", "--title", "撤回验证", "--source", "用户对话", "--requirement", req + "@1",
                        "--feature", old + "@1")["id"]
        self.cmd("requirement", "--id", req, "--revision", "1", "--title", "撤回规则", "--detail", "新流程",
                 "--source", "评审二", "--feature", new)
        handoff = self.cmd("resume", task)
        self.assertEqual(handoff["current"]["requirements"][req]["features"], [new])
        self.assertEqual(set(handoff["current"]["features"]), {old, new})
        self.assertEqual({v["environment"] for v in handoff["current"]["features"][new]}, {"源码", "UAT"})
        self.assertEqual(handoff["pinned"]["requirements"][req + "@1"]["features"], [old])
        self.assertEqual(list(handoff["pinned"]["features"]), [old + "@1"])

    def test_same_title_can_represent_independent_capabilities(self):
        args = ("requirement", "--title", "审核", "--source", "已确认口径")
        first = self.cmd(*args, "--detail", "门店审核")
        self.cmd(*args, "--detail", "总部审核", error="--new")
        other = self.cmd(*args, "--detail", "总部审核", "--new")
        self.assertEqual(self.cmd(*args, "--detail", "总部审核", "--new"), other)
        self.assertNotEqual(first["id"], other["id"])
        self.cmd(*args, "--detail", "总部审核", error="同名条目有多个")
        updated = self.cmd(*args, "--detail", "总部二次审核", "--id", other["id"], "--revision", "1")
        self.assertEqual((updated["revision"], updated["latestRevision"]), (2, 2))
        self.cmd("check")

    def test_concurrent_creations_and_revised_product_edit(self):
        if sys.platform != "win32":
            with concurrent.futures.ThreadPoolExecutor(3) as pool:
                ids = list(pool.map(lambda n: self.cmd("open", "--title", "卡" + str(n), "--source", "对话")["id"],
                                    range(3)))
            self.assertEqual(len(set(ids)), 3)
        first = self.cmd("requirement", "--title", "规则", "--detail", "v1", "--source", "决定")
        update = ("requirement", "--id", first["id"], "--revision", "1", "--title", "规则", "--detail", "v2",
                  "--source", "决定")
        previous = self.cmd(*update)
        current = self.cmd("requirement", "--id", first["id"], "--revision", "2", "--title", "规则",
                           "--detail", "v3", "--source", "决定")
        replay = self.cmd(*update)
        self.assertEqual(replay["receipt"], previous["receipt"])
        self.assertEqual(replay["projectRevision"], current["projectRevision"])
        self.cmd("requirement", "--id", first["id"], "--revision", "1", "--title", "规则", "--detail", "v3",
                 "--source", "决定", error="修订冲突")
        self.cmd("check")


class ResumeGateTests(unittest.TestCase):
    """D3-06, D3-08, D3-13, F-04. Only this fixture substitutes native host records."""

    @classmethod
    def setUpClass(cls):
        cls.fixtures = run_path(str(Path(__file__).with_name("test_lifecycle.py")))
        cls.fixtures["LifecycleTest"].prepare_fixtures(cls)

    def setUp(self):
        self.f = self.fixtures["LifecycleTest"]()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.f.use_prefix(type(self.f).start)

    def deliver(self, *, failed_acceptance=False):
        f = self.f
        f.plan_round()
        f.stage("develop", f.code(value=str(f.round)))
        f.stage("pre", self.fixtures["PASS"])
        report = f.observations()
        report["milestones"] = [
            dict(kind="deployment", environment="隔离发布", actual=f"已部署 v{f.round}", verdict="pass"),
            dict(kind="acceptance", environment="隔离验收", actual=self.fixtures["CASE"]["expected"], verdict="pass")]
        if failed_acceptance:
            report["milestones"][1].update(actual="列表仍显示待审", verdict="fail")
        f.stage("test", report)
        return {"testing": report["observations"][0], **{m["kind"]: m for m in report["milestones"]}}

    def resume(self, expected="paused"):
        before = self.f.snapshot()
        info = self.f.cmd("resume", "T1")
        self.assertEqual(self.f.snapshot(), before)
        self.assertEqual(info["gate"]["status"], expected)
        self.assertIn("历史", info["status"]["basis"])
        if expected == "paused":
            self.assertNotIn("归档", info["gate"]["next"])
            self.assertNotIn("选择归档", info["status"]["next"])
        return info

    def test_split_resume_requires_each_original_and_lead_confirmation(self):
        f = self.f
        f.split_round()
        opened = f.dispatch("T1", "develop", request="front", data={**self.fixtures["SPLIT"], "part": "front"})
        f.part_writer(opened, f.code("front"))
        f.part_ack("front")
        partial = self.resume("verified")["gate"]
        self.assertIn("待实现", partial["next"])
        self.assertIn("back", partial["next"])
        f.file("front.py", "changed")
        self.assertIn("front.py", self.resume()["gate"]["reason"])
        f.code("front")
        second = f.dispatch("T1", "develop", request="back", data={"part": "back"})
        f.part_writer(second, f.code("back"))
        original = f.part_ack("back")
        waiting = self.resume("verified")["gate"]
        self.assertIn("汇总", waiting["next"])
        self.assertNotEqual(waiting["development"], "已有实现")
        f.part_summary(original)
        self.assertEqual(self.resume("verified")["gate"]["development"], "已有实现")
        f.events.pop("writer-front")
        self.assertEqual(self.resume()["gate"]["development"], "待复验")

    def test_resume_checks_only_latest_delivery_and_does_not_authorize_actions(self):
        old = self.deliver()
        self.f.round = 2
        current = self.deliver()
        self.f.file(old["testing"]["source"], "{}")
        result = self.resume("verified")
        self.assertLess(list(result).index("gate"), list(result).index("task"))
        self.assertEqual([rd["round"] for rd in result["task"]["rounds"]], [1, 2])
        self.assertEqual(result["gate"]["round"], 2)
        self.assertIn("授权", result["gate"]["basis"])
        self.assertTrue(all(result["gate"][key] == "已通过" for key in current))
        self.assertEqual(result["status"]["status"], "delivered")
        self.assertIn("gate.next", result["status"]["next"])

    def test_resume_rechecks_each_original_separately_even_when_more_than_one_changed(self):
        records = self.deliver()
        prior = self.resume("verified")
        for keys in (("acceptance",), ("deployment",), ("testing",), ("deployment", "testing"), tuple(records)):
            with self.subTest(keys=keys):
                paths = [self.f.root / records[key]["source"] for key in keys]
                saved = {path: path.read_bytes() for path in paths}
                for path in paths:
                    path.write_bytes(b"{}")
                result = self.resume()
                self.assertEqual(result["status"], prior["status"])
                for key in records:
                    self.assertEqual(result["gate"][key], "待复验" if key in keys else "已通过")
                self.assertIn("复验", result["gate"]["next"])
                for path, value in saved.items():
                    self.assertIn(path.name, result["gate"]["reason"])
                    path.write_bytes(value)
                self.assertEqual(self.resume("verified"), prior)

    def test_resume_before_delivery_rechecks_the_same_stages_as_the_next_dispatch(self):
        f = self.f
        f.params["integration"] = "required"
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", self.fixtures["PASS"])
        reviewer = f.threads["t" + str(f.n)]
        with patch.dict(reviewer, answer={}):
            self.assertIn("联调前代码审核", self.resume()["gate"]["reason"])
            with self.assertRaisesRegex(ValueError, "回执"):
                f.dispatch("T1", "integration", request="blocked")
        result = f.observations()
        f.stage("integration", result)
        path = f.root / result["observations"][0]["source"]
        original = path.read_bytes()
        for stage in ("post", "test"):
            with self.subTest(next_stage=stage):
                before = self.resume("verified")
                path.write_bytes(b"{}")
                paused = self.resume()
                self.assertEqual(paused["status"], before["status"])
                self.assertIn(path.name, paused["gate"]["reason"])
                self.assertIn("联调", paused["gate"]["reason"])
                self.assertIn("复验", paused["gate"]["next"])
                with self.assertRaisesRegex(ValueError, "联调"):
                    f.dispatch("T1", stage, request="blocked")
                path.write_bytes(original)
                self.assertEqual(self.resume("verified"), before)
                if stage == "post":
                    f.stage(stage, self.fixtures["PASS"])
                    with patch.dict(f.threads["t" + str(f.n)], answer={}):
                        self.assertIn("联调后代码审核", self.resume()["gate"]["reason"])
                else:
                    f.stage(stage, f.observations())
        self.assertEqual(self.resume("verified")["gate"]["testing"], "已通过")

    def test_resume_stale_implementation_or_integration_cannot_credit_downstream_records(self):
        f = self.f
        f.params["integration"] = "required"
        f.plan_round()
        f.deliver()
        rd = f.model()["tasks"][0]["rounds"][-1]
        integration = f.tools["life"]["latest"](rd["reviews"], "integration")
        f.file(integration["report"]["observations"][0]["source"], "{}")
        gate = self.resume()["gate"]
        self.assertEqual((gate["testing"], gate["deployment"], gate["acceptance"]), ("待复验", "未记录", "未记录"))
        self.assertIn("联调", gate["reason"])
        f.file("T1.py", "version = 2")
        gate = self.resume()["gate"]
        self.assertEqual((gate["development"], gate["testing"]), ("待复验", "待复验"))
        self.assertIn("T1.py", gate["reason"])

    def test_resume_does_not_read_implementation_or_test_evidence_after_revocation(self):
        records = self.deliver()
        forbidden = {entry["source"] for entry in records.values()}
        original = os.open

        def guarded(path, *args, **kwargs):
            self.assertNotIn(Path(path).name, forbidden)
            return original(path, *args, **kwargs)

        with patch.object(os, "open", guarded):
            author = self.f.threads["t" + str(self.f.n)]
            with patch.dict(author, answer={}):
                invalid = self.resume()["gate"]
                self.assertIn("回执", invalid["reason"])
                self.assertTrue(all(invalid[key] == "待复验" for key in records))
            forbidden.add("T1.py")
            checks = []

            def revoke(project, sentence, **kwargs):
                if sentence.startswith("确认按方案开工 "):
                    checks.append(sentence)
                    if len(checks) == 2:
                        self.f.auth.clear()
                return self.f.decision(project, sentence, **kwargs)

            with patch.dict(self.f.host, require_decision=revoke):
                self.assertIn("本人决定", self.resume()["gate"]["reason"])
            info = self.resume()
        self.assertIn("本人决定", info["gate"]["reason"])
        self.assertIn("本人决定", info["gate"]["next"])
        for key in records:
            self.assertNotEqual(info["gate"][key], "已通过")
            self.assertEqual(info["status"][key], "已通过")

    def test_resume_keeps_a_real_acceptance_failure_distinct_from_missing_deployment(self):
        records = self.deliver(failed_acceptance=True)
        self.assertEqual(self.resume("verified")["gate"]["acceptance"], "未通过")
        (self.f.root / records["deployment"]["source"]).unlink()
        result = self.resume()
        gate = result["gate"]
        self.assertEqual((gate["testing"], gate["deployment"], gate["acceptance"]), ("已通过", "待复验", "未通过"))
        self.assertEqual(result["status"]["acceptance"], "未通过")
        self.f.file(records["acceptance"]["source"], "{}")
        stale = self.resume()
        self.assertEqual(stale["gate"]["acceptance"], "待复验")
        self.assertEqual(stale["status"]["acceptance"], "未通过")

    def test_resume_keeps_a_failed_test_and_its_original_issue(self):
        f = self.f
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", self.fixtures["PASS"])
        report = {**f.observations(), **f.defect("B1")}
        expected = self.fixtures["WITHDRAWN"]
        report["observations"][0].update(verdict="fail", **self.fixtures["outcome"](expected, dict(expected, 通知次数=2)))
        f.stage("test", report)
        info = self.resume()
        self.assertEqual(info["gate"]["testing"], "未通过")
        self.assertIn("缺陷", info["gate"]["next"])
        self.assertEqual(info["task"]["bugs"][0]["id"], "B1")

    def test_pre_review_failure_keeps_its_own_evidence(self):
        self.check_failure_source("pre")

    def test_integration_failure_keeps_its_own_evidence(self):
        self.check_failure_source("integration")

    def test_post_review_failure_keeps_its_own_evidence(self):
        self.check_failure_source("post")

    def test_test_failure_keeps_its_own_evidence(self):
        self.check_failure_source("test")

    def check_failure_source(self, stage):
        f = self.f
        f.params["integration"] = "required"
        f.plan_round()
        f.stage("develop", f.code())
        for prior in ("pre", "integration", "post", "test"):
            if prior == stage:
                break
            f.stage(prior, f.observations() if prior == "integration" else self.fixtures["PASS"])
        failure = f.defect("B1")
        source = f.file("bug-source.txt", "未执行回读")
        failure["bugs"][0].update(source)
        if stage in ("integration", "test"):
            failure["observations"] = f.observations()["observations"]
            failure["observations"][0].update(verdict="fail", **self.fixtures["outcome"](
                self.fixtures["WITHDRAWN"], self.fixtures["DENIED"]))
        f.stage(stage, failure)
        before = self.resume()
        self.assertEqual(before["status"]["status"], "blocked")
        self.assertEqual(before["task"]["bugs"][0]["status"], "open")
        self.assertIn("缺陷范围", before["gate"]["next"])
        path = f.root / source["source"]
        for missing in (False, True):
            with self.subTest(missing=missing):
                if missing:
                    path.unlink()
                else:
                    path.write_text("记录已变", encoding="utf8")
                result = self.resume()
                self.assertEqual(result["status"], before["status"])
                self.assertEqual(result["task"], before["task"])
                gate = result["gate"]
                for label in (f.tools["life"]["CHECKS"][stage], "B1", path.name):
                    self.assertIn(label, gate["reason"])
                self.assertIn("补齐原件", gate["next"])
                self.assertIn("复验", gate["next"])
                if stage == "test":
                    self.assertEqual(gate["testing"], "未通过")
                f.reject("dispatch", "T1", "fix", "--round", 1, "--request", "fix", "--action", "open",
                         "--bug", "B1", message="bug-source.txt")
                f.file(path.name, "未执行回读")
                self.assertEqual(self.resume(), before)


def load_tests(loader, tests, pattern):
    from suite_workers import isolated
    return isolated(tests, __name__)


if __name__ == "__main__":
    unittest.main()
