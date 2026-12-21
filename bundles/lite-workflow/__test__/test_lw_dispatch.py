"""D5-07. Simulated verified host observations, without native thread creation."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


transition = run_path(str(Path(__file__).resolve().parents[1] /
                          "skills/requirement-flow/scripts/dispatch.py"))["transition"]
OPEN = dict(owner="pm", main="main", role="lw-pm-review", via="direct")
CREATED = dict(executor="reviewer", parent="pm", isolation="fork_turns=none")
RECEIPT = dict(thread="reviewer", parent="pm", turn="turn1", item="item1", sha256="a" * 64)
ACK = dict(by="pm", sha256=RECEIPT["sha256"], proof="ack1")


class DelegationTests(unittest.TestCase):
    def setUp(self):
        self.records = {}
        self.scope = dict(task="T01", stage="requirements", version="b" * 64, round_no=1)

    def event(self, action, request="q1", **data):
        before = deepcopy(self.records)
        result = transition(self.records, **self.scope, action=action, request=request,
                            data=dict(at="2026-12-12T12:00:00+08:00", **data))
        self.assertEqual(self.records, before)
        self.records = result["records"]
        return result

    def test_no_second_dispatch_on_timeout_unknown_capacity_or_recovery(self):
        self.assertEqual(self.event("open", **OPEN)["effect"], "create")
        for action in ("unknown", "inspect", "unknown"):
            self.assertEqual(self.event(action)["effect"], "lookup")
        for request in ("q1", "q2"):
            repeat = self.event("open", request, **OPEN)
            self.assertEqual(repeat["effect"], "lookup")
            self.assertEqual(repeat["request"]["id"], "q1")
        self.assertRaises(ValueError, self.event, "proxy")
        self.assertRaises(ValueError, self.event, "uncreated", dispatcher="pm", proof="")
        self.assertRaises(ValueError, self.event, "uncreated", dispatcher="main", proof="other")
        self.assertEqual(self.event("created", **CREATED)["effect"], "lookup")
        self.assertRaises(ValueError, self.event, "uncreated", dispatcher="pm", proof="err")
        self.assertRaises(ValueError, self.event, "proxy")
        self.assertRaises(ValueError, self.event, "stopped", executor="reviewer", status="unknown", proof="p")
        self.assertEqual(self.event("unknown")["request"]["state"], "running")
        self.assertEqual(len(self.records), 1)

    def test_proxy_keeps_initiator_and_only_resends_unacknowledged_original(self):
        self.event("open", **OPEN)
        self.event("uncreated", dispatcher="pm", proof="disabled")
        saved = self.event("proxy")
        self.assertEqual(saved["effect"], "create")
        self.assertEqual((saved["request"]["owner"], saved["request"]["dispatcher"]), ("pm", "main"))
        self.assertEqual(self.event("proxy")["effect"], "lookup")
        self.assertRaises(ValueError, self.event, "uncreated", dispatcher="pm", proof="old")
        self.assertRaises(ValueError, self.event, "created", **CREATED)
        self.event("created", **dict(CREATED, parent="main", isolation="fork_context=false"))
        self.assertRaises(ValueError, self.event, "receipt", receipt=RECEIPT)
        receipt = dict(RECEIPT, parent="main")
        self.assertEqual(self.event("receipt", receipt=receipt)["targets"], ["pm", "main"])
        self.assertRaises(ValueError, self.event, "receipt", receipt=dict(receipt, item="unrelated"))
        self.assertRaises(ValueError, self.event, "ack", **dict(ACK, by="outsider"))
        self.assertRaises(ValueError, self.event, "ack", **dict(ACK, sha256="f" * 64))
        self.assertEqual(self.event("ack", **dict(ACK, by="main", proof="re-read"))["targets"], ["pm"])
        self.assertEqual(self.event("unknown")["effect"], "lookup")
        self.assertEqual(self.event("ack", **dict(ACK, by="main", proof="again"))["effect"], "relay")
        self.assertEqual(self.event("inspect")["targets"], ["pm"])
        self.assertEqual(self.event("receipt", receipt=receipt)["targets"], ["pm"])
        self.assertEqual(self.event("ack", **ACK)["effect"], "advance")
        before = deepcopy(self.records)
        self.assertEqual(self.event("ack", **ACK)["effect"], "ignore")
        self.assertEqual(self.event("open", "q2", **OPEN)["effect"], "ignore")
        self.assertEqual(self.records, before)
        self.assertEqual(self.records["q1"]["acks"]["main"]["proof"], "re-read")
        self.assertEqual(self.records["q1"]["state"], "done")

    def test_all_terminal_states_without_valid_receipt_allow_one_linked_review(self):
        for status in ("completed", "cancelled", "failed"):
            with self.subTest(status=status):
                self.records = {}
                self.event("open", **OPEN)
                self.event("created", **CREATED)
                reason = dict(executor="reviewer", status=status, proof="host-rechecked-no-valid-receipt")
                self.assertEqual(self.event("stopped", **reason)["effect"], "blocked")
                self.assertEqual(self.event("open", "q2", **OPEN)["effect"], "blocked")
                self.assertRaises(ValueError, self.event, "retry", "q2", previous="q1", progress="")
                retry = self.event("retry", "q2", previous="q1", progress="capacity restored")
                self.assertEqual(retry["effect"], "create")
                self.assertEqual(retry["request"]["dispatcher"], "main")
                self.assertEqual(retry["request"]["previous"], "q1")
                self.assertEqual(self.records["q1"]["next"], "q2")
                self.assertEqual(self.event("retry", "q3", previous="q1", progress="dup")["effect"], "lookup")
                self.assertEqual(self.event("receipt", receipt=RECEIPT)["effect"], "ignore")
                self.assertRaises(ValueError, self.event, "created", "q2", **dict(CREATED, parent="main"))
                self.event("created", "q2", **dict(CREATED, parent="main", executor="new"))
                self.event("stopped", "q2", **dict(reason, executor="new"))
                self.assertRaises(ValueError, self.event, "retry", "q3", previous="q2", progress="dup")
                self.assertEqual(len(self.records), 2)

    def test_result_from_any_stop_path_never_reopens_and_requires_both_acks(self):
        self.event("open", **OPEN)
        self.event("created", **CREATED)
        self.event("receipt", receipt=RECEIPT)
        for status in ("completed", "cancelled", "failed"):
            self.assertRaises(ValueError, self.event, "stopped", executor="reviewer", status=status, proof="x")
        self.assertEqual(self.event("ack", **ACK)["targets"], ["main"])
        self.assertEqual(self.event("ack", **dict(ACK, by="main"))["effect"], "advance")
        self.assertEqual(self.event("inspect")["effect"], "ignore")

    def test_incomplete_fix_requires_original_batch_and_no_duplicate_dispatch(self):
        self.scope["stage"] = "fix"
        setup = dict(OPEN, role="lw-bugfix", owner="main")
        self.event("open", **setup)
        self.event("created", **dict(CREATED, parent="main", executor="fixer"))
        self.assertEqual(self.event("inspect")["effect"], "lookup")
        self.event("stopped", executor="fixer", status="failed", proof="host stop")
        self.assertRaises(ValueError, self.event, "retry", "q2", previous="q1", progress="some writes")
        self.assertEqual(self.event("open", "q3", **setup)["effect"], "blocked")
        self.assertNotIn("budget", self.records["q1"])

    def test_only_a_partitioned_writer_can_resume_once_after_verified_interruption(self):
        self.scope["stage"] = "develop"
        for part in (None, "front"):
            self.records = {}
            self.event("open", owner="main", main="main", via="direct", role="lw-developer", part=part)
            self.event("created", **dict(CREATED, parent="main", executor="developer"))
            retry = dict(previous="q1", progress="verified")
            self.assertRaises(ValueError, self.event, "retry", "q2", **retry)
            self.event("stopped", executor="developer", status="failed", proof="verified stop")
            self.assertRaises(ValueError, self.event, "retry", "q2", **retry)
            self.records["q1"]["written"] = {"files": {"web/app.js": {"status": "missing"}}}
            if not part:
                self.assertRaises(ValueError, self.event, "retry", "q2", **retry)
                continue
            child = self.event("retry", "q2", **retry)
            self.assertEqual((child["effect"], child["request"]["part"]), ("create", part))
            self.assertEqual(self.event("receipt", receipt=RECEIPT)["effect"], "ignore")
            self.assertEqual(self.event("retry", "q3", **retry)["request"]["id"], "q2")
            self.event("created", "q2", **dict(CREATED, parent="main", executor="new"))
            self.event("stopped", "q2", executor="new", status="cancelled", proof="verified stop")
            self.assertRaises(ValueError, self.event, "retry", "q3", previous="q2", progress="again")

    def test_carry_requires_a_stopped_charged_fix_bound_to_the_confirmed_prior_request(self):
        self.scope["stage"] = "fix"
        self.event("open", **dict(OPEN, role="lw-bugfix", owner="main"))
        batch = {"index": 1, "round": 1, "bugs": ["B1"]}
        self.records["q1"]["batch"] = batch
        self.event("created", **dict(CREATED, parent="main", executor="fixer"))
        self.event("stopped", executor="fixer", status="failed", proof="terminal")
        self.scope["round_no"] = 2
        retry = dict(previous="q1", progress="verified", batch=batch, priorFix=dict(round=1, request="q1"))
        self.assertRaises(ValueError, self.event, "retry", "q2", **retry)
        self.records["q1"]["written"] = {"source": "progress.json"}
        for invalid in (dict(priorFix=None), dict(priorFix=dict(round=1, request="other")),
                        dict(batch={**batch, "bugs": ["B2"]})):
            self.assertRaises(ValueError, self.event, "retry", "q2", **{**retry, **invalid})
        self.assertEqual(self.event("retry", "q2", **retry)["effect"], "create")
        self.assertEqual(self.event("retry", "q3", **retry)["effect"], "lookup")
        self.assertEqual(self.records["q2"]["batch"], batch)
        self.scope["round_no"] = 1
        self.assertEqual(self.event("inspect")["effect"], "ignore")
        self.assertEqual(self.event("receipt", receipt=RECEIPT)["effect"], "ignore")

    def test_only_a_loaded_fix_can_continue_again_with_new_progress(self):
        self.scope["stage"] = "fix"
        self.event("open", **dict(OPEN, role="lw-bugfix", owner="main"))
        batch = self.records["q1"]["batch"] = {"index": 1, "round": 1, "bugs": ["B1"]}
        self.event("uncreated", dispatcher="main", proof="failed")
        self.event("retry", "q2", previous="q1", batch=batch, progress="available", proof="failed")
        for old, new in (("q2", "q3"), ("q3", "q4"), ("q4", "q5")):
            self.event("created", old, **dict(CREATED, parent="main", executor="worker-" + old))
            self.event("stopped", old, executor="worker-" + old, status="failed", proof="terminal")
            retry = dict(batch=batch, previous=old, progress="written-" + old)
            self.assertRaises(ValueError, self.event, "retry", new, **dict(retry, progress=self.records[old]["progress"]))
            self.assertRaises(ValueError, self.event, "retry", "q1", **retry)
            self.assertEqual(self.event("retry", new, **retry)["effect"], "create")
            self.assertEqual(self.event("retry", "duplicate", **retry)["request"]["id"], new)
            self.assertRaises(ValueError, self.event, "retry", "q1", **retry)
        self.event("stopped", "q5", executor="unloaded", unloaded=True, status="failed", proof="terminal")
        self.assertRaises(ValueError, self.event, "retry", "q6", batch=batch, previous="q5", progress="available")

    def test_rejection_scope_and_isolation(self):
        self.event("open", **OPEN)
        for data in (dict(CREATED, executor="pm"), dict(CREATED, executor="main"),
                     dict(CREATED, isolation="fork_turns=all")):
            self.assertRaises(ValueError, self.event, "created", **data)
        self.assertRaises(ValueError, self.event, "ack", **ACK)
        self.assertRaises(ValueError, self.event, "receipt", receipt=RECEIPT)
        self.assertRaises(ValueError, self.event, "open", "q2", **dict(OPEN, role="lw-tester"))
        for key, value in (("task", "T02"), ("round_no", 2), ("version", "a" * 64), ("stage", "cases")):
            original = self.scope[key]
            self.scope[key] = value
            self.assertRaises(ValueError, self.event, "inspect")
            self.assertEqual(self.event("open", "q-" + key, **OPEN)["effect"], "create")
            self.scope[key] = original

    def test_main_initiated_review_needs_one_verified_ack(self):
        self.scope["stage"] = "archive-requirement"
        self.event("open", **dict(OPEN, owner="main"))
        self.event("created", **dict(CREATED, parent="main"))
        self.assertEqual(self.event("receipt", receipt=dict(RECEIPT, parent="main"))["targets"], ["main"])
        self.assertEqual(self.event("ack", **dict(ACK, by="main"))["effect"], "advance")

    def test_review_cannot_replace_its_professional_initiator(self):
        for stage in ("requirements", "cases", "pre", "post"):
            with self.subTest(stage=stage):
                self.scope["stage"] = stage
                self.assertRaises(ValueError, self.event, "open", **dict(OPEN, owner="main"))
                self.assertRaises(ValueError, self.event, "open", **dict(OPEN, via="proxy"))
        self.assertFalse(self.records)

    def test_settlement_records_the_checking_main_separately_from_the_original_dispatcher(self):
        self.event("open", **OPEN)
        failed = self.event("uncreated", dispatcher="pm", proof="failure", successor="second")["request"]
        self.assertEqual((failed["history"][-1]["main"], failed["dispatcher"]), ("second", "pm"))
        self.event("proxy", successor="third")
        self.event("created", **dict(CREATED, parent="third", successor="third"))
        stopped = self.event("stopped", executor="reviewer", status="failed", proof="terminal",
                             successor="fourth")["request"]
        self.assertEqual([e["main"] for e in stopped["history"]], ["main", "second", "third", "third", "fourth"])
        self.assertEqual(stopped["dispatcher"], "third")
        self.assertEqual(stopped["terminal"]["proof"], "terminal")

    def test_uncreated_by_main_can_be_recovered_once_after_proof(self):
        self.scope["stage"] = "design"
        self.event("open", **dict(OPEN, owner="main", role="lw-test-designer"))
        args = dict(previous="q1", progress="capacity increased", proof="failed")
        self.assertRaises(ValueError, self.event, "retry", "q2", **args)
        self.event("uncreated", dispatcher="main", proof="failed")
        self.assertRaises(ValueError, self.event, "retry", "q2", **dict(args, proof="other"))
        result = self.event("retry", "q2", **args)
        self.assertEqual(result["effect"], "create")
        self.assertEqual(result["request"]["replaces"], "q1")
        self.assertEqual(self.event("retry", "q3", **args)["effect"], "lookup")
        self.assertEqual(self.event("created", **dict(CREATED, parent="main"))["effect"], "ignore")
        self.event("uncreated", "q2", dispatcher="main", proof="failed-again")
        self.assertRaises(ValueError, self.event, "retry", "q3", **dict(args, previous="q2", proof="failed-again"))
        self.assertEqual(len(self.records), 2)

    def test_unloaded_child_is_terminal_only_not_a_valid_reviewer(self):
        self.event("open", **OPEN)
        args = dict(executor="reviewer", status="cancelled", proof="bound-before-first-command")
        self.assertRaises(ValueError, self.event, "stopped", **args)
        self.assertRaises(ValueError, self.event, "stopped", **dict(args, status="unknown", unloaded=True))
        failed = self.event("stopped", **dict(args, unloaded=True))
        self.assertNotIn("executor", failed["request"])
        self.assertEqual(self.event("receipt", receipt=RECEIPT)["effect"], "ignore")
        self.assertEqual(self.event("retry", "q2", previous="q1", progress="fixed")["effect"], "create")
        self.assertRaises(ValueError, self.event, "created", "q2", **dict(CREATED, parent="main"))
        fresh = self.event("created", "q2", **dict(CREATED, parent="main", executor="fresh"))
        self.assertEqual(fresh["request"]["state"], "running")


if __name__ == "__main__":
    unittest.main()
