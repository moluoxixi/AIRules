"""End-to-end regressions for the decision, source and independent evidence boundaries."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import unittest

from test_lifecycle import LifecycleFixture, PASS, CASE, DENIED, WITHDRAWN, brief, outcome


class VerificationTest(LifecycleFixture):
    def planned(self):
        terms = self.terms(stop="plan", counterexamples=["跨店拒绝"], proposals=[],
                           expectations={CASE["rule"]: brief(WITHDRAWN), "跨店拒绝": brief(DENIED)})
        self.approved("open", "--key", "T1", "--title", "撤回", "--source", "spec.md", data=terms)
        args = "prepare", "T1", "--round", 1
        plan = dict(self.params, files=["T1.py"], inputs=["spec.md"], steps="读回待审", rollback="恢复旧入口")
        for field in ("files", "inputs", "rollback"):
            self.reject(*args, data={k: v for k, v in plan.items() if k != field})
        result = self.cmd(*args, data=plan)
        self.assertEqual((result["planning"], list(result["verification"]), result["status"]), ([], [], "planned"))
        self.assertEqual(result["plan"]["examples"], list(terms["expectations"]))
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "planned")
        self.reject("approve", "T1", "both", "--round", 1)
        self.reject("submit", "T1", "--round", 1, data={})
        self.assertEqual(self.n, 0)
        self.assertFalse((self.root / "T1.py").exists())
        return self.terms(goal="关闭后拒绝撤回", acceptance=["关闭后拒绝"], counterexamples=["跨店拒绝"],
                          delta=dict(decisions=["已关闭不得撤回"], invalidated=[CASE["rule"]],
                                     retained={"跨店拒绝": "权限规则未改变"}, risks=["同步延迟"], steps="关闭状态先拒绝"))

    def test_plan_delta_reuses_only_reviewed_examples(self):
        terms = self.planned()
        self.reject("link", "T1", "--preview", data=dict(terms, delta=dict(terms["delta"], invalidated=[])))
        linked = self.approved("link", "T1", data=terms)
        self.round = 2
        self.target = self.model()["tasks"][0]["drafts"][-1]
        args = "prepare", "T1", "--round", self.round
        self.reject(*args, data=self.params)
        report = self.goal_review()
        report["goal"].update(delta=linked["delta"], impact="full")
        opened = self.stage("requirements", report)
        self.assertEqual(opened["delta"], linked["delta"])
        self.assertEqual(opened["previousPlan"]["rollback"], "恢复旧入口")
        self.reject(*args, data=dict(self.params, files=["unreviewed.py"]))
        prepared = self.cmd(*args, data=self.params)
        self.assertEqual(prepared["planning"], [])
        self.assertEqual([row["rule"] for row in prepared["criteria"]], ["关闭后拒绝", "跨店拒绝"])
        self.assertEqual(self.n, 1)
        self.cmd("approve", "T1", "both", "--round", 2)
        self.cmd("submit", "T1", "--round", 2, data=dict(self.code(), selfTest=self.proof))
        self.stage("pre", dict(PASS, risks=[]))
        observations = [{**self.observations()["observations"][0], "case": row["id"],
                         **outcome(self.tools["life"]["dispatcher"]()["assertions"]["stated"](row["expected"]))}
                        for row in prepared["criteria"]]
        self.stage("test", dict(PASS, observations=observations, untested=[]))
        self.assertTrue(self.cmd("resume", "T1")["gate"]["deliveryVerified"])

    def test_plan_rejects_stale_inputs_and_unreviewed_extension(self):
        terms = self.planned()
        self.file("T1.py", "changed")
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "paused")
        self.reject("link", "T1", "--preview", data=terms)
        (self.root / "T1.py").unlink()
        more = self.terms(proposals=[], counterexamples=["跨店拒绝"])
        self.reject("link", "T1", "--preview", data=more)
        authorized = dict(more, delta=dict(decisions=["允许实施"], invalidated=[], risks=[],
                                          retained={CASE["rule"]: "业务不变", "跨店拒绝": "权限不变"}))
        linked = self.approved("link", "T1", data=authorized)
        self.round = 2
        self.target = self.model()["tasks"][0]["drafts"][-1]
        report = self.goal_review()
        report["goal"].update(delta=linked["delta"])
        report["goal"]["expectations"]["跨店拒绝"] = brief(WITHDRAWN)
        self.stage("requirements", report)
        self.reject("prepare", "T1", "--round", 2, data=self.params, message="保留样例")

    def test_plain_language_plan_and_authorization_only_still_need_delta_review(self):
        terms = self.terms(stop="plan", counterexamples=["跨店拒绝"])
        self.approved("open", "--key", "T1", "--title", "撤回", "--source", "spec.md", data=terms)
        plan = dict(self.params, files=["T1.py"], inputs=[], steps="读回本人待审", rollback="恢复旧入口")
        self.cmd("prepare", "T1", "--round", 1, data=plan)
        self.assertEqual(self.cmd("resume", "T1")["gate"]["status"], "planned")
        delta = dict(decisions=["同意开发"], invalidated=[], risks=[],
                     retained={CASE["rule"]: "原条件未变", "跨店拒绝": "权限不变"})
        linked = self.approved("link", "T1", data=dict(terms, stop="delivery", delta=delta))
        self.target = self.model()["tasks"][0]["drafts"][-1]
        self.round = 2
        self.reject("prepare", "T1", "--round", 2, data=self.params)
        report = self.goal_review()
        report["goal"]["delta"] = linked["delta"]
        self.stage("requirements", report)
        result = self.cmd("prepare", "T1", "--round", 2, data=self.params)
        self.assertEqual((result["planning"], self.n), ([], 1))
        self.assertEqual(self.model()["tasks"][0]["rounds"][-1]["plan"]["detail"], plan["steps"])

    def extended_query(self):
        original = ["查跨夜至 00:01", "查恰好结束于 00:00"]
        return self.terms(goal="查询增加节假日条件", impact="query", acceptance=[original[0], "仅节假日"],
                          counterexamples=[original[1]], proposals=[],
                          delta=dict(decisions=["新增可选节假日条件"], invalidated=[], risks=["旧报表仍按自然日查询"],
                                     retained={rule: "不传条件时交集定义不变" for rule in original},
                                     steps="保留原查询，核对报表的默认行为"))

    def review_extension(self, terms):
        linked = self.approved("link", "T1", data=terms)
        self.round += 1
        self.params = {k: self.params[k] for k in ("scope", "reason", "environment")}
        self.target = self.model()["tasks"][0]["drafts"][-1]
        report = self.goal_review()
        report["goal"].update(delta=linked["delta"], impact="query", coverage={"仅节假日": "当日两班均为节假日"},
                              expectations={"仅节假日": "数量：2"})
        return report

    def test_delivered_delta_reviews_only_the_change_and_runs_complete_regression(self):
        self.owner_query()
        self.stage("pre", PASS)
        self.stage("test", self.query_report())
        prior = self.model()["tasks"][0]["rounds"][0]
        (self.root / "reports").mkdir()
        self.file("reports/summary.py", "from T1 import withdraw")
        report = self.review_extension(self.extended_query())
        self.reject("prepare", "T1", "--round", 2, data=self.params)
        opened = self.stage("requirements", report)
        self.assertEqual(opened["reviewRules"], ["仅节假日"])
        self.assertEqual(opened["retainedCases"], prior["cases"]["cases"])
        self.assertEqual(opened["previousDelivery"], prior["delivery"])
        self.reject("prepare", "T1", "--round", 2, data=dict(self.params, files=["extra.py"]))
        prepared = self.cmd("prepare", "T1", "--round", 2, data=self.params)
        self.assertEqual(self.n, 3)
        self.assertEqual(prepared["planning"], [])
        self.assertIn("reports/summary.py", prepared["inputs"])
        cases = {c["rule"]: c for c in prepared["criteria"]}
        for old in prior["cases"]["cases"]:
            self.assertEqual(cases[old["rule"]], old)
        self.assertEqual(cases["仅节假日"]["expected"], "数量：2")
        self.cmd("approve", "T1", "both", "--round", 2)
        result = self.cmd("submit", "T1", "--round", 2, data=dict(self.code(value="extended"), selfTest=self.proof))
        self.assertEqual(list(result["verification"]), ["pre", "test"])
        with self.assertRaisesRegex(ValueError, "代码审核"):
            self.dispatch("T1", "test", request="early")
        self.stage("pre", PASS)
        checked = self.query_report()
        checked["observations"].append(dict(checked["observations"][0], case=cases["仅节假日"]["id"],
                                             input="两班", **outcome({"数量": 2})))
        self.stage("test", checked)
        self.assertTrue(self.cmd("resume", "T1")["gate"]["deliveryVerified"])
        self.assertEqual(self.model()["tasks"][0]["rounds"][0], prior)
        changed = self.extended_query()
        changed["delta"].update(decisions=["调整节假日口径"], invalidated=["仅节假日"])
        self.stage("requirements", self.review_extension(changed))
        third = self.cmd("prepare", "T1", "--round", 3, data=self.params)
        self.assertEqual(third["criteria"], prepared["criteria"])
        self.file("reports/summary.py", "changed")
        self.reject("approve", "T1", "both", "--round", 3, message="原件已变化")

    def test_delivered_delta_pins_prior_unchanged_files_until_authorized_start(self):
        self.file("calendar.py", "holidays = []")
        self.params["inputs"] = ["calendar.py"]
        self.owner_query()
        self.stage("pre", PASS)
        self.stage("test", self.query_report())
        terms = self.extended_query()
        terms["delta"].update(files=["feature.py"], inputs=["spec.md"])
        self.stage("requirements", self.review_extension(terms))
        prepared = self.cmd("prepare", "T1", "--round", 2, data=self.params)
        self.assertEqual(set(prepared["inputs"]), {"spec.md", "calendar.py", "T1.py"})
        self.assertEqual(self.model()["tasks"][0]["rounds"][1]["files"], ["feature.py"])
        rd = self.model()["tasks"][0]["rounds"][0]
        obs = rd["reviews"][-1]["report"]["observations"][0]
        path = self.root / obs["source"]
        raw = path.read_bytes()
        path.write_text("{}")
        self.reject("approve", "T1", "both", "--round", 2)
        path.write_bytes(raw)
        self.cmd("approve", "T1", "both", "--round", 2)

    def test_delivered_delta_checks_actual_delivery_and_original_files(self):
        self.owner_query()
        self.stage("pre", PASS)
        terms = self.extended_query()
        self.reject("link", "T1", "--preview", data=terms)
        self.stage("test", self.query_report())
        rd = self.model()["tasks"][0]["rounds"][0]
        source = self.root / rd["reviews"][-1]["report"]["observations"][0]["source"]
        original = source.read_bytes()
        source.write_text("{}")
        self.reject("link", "T1", "--preview", data=terms)
        source.write_bytes(original)
        self.reject("link", "T1", "--preview", data=dict(terms, environment="其他环境"))
        report = self.review_extension(terms)
        self.stage("requirements", report)
        source.write_text("{}")
        self.reject("prepare", "T1", "--round", 2, data=self.params)
        source.write_bytes(original)
        self.file("T1.py", "not the delivered implementation")
        self.reject("prepare", "T1", "--round", 2, data=self.params)

    def test_delivered_delta_cannot_change_retained_results_or_omit_new_rules(self):
        self.owner_query()
        self.stage("pre", PASS)
        self.stage("test", self.query_report())
        report = self.review_extension(self.extended_query())
        reader = self.tools["life"]["intents"]()["check_goal"]
        task = self.model()["tasks"][0]
        goal = report["goal"]
        rejected = dict(goal, verdict="fail", issues=["新增条件缺少依据"])
        del rejected["expectations"]
        reader(self.model(), dict(report, goal=rejected), self.target, task["intent"], submitting=True)
        for changes in ({"expectations": {}}, {"coverage": {}}, {"delta": "wrong"},
                        {"expectations": {**goal["expectations"], "查跨夜至 00:01": "数量：9"}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                reader(self.model(), dict(report, goal=dict(goal, **changes)), self.target, task["intent"], submitting=True)
        self.stage("requirements", report)
        prepared = self.cmd("prepare", "T1", "--round", 2, data=self.params)
        self.assertEqual(len(prepared["criteria"]), 3)

    def reviewed_query(self):
        self.read_only_goal()
        before = "def filter_rows(rows, day):\n    return [x for x in rows if x['end'] >= day]\n"
        self.file("filters.py", before)
        def git(*args):
            subprocess.run(["git", "-c", "user.name=Tests", "-c", "user.email=tests@example.invalid",
                            *args], cwd=self.root, check=True, capture_output=True)
        git("init", "-q")
        git("add", "-f", "--", *[f.name for f in self.root.iterdir() if f.is_file()])
        git("commit", "-qm", "base")
        self.cmd("prepare", "T1", "--round", 1, data=dict(self.params, steps="仅修正区间端点", files=["filters.py"]))
        self.cmd("approve", "T1", "both", "--round", 1)
        self.assertTrue(self.model()["tasks"][0]["rounds"][0]["queryBase"])
        return git, before

    def test_reviewed_query_skips_pre_only_for_proven_filter_diff(self):
        git, before = self.reviewed_query()
        changed = before.replace(">=", ">")
        report = dict(candidate="new", files=[self.file("filters.py", changed)], selfTest=self.proof,
                      before="端点重复", after="按区间交集", interface="不变", data="不写入", methods="filter_rows", choices="开区间")
        submitted = self.cmd("submit", "T1", "--round", 1, data=report)
        self.assertEqual(list(submitted["verification"]), ["test"])
        self.stage("test", self.query_report())
        self.assertTrue(self.cmd("resume", "T1")["gate"]["deliveryVerified"])
        self.file("other.py", "save()")
        git("add", "other.py")
        self.assertFalse(self.cmd("resume", "T1")["gate"]["deliveryVerified"])

    def test_query_diff_checks_both_sides_and_unreported_files(self):
        git, before = self.reviewed_query()
        for changed in (before.replace("return", "db.save()\n    return"), before.replace("rows, day", "rows, day=5"),
                        before.replace("end", "permission"), before.replace("return", "global cache\n    cache = rows\n    return"),
                        before.replace("end", "unrelated")):
            report = dict(candidate="new", files=[self.file("filters.py", changed)], selfTest=self.proof,
                          before="原版", after="只读", interface="不变", data="不变", methods="filter_rows", choices="按原样")
            result = self.cmd("submit", "T1", "--round", 1, "--preview", data=report)
            self.assertIn("pre", result["selected"]["verification"])
        self.file("other.py", "save()")
        git("add", "other.py")
        report["files"] = [self.file("filters.py", before.replace(">=", ">"))]
        result = self.cmd("submit", "T1", "--round", 1, data=report)
        self.assertIn("pre", result["verification"])
        with self.assertRaisesRegex(ValueError, "代码审核"):
            self.dispatch("T1", "test", request="early")

    def risky_review(self):
        self.owner_query()
        risks = [dict(id="unsettled" + str(i), case="R1", scope="PC", requires="downstream",
                      reason="只能在独立隔离环境读取报表", input="报表复核" + str(i), expected="数量：1")
                 for i in (1, 2)]
        self.stage("pre", dict(PASS, risks=risks))
        return risks

    def test_pre_distinguishes_negation_and_exclusions_from_unverified_work(self):
        reader = self.tools["life"]["dispatcher"]()["review_risks"]
        rd = {"proofVersion": 2}
        for basis in ("无缺证或待验风险", "单端前审无缺证或待验风险，后续按计划独立验收。",
                      "本次未覆盖范围外的历史交易回放", "范围外的线上发布未测试", "未发现待验证的风险",
                      "没有发现任何待验证项", "未发现缺证、待验或未覆盖风险", "No unverified risks.",
                      "Out-of-scope checks not tested."):
            with self.subTest(basis=basis):
                self.assertEqual(reader(rd, dict(PASS, basis=basis, risks=[], untested=[])), {})
        for basis in ("权限风险待实测", "无缺证或待验风险，但写入回滚未测试", "范围外的回放未测。权限待下游验证",
                      "范围内的并发写入未覆盖", "未验证跨端提示", "Audit recovery not verified",
                      "Out of scope. Audit recovery not verified.", "历史回放在范围外而权限未验证"):
            with self.subTest(basis=basis), self.assertRaises(ValueError):
                reader(rd, dict(PASS, basis=basis, risks=[]))
        for pending in (["权限未验证"], "无", None, {}):
            with self.subTest(pending=pending), self.assertRaises(ValueError):
                reader(rd, dict(PASS, basis="无待验风险", risks=[], untested=pending))

    def test_pre_requires_explicit_risks_and_returns_reproduced_failures(self):
        self.owner_query()
        reader = self.tools["life"]["dispatcher"]()["review_risks"]
        rd = self.model()["tasks"][0]["rounds"][0]
        for report in (PASS, dict(PASS, risks=[], basis="权限风险待实测"), dict(PASS, risks=[{}]),
                       dict(PASS, risks=[], probes=[dict(self.proof, verdict="fail")])):
            with self.assertRaises(ValueError):
                reader(rd, report)
        failed = dict(self.defect("B1"), probes=[dict(self.proof, verdict="fail")], risks=[])
        self.stage("pre", failed)
        self.assertEqual(self.model()["tasks"][0]["bugs"][0]["status"], "open")
        self.assertFalse(self.cmd("resume", "T1")["gate"]["deliveryVerified"])
        with self.assertRaises(ValueError):
            self.dispatch("T1", "test", request="early")

    def test_blind_gate_rejects_single_result_and_leaks_no_pending_list(self):
        self.risky_review()
        opened = self.create("T1", "test", self.query_report())
        self.assertIn("blindTemplate", opened)
        self.assertNotIn("unsettled", json.dumps(opened))
        with self.assertRaisesRegex(ValueError, "盲探"):
            self.dispatch("T1", "test", action="collect")
        with self.assertRaisesRegex(ValueError, "盲探"):
            self.dispatch("T1", "test", action="blind")
        self.assertFalse(self.cmd("resume", "T1")["gate"]["deliveryVerified"])

    def test_unlock_needs_host_original_then_every_actual_readback_and_rechecks_both_turns(self):
        risks = self.risky_review()
        measured = self.query_report()
        measured["observations"].append(dict(measured["observations"][0], input="同步后重查", exploratory=True))
        opened = self.create("T1", "test", measured)
        worker = "t" + str(self.n)
        actor = self.threads[worker]
        final = actor.pop("answer")
        report = final["report"]
        original = report["observations"][-1]
        blind = opened["blindTemplate"]
        blind["report"]["observationFiles"] = [{k: original[k] for k in ("source", "sha256")}]
        with self.assertRaises(ValueError):
            self.dispatch("T1", "test", action="blind", data=blind)
        self.events[worker] = [("first", dict(type="agentMessage", id="before", phase="final_answer",
                                             text=self.tools["life"]["canonical"](blind)))]
        with self.assertRaises(ValueError):
            self.dispatch("T1", "test", action="blind", more=("--preview",))
        locked = self.dispatch("T1", "test", action="collect")
        self.assertEqual((locked["effect"], locked["risks"], locked["targets"]), ("verify-risks", risks, [worker]))
        self.assertEqual(locked["unlock"], self.dispatch("T1", "test", action="blind")["unlock"])
        self.assertFalse(self.cmd("resume", "T1")["gate"]["deliveryVerified"])
        task = self.model()["tasks"][0]
        def close(risk, **changes):
            obs = dict(original, riskId=risk["id"], input=risk["input"], unlock=locked["unlock"],
                       at=datetime.now(timezone.utc).isoformat())
            obs.update(changes)
            doc = self.tools["life"]["dispatcher"]()["observation_document"](task, task["rounds"][0], final, obs)
            obs.update(self.file("close-" + risk["id"] + ".json", json.dumps(doc)))
            return obs
        actor["answer"] = final
        rows = report["observations"]
        for bad in ([], [close(risks[0])], [close(risks[0]), close(risks[0])]):
            report["observations"] = rows + bad
            with self.assertRaises(ValueError):
                self.dispatch("T1", "test", action="collect")
        for changes in (dict(unlock="wrong"), dict(at=original["at"]), dict(mode="mock"),
                        dict(input="其他输入"), dict(readback="数量：0")):
            report["observations"] = rows + [close(risks[0]), close(risks[1], **changes)]
            with self.assertRaises(ValueError):
                self.dispatch("T1", "test", action="collect")
        report["observations"] = rows + [close(r) for r in risks]
        self.dispatch("T1", "test", action="collect")
        def verified():
            return self.cmd("resume", "T1")["gate"]["deliveryVerified"]
        self.assertTrue(verified())
        events = self.events.pop(worker)
        self.assertFalse(verified())
        self.events[worker] = events
        for name in (original["source"], "close-unsettled1.json"):
            path = self.root / name
            saved = path.read_bytes()
            path.write_text("{}")
            self.assertFalse(verified())
            path.write_bytes(saved)
            self.assertTrue(verified())

    def test_replay_binds_contract_and_candidate_not_model_counter(self):
        self.owner_query()
        self.stage("pre", PASS)
        opened = self.create("T1", "test", self.query_report())
        packet = opened["packet"]
        args = ("replay", "T1", "--request", opened["request"]["id"], "--candidate-key", packet["candidateKey"],
                "--contract-key", packet["contractKey"])
        command = [sys.executable, "-B", str(Path(__file__).resolve().parents[1] /
                   "skills/requirement-flow/scripts/project.py"), "--project", str(self.root), *args]
        before = subprocess.check_output(command)
        self.assertEqual(packet, json.loads(before))
        previous = self.model()["revision"]
        self.dispatch("T1", "test", action="collect")
        self.assertGreater(self.model()["revision"], previous)
        self.assertEqual(before, subprocess.check_output(command))
        raw = self.threads["t" + str(self.n)]["answer"]["report"]["observations"][0]["source"]
        self.assertEqual(json.loads((self.root / raw).read_text())["contractKey"], packet["contractKey"])
        self.reject(*args[:-1], "0" * 64, message="摘要")
        self.reject(*args[:-3], "0" * 64, *args[-2:], message="摘要")
        self.file(raw, "{}")
        self.reject(*args, message="原件")

    def test_static_callers_follow_packages_reexports_and_cycles_without_expanding_writes(self):
        sources = {"front.py": "from .lib import core", "neighbor.py": "from . import front",
                   "lib/core.py": "from .view import show", "lib/view.py": "from .core import run",
                   "tools/daily.py": "from lib import view as v", "src/task.py": "import lib.core as m",
                   "src/run.py": "from tools.daily import main", "unused.py": "x = 'import lib.core'",
                   "web/net/index.ts": "export const send=0", "ui/a.ts": "export { send } from '../web/net'",
                   "worker/b.mjs": "import '../ui/a.js'", "unused.js": "// import './ui/a.js'\nconst f=\"import './ui/a'\""}
        for name, content in sources.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            self.file(name, content)
        write = ["lib/core.py", "web/net/index.ts"]
        inputs = self.tools["life"]["verification_inputs"](self.root, write, ["spec.md"])
        self.assertEqual({row["source"] for row in inputs},
                         (sources.keys() - set(write) - {"unused.py", "unused.js"}) | {"spec.md"})
        self.file("worker/b.mjs", "changed")
        with self.assertRaisesRegex(ValueError, "原件已变化"):
            self.tools["life"]["evidence"](self.root, next(r for r in inputs if r["source"] == "worker/b.mjs"))


if __name__ == "__main__":
    unittest.main()
