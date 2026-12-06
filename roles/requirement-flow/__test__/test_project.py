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


SCRIPT = Path(__file__).resolve().parents[1] / "skills/requirement-flow/scripts/project.py"


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.card = self.root / ".requirements/panorama"

    def cmd(self, *args, error=None):
        run = subprocess.run([sys.executable, "-B", str(SCRIPT), "--project", str(self.root), *args],
                             text=True, encoding="utf8", capture_output=True)
        if error:
            self.assertEqual(run.returncode, 1, run.stdout)
            self.assertIn(error, run.stderr)
            return
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def model(self):
        return json.loads((self.card / "model.json").read_text(encoding="utf8"))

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
        command = [sys.executable, "-B", str(SCRIPT), "--project", str(root)]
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
        page = self.card / "handbook.html"
        current = page.read_bytes()
        previous = run_path(str(SCRIPT.with_name("project_view.py")))["render"](model, offline_notice=False).encode()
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
        self.cmd("check")
        page = (self.card / "handbook.html").read_text(encoding="utf8")
        canonical = json.dumps(self.model(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertIn(sha256(canonical.encode()).hexdigest(), page)
        self.assertIn('id="' + repeated["handbook"].split("#")[-1] + '"', page)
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
        self.cmd("requirement", "--id", first["id"], "--revision", "1", "--title", "规则", "--detail", "v2",
                 "--source", "决定")
        self.cmd("requirement", "--id", first["id"], "--revision", "1", "--title", "规则", "--detail", "v3",
                 "--source", "决定", error="修订冲突")
        self.cmd("check")


if __name__ == "__main__":
    unittest.main()
