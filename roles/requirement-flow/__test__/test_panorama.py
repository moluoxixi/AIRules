import copy
import hashlib
from html.parser import HTMLParser
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/requirement-flow/scripts/panorama.py"
spec = importlib.util.spec_from_file_location("rf_panorama", SCRIPT)
panorama = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panorama)


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.model_hash = None
        self.payload = []
        self.in_data = False
        self.anchors = []
        self.ids = set()
        self.feed(text)

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag == "meta" and attrs.get("name") == "model-sha256":
            self.model_hash = attrs["content"]
        if tag == "script":
            self.in_data = attrs.get("id") == "data"
        if tag == "a":
            self.anchors.append(attrs["href"])
        if "id" in attrs:
            self.ids.add(attrs["id"])

    def handle_data(self, data):
        if self.in_data:
            self.payload.append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_data = False


class PanoramaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.card = self.root / "review"
        self.draft = self.root / "draft.json"
        self.form = {
            "id": "md-review", "title": "MD 大单审核", "source": "../需求原文.md",
            "raw_request": "总部驳回后，门店可以整改和重提", "goal": "总部能复核门店的整改结果",
            "features": [{"id": "reject", "title": "总部驳回", "next": ["correct"]},
                         {"id": "correct", "title": "门店整改", "next": ["reject"]}],
            "records": [{"id": "r", "kind": "rule", "title": "属店权限", "detail": "仅本店", "features": ["correct"]},
                        {"id": "mock", "kind": "verification", "title": "Mock 返回提示", "detail": "只模拟响应",
                         "expected": "提示接受", "actual": "显示已接受", "environment": "本机",
                         "limitations": "真实回读尚未核验", "sources": ["../evidence/mock.json"],
                         "features": ["correct"]}],
            "next": ["使用有权账号复核重提后的真实回读。"]
        }

    def run_cli(self, name, *extra, ok=True):
        args = [sys.executable, "-B", str(SCRIPT), name, str(self.card), *map(str, extra)]
        result = subprocess.run(args, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result

    def write_draft(self):
        self.draft.write_text(json.dumps(self.form, ensure_ascii=False), encoding="utf-8")

    def create(self):
        self.write_draft()
        self.run_cli("create", "--input", self.draft)

    def update(self, version, ok=True):
        self.write_draft()
        self.run_cli("update", "--input", self.draft, "--revision", version, ok=ok)

    def model(self):
        return panorama.read_json(self.card / "model.json")

    def page(self):
        return (self.card / "handbook.html").read_text(encoding="utf-8")

    def test_source_line_endings_survive_publish_check_update_and_repair(self):
        text = "原始要求\r\n角色 A\r角色 B\n可读回"
        self.form["raw_request"] = text
        self.create()
        page = self.card / "handbook.html"
        self.run_cli("check")
        published = page.read_bytes()
        self.assertIn(text.encode(), published)
        for newline in (b"\r\n", b"\n", b"\r"):
            html = published.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            page.write_bytes(html.replace(b"\n", newline))
            self.run_cli("check")
        self.form["next"] = ["核对此次回读"]
        self.update(1)
        self.run_cli("repair", "--revision", 2)
        self.run_cli("check")
        self.assertEqual(self.model()["work"]["raw_request"], text)

    def test_create_prints_a_receipt_for_unencodable_card_paths(self):
        self.card = self.root / "中文目录"
        self.write_draft()
        run = subprocess.run([sys.executable, "-B", str(SCRIPT), "create", str(self.card), "--input", str(self.draft)],
                             env={**os.environ, "PYTHONIOENCODING": "cp1252:strict"}, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("md-review v1", run.stdout.decode("cp1252"))
        self.run_cli("check")

    def test_cli_offline_projection_and_existing_links(self):
        self.form["goal"] += ' </script><img src=x onerror=alert(1)> & @@HASH@@'
        self.create()
        self.run_cli("check")
        page = Page(self.page())
        model = self.model()
        self.assertEqual(json.loads("".join(page.payload)), {"model": model})
        self.assertEqual(page.model_hash, hashlib.sha256(panorama.canonical(model).encode()).hexdigest())
        self.assertIn("model.json", page.anchors)
        self.assertIn("../evidence/mock.json?rf_observation=mock", page.anchors)
        self.assertIn("#feature-correct", page.anchors)
        self.assertIn("#record-mock", page.anchors)
        self.assertTrue(all(href[1:] in page.ids for href in page.anchors if href.startswith("#")))
        self.assertNotIn("<img src=x", self.page())
        self.assertIn("实际观察", self.page())
        self.assertIn("真实回读尚未核验", self.page())
        self.assertEqual({p.name for p in self.card.iterdir()}, {"model.json", "handbook.html"})
        self.assertNotIn("href", panorama.reference("javascript:alert(1)"))
        self.assertNotIn("href", panorama.reference("//example.com/trick"))
        self.assertNotIn("href", panorama.reference("\\\\example.com/file"))
        self.assertIn('href="../src/a.py"', panorama.reference("../src/a.py:52"))
        self.assertEqual(panorama.reference_href("rules.md:12:2"), "rules.md")
        self.assertEqual(panorama.reference_href("note.md?time=12:30"), "note.md?time=12:30")

    def test_history_and_evidence_coverage(self):
        self.create()
        self.update(1)
        self.assertEqual(self.model()["work"]["revision"], 1)
        self.form["records"][0]["detail"] = "仅本店经理"
        self.update(1)
        self.assertEqual([r["revision"] for r in self.model()["work"]["records"]], [2, 1])
        self.assertIn("请复核这次观察是否仍适用", self.page())
        self.update(1, ok=False)
        self.form["records"][1]["detail"] = "抹去原观察"
        self.update(2, ok=False)
        self.form["records"][1]["detail"] = "只模拟响应"
        self.form["records"].append(dict(self.form["records"][1], id="uat", supersedes="mock",
                                         title="UAT 结果", actual="当前账号无法写入"))
        self.update(2)
        self.assertIn("后续订正", self.page())
        first, current = self.model()["work"]["records"][1:]
        self.assertEqual((first["revision"], first["supersededBy"]), (1, ["uat"]))
        self.assertNotIn("supersededBy", current)
        current_section = self.page().split('<section id="verification">')[1].split('</section>')[0]
        self.assertNotIn('id="record-mock"', current_section)
        self.assertIn('id="record-uat"', current_section)
        self.assertIn('id="record-mock"><summary><span>Mock 返回提示（已被订正）', self.page())
        self.assertIn('href="#record-mock">Mock 返回提示（已被订正）', self.page())
        self.form["records"].pop(1)
        self.update(3, ok=False)
        self.run_cli("check")

    def test_preexisting_corrected_pair_keeps_its_exact_page_until_update(self):
        draft = {"id": "correction", "title": "订正", "goal": "核实结果", "source": "原始要求", "raw_request": "回读结果",
                 "records": [{"id": "initial", "kind": "verification", "title": "取消通过", "detail": "第一次回读"},
                             {"id": "recheck", "kind": "verification", "title": "取消失败", "detail": "重新回读",
                              "supersedes": "initial"}]}
        legacy = panorama.make_model(draft)
        legacy["work"]["records"][0].pop("supersededBy", None)
        page = panorama.render(legacy)
        # Produced by the original panorama/1 renderer for this previously valid pair.
        self.assertEqual(hashlib.sha256(page.encode()).hexdigest(),
                         "6e1c747e1440b94e6ab6e1cbd1e37ced34fa52e244e50cce4f7b73c87cd51c00")
        self.card.mkdir()
        (self.card / "model.json").write_text(json.dumps(legacy), encoding="utf-8")
        (self.card / "handbook.html").write_text(page, encoding="utf-8")
        self.run_cli("check")
        self.run_cli("repair", "--revision", 1)
        self.assertEqual(self.page(), page)
        self.form = legacy["work"]
        self.update(1)
        self.assertEqual((self.model(), self.page()), (legacy, page))
        self.form["next"] = ["复核最新观察"]
        self.update(1)
        records = self.model()["work"]["records"]
        self.assertEqual(records[0]["supersededBy"], ["recheck"])
        self.assertFalse(records[1]["applicability"]["needsReview"])
        self.assertIn('id="superseded-records"', self.page())
        self.run_cli("check")

    def test_ancestor_link_is_rejected_before_any_write_lock(self):
        ordinary = self.root / "ordinary"
        ordinary.mkdir()
        alias = self.root / "alias"
        if os.name == "nt":
            # A directory junction exercises the reparse-point check without symlink privileges.
            subprocess.run(["cmd", "/d", "/c", "mklink", "/J", "alias", "ordinary"],
                           cwd=self.root, check=True, capture_output=True)
            self.addCleanup(alias.rmdir)
        else:
            alias.symlink_to(ordinary, target_is_directory=True)
        self.write_draft()
        for command in ("create", "update", "repair"):
            with self.subTest(command=command), patch.object(panorama, "writer_lock") as lock:
                with self.assertRaisesRegex(ValueError, "链接路径"):
                    panorama.publish(command, alias / "subdir" / "review",
                                     self.draft if command != "repair" else None, expected=1)
                lock.assert_not_called()
        self.assertEqual(list(ordinary.iterdir()), [])

    def test_observations_pin_the_bytes_at_each_publication(self):
        receipt = self.root / "result.json"
        receipt.write_bytes(b'{"status":"first"}\r\n')
        (self.root / ".env").write_text("test only")
        ref = "../result.json"
        sources = [ref, "../absent.jpg", "../.env", "../../other.json", "会议口述", "https://example.invalid/result"]
        observation = self.form["records"][1]
        observation["sources"] = sources
        observation["sourceBindings"] = {ref: {"status": "bound", "sha256": "0" * 64}}
        self.create()
        before = self.model()["work"]["records"][1]
        first_digest = hashlib.sha256(receipt.read_bytes()).hexdigest()
        self.assertEqual(before["sourceBindings"][ref], {"status": "bound", "sha256": first_digest})
        self.assertEqual([before["sourceBindings"][s]["status"] for s in sources[1:]],
                         ["missing", "unavailable", "unavailable", "text", "external"])
        self.assertIn(f"{ref}?rf_observation=mock&rf_sha256={first_digest}", Page(self.page()).anchors)
        self.assertIn("https://example.invalid/result", Page(self.page()).anchors)
        receipt.write_bytes(b'{"status":"second"}\n')
        observation["sourceBindings"][ref]["sha256"] = "f" * 64
        self.form["records"].append(dict(observation, id="repeat", supersedes="mock", detail="重新检查原件"))
        self.update(1)
        first, second = self.model()["work"]["records"][1:]
        self.assertEqual(first["sourceBindings"], before["sourceBindings"])
        second_digest = hashlib.sha256(receipt.read_bytes()).hexdigest()
        self.assertNotEqual(first_digest, second_digest)
        self.assertEqual(second["sourceBindings"][ref]["sha256"], second_digest)
        self.assertIn(f"{ref}?rf_observation=repeat&rf_sha256={second_digest}", Page(self.page()).anchors)
        self.assertIn("离线链接打开当前位置", self.page())
        # Reopen an earlier publication that saved both digests and only the forward correction link.
        legacy = self.model()
        legacy["work"]["records"][1].pop("supersededBy")
        (self.card / "model.json").write_text(json.dumps(legacy), encoding="utf-8")
        (self.card / "handbook.html").write_text(panorama.render(legacy), encoding="utf-8")
        self.run_cli("check")
        receipt.write_bytes(b'{"status":"third"}\n')
        self.form["records"].append(dict(observation, id="final", supersedes="repeat", detail="第三次回读"))
        self.update(2)
        final_model = self.model()
        chain = final_model["work"]["records"][1:]
        self.assertEqual([(r["id"], r.get("supersedes"), r.get("supersededBy")) for r in chain],
                         [("mock", None, ["repeat"]), ("repeat", "mock", ["final"]), ("final", "repeat", None)])
        self.assertEqual([r["sourceBindings"][ref]["sha256"] for r in chain],
                         [first_digest, second_digest, hashlib.sha256(receipt.read_bytes()).hexdigest()])
        chain[0]["supersededBy"] = ["final"]
        with self.assertRaisesRegex(ValueError, "supersedes"):
            panorama.validate(final_model)
        self.run_cli("check")

    def test_existing_observation_never_borrows_a_later_attachment(self):
        self.card.mkdir()
        legacy = panorama.make_model(self.form)
        legacy_page = panorama.render(legacy)
        (self.card / "model.json").write_text(json.dumps(legacy), encoding="utf-8")
        (self.card / "handbook.html").write_text(legacy_page, encoding="utf-8")
        (self.root / "evidence").mkdir()
        (self.root / "evidence/mock.json").write_text('{"later":true}')
        self.run_cli("check")
        self.update(1)
        self.assertEqual(self.page(), legacy_page)
        self.form["next"] = ["核对历史出处"]
        self.update(1)
        self.assertEqual(self.model()["work"]["records"][1]["sourceBindings"],
                         {"../evidence/mock.json": {"status": "historical"}})
        self.assertIn("历史观察未保存原件摘要", self.page())
        self.run_cli("check")

    def test_binding_uses_comparable_handle_metadata_and_rejects_a_path_replacement(self):
        receipt = self.root / "result.json"
        receipt.write_bytes(b"same file")
        bind = panorama.source_binder(self.card)
        _, evidence = panorama.source_tools()
        real_fstat = os.fstat

        def handle_stat(fd):
            info = real_fstat(fd)
            fields = {name: getattr(info, name) for name in
                      ("st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns")}
            # Windows 3.12 path ctime can be creation time while handle ctime is change time.
            return SimpleNamespace(**fields, st_ctime_ns=info.st_ctime_ns + 1000)

        with patch.object(os, "fstat", handle_stat):
            self.assertEqual(bind("../result.json"), {"status": "bound", "sha256": hashlib.sha256(b"same file").hexdigest()})

        fingerprint = evidence["fingerprint"]

        def replace_after_hash(path):
            content = fingerprint(path)
            other = self.root / "replacement.json"
            other.write_bytes(b"same file")
            other.replace(path)
            return content

        with patch.dict(evidence, fingerprint=replace_after_hash):
            self.assertEqual(bind("../result.json"), {"status": "unavailable"})

    def test_impact_follows_changed_business_relationships(self):
        self.form["features"].append({"id": "notify", "title": "通知门店"})
        self.form["records"] += [
            dict(self.form["records"][1], id="notify-check", features=["notify"]),
            dict(self.form["records"][1], id="reject-check", features=["reject"]),
            dict(self.form["records"][1], id="whole-check", features=[]),
        ]
        self.create()
        self.form["records"][0]["features"] = ["reject"]
        self.update(1)
        checked = {r["id"]: r["applicability"] for r in self.model()["work"]["records"] if r["kind"] == "verification"}
        self.assertEqual(checked["notify-check"], {"latestRelevantRevision": 1, "needsReview": False})
        for key in ("mock", "reject-check", "whole-check"):
            self.assertEqual(checked[key], {"latestRelevantRevision": 2, "needsReview": True})
        self.assertEqual(self.model()["work"]["scopeRevision"], 1)
        self.form["records"].pop(0)
        self.update(2)
        latest = self.model()
        checked = {r["id"]: r["applicability"] for r in latest["work"]["records"]}
        self.assertEqual(checked["mock"]["latestRelevantRevision"], 2)
        self.assertEqual(checked["reject-check"]["latestRelevantRevision"], 3)
        self.assertFalse(checked["notify-check"]["needsReview"])
        latest["work"]["records"][0]["applicability"]["needsReview"] = False
        with self.assertRaises(ValueError):
            panorama.validate(latest)

    def test_corrections_cover_previous_and_new_scopes_without_moving_unrelated_checks(self):
        features = ["a", "b", "c", "d"]
        decision = {"id": "policy", "kind": "decision", "title": "资格决定", "detail": "采用原定资格"}
        verification = {"kind": "verification", "title": "独立回读", "detail": "已读回"}
        checks = [dict(verification, id="check-" + key, features=[key]) for key in features]
        for original, new, expected in [(["a"], ["b"], [2, 2, 1, 1]),
                                        ([], ["b"], [2, 2, 2, 2]), (["a"], [], [2, 2, 2, 2])]:
            with self.subTest(original=original, new=new):
                form = dict(self.form, features=[{"id": key, "title": key} for key in features],
                            records=[dict(decision, features=original), *checks])
                prior = panorama.make_model(form)
                form["records"].append(dict(decision, id="amend", features=new, supersedes="policy"))
                updated = panorama.make_model(form, prior)
                observed = [item["applicability"] for item in updated["work"]["records"] if item["kind"] == "verification"]
                self.assertEqual(observed, [{"latestRelevantRevision": rev, "needsReview": rev > 1} for rev in expected])
                if original == ["a"] and new == ["b"]:
                    form["records"] += [dict(decision, id="last", features=["d"], supersedes="amend"),
                                        dict(verification, id="repeat-a", features=["a"])]
                    third = panorama.make_model(form, updated)
                    self.assertEqual([f["revision"] for f in third["work"]["features"]], [2, 3, 1, 3])
                    form["records"].append(dict(verification, id="correct-check", supersedes="check-c", features=["d"]))
                    fourth = panorama.make_model(form, third)
                    self.assertEqual(fourth["work"]["features"], third["work"]["features"])
                    self.assertEqual(fourth["work"]["contextRevision"], 3)
                    a_check = next(r for r in fourth["work"]["records"] if r["id"] == "repeat-a")
                    self.assertEqual(a_check["applicability"], {"latestRelevantRevision": 2, "needsReview": False})

    def test_historical_scope_is_recovered_at_its_correction_revision_on_a_real_update(self):
        self.form["records"][0]["kind"] = "decision"
        self.create()
        self.form["records"].append(dict(self.form["records"][0], id="change", features=["reject"], supersedes="r"))
        self.update(1)
        old = self.model()
        work = old["work"]
        # Old publishers changed only the new decision's feature and left the previous feature at v1.
        original = next(f for f in work["features"] if f["id"] == "correct")
        original["revision"] = 1
        work["records"][1]["applicability"] = {"latestRelevantRevision": 1, "needsReview": False}
        (self.card / "model.json").write_text(json.dumps(old), encoding="utf-8")
        page = panorama.render(old)
        (self.card / "handbook.html").write_text(page, encoding="utf-8")
        self.run_cli("check")
        self.form = copy.deepcopy(work)
        self.update(2)
        self.assertEqual((self.model(), self.page()), (old, page))
        self.form["next"] = ["复核归属"]
        self.update(2)
        fixed = self.model()["work"]
        self.assertEqual(fixed["revision"], 3)
        self.assertEqual(fixed["records"][1]["applicability"], {"latestRelevantRevision": 2, "needsReview": True})
        self.run_cli("check")

    def test_restoring_an_edited_rule_marks_its_previous_scope_only_when_the_link_changes(self):
        form = copy.deepcopy(self.form)
        first = panorama.make_model(form)
        replacement = dict(form["records"][0], id="new-rule", features=["reject"], supersedes="r")
        form["records"].append(replacement)
        amended = panorama.make_model(form, first)
        self.assertEqual([f["revision"] for f in amended["work"]["features"]], [2, 2])
        replacement["detail"] += "，备注"
        edited = panorama.make_model(form, amended)
        form["next"] = ["读取最新备注"]
        later = panorama.make_model(form, edited)
        self.assertEqual([f["revision"] for f in later["work"]["features"]], [3, 2])
        del replacement["supersedes"]
        restored = panorama.make_model(form, later)
        self.assertEqual([f["revision"] for f in restored["work"]["features"]], [5, 5])

    def test_retiring_verified_feature_preserves_history_but_removes_current_flow(self):
        self.create()
        original = self.model()["work"]["records"][1]
        self.form["features"].pop(1)
        self.update(1)
        work = self.model()["work"]
        active, removed = work["features"]
        self.assertEqual(active["next"], [])
        self.assertTrue(removed["retired"])
        self.assertEqual(removed["id"], "correct")
        observation = work["records"][1]
        for field in ("id", "detail", "features", "revision", "sources"):
            self.assertEqual(observation[field], original[field])
        self.assertTrue(observation["applicability"]["needsReview"])
        self.assertIn("已退出范围的记录", self.page())
        self.assertIn('id="record-mock"', self.page())
        self.run_cli("check")
        self.form = work
        self.update(2)
        self.assertEqual(self.model()["work"]["revision"], 2)
        self.form["features"][1].pop("retired")
        self.update(2)
        self.assertNotIn("已退出范围的记录", self.page())
        self.assertEqual(self.model()["work"]["records"][1]["revision"], 1)

    def test_legacy_or_invalid_input_never_overwrites(self):
        self.card.mkdir()
        old = {"work": {"id": "old", "revision": 61}}
        (self.card / "model.json").write_text(json.dumps(old))
        (self.card / "handbook.html").write_text("historical")
        self.write_draft()
        self.run_cli("create", "--input", self.draft, ok=False)
        self.update(61, ok=False)
        self.run_cli("repair", "--revision", 61, ok=False)
        self.assertEqual(self.model(), old)
        self.assertEqual(self.page(), "historical")
        for field, value in (("next", ["missing"]), ("next", [None]), ("id", "reject")):
            invalid = copy.deepcopy(self.form)
            invalid["features"][1][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                panorama.make_model(invalid)
        invalid = copy.deepcopy(self.form)
        invalid["records"][1]["features"] = ["missing"]
        with self.assertRaises(ValueError):
            panorama.make_model(invalid)

    def test_display_drift_and_interrupted_write_recovery(self):
        self.create()
        path = self.card / "handbook.html"
        path.write_text(self.page().replace("只模拟响应", "已真实验收", 1), encoding="utf-8")
        self.run_cli("check", ok=False)
        self.update(1, ok=False)
        self.run_cli("repair", "--revision", 2, ok=False)
        self.run_cli("repair", "--revision", 1)
        self.run_cli("check")
        self.form["goal"] = "使复核结果可见"
        self.write_draft()
        atomic = panorama.atomic
        original = self.page()

        def fail_on_model(path, data):
            if path.name == "model.json":
                raise OSError("simulated disk error")
            atomic(path, data)

        with patch.object(panorama, "atomic", side_effect=fail_on_model), self.assertRaises(OSError):
            panorama.publish("update", self.card, self.draft, 1)
        self.assertEqual(self.page(), original)
        self.assertEqual(self.model()["work"]["revision"], 1)
        self.run_cli("check")

    def test_two_writers_from_one_revision(self):
        self.create()
        self.form["title"] = "审核与整改"
        self.write_draft()
        args = [sys.executable, "-B", str(SCRIPT), "update", str(self.card),
                "--input", str(self.draft), "--revision", "1"]
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as first, \
                subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as second:
            first.communicate(timeout=15)
            second.communicate(timeout=15)
            self.assertEqual(sorted([first.returncode, second.returncode]), [0, 1])
        self.run_cli("check")
        self.assertEqual(self.model()["work"]["revision"], 2)
        self.assertEqual({p.name for p in self.root.iterdir()}, {"review", "draft.json"})


if __name__ == "__main__":
    unittest.main()
