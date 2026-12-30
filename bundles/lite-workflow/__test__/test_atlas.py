"""Real selected files, scoped Git commands and the loopback Atlas API."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/requirement-flow/scripts"
sys.path.insert(0, str(SCRIPTS))
import atlas
import atlas_facts
import atlas_sources
import reader


class AtlasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_lifecycle
        test_lifecycle.LifecycleTest.prepare_fixtures(cls)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.file("client/save.ts", 'fetch("/apply/save")')
        self.file("server/save.ts", 'app.post("/apply/save", save)')
        self.product = self.file("rules/spec.md", b"\xef\xbb\xbf" + "# 保存\n第 1 条，保存后重新显示".encode())
        self.source = {"client": "client", "api": "server", "product": "rules"}
        self.file("other/avoid-me.md", "private-string")
        self.guide = {
            "title": "门店申请", "roles": ["店长", "审核人"], "focus": "save",
            "sources": [{"id": "product", "kind": "product"}, {"id": "api", "kind": "service"}],
            "features": [{"id": "save", "title": "保存申请", "source": "client/save.ts#L1",
                          "refs": ["api/save.ts#L1"]}],
            "modules": [{"title": "申请管理", "features": ["save"]}],
            "flows": [{"id": "start", "title": "保存", "feature": "save",
                       "steps": [{"title": "保存", "actor": "店长", "source": "client/save.ts#L1"},
                                 {"title": "写入", "actor": "服务端", "source": "api/save.ts#L1"}]}],
            "requirements": [{"id": "R17", "title": "保存", "source": "product/spec.md",
                              "version": "1", "features": ["save"], "clauses": [
                                  {"id": "c", "source": "product/spec.md#L2", "title": "刷新列表",
                                   "feature": "save", "targets": ["电脑", "手机"],
                                   "refs": ["client/save.ts#L1", "api/save.ts#L1"], "evidence": []}]}],
        }
        self.clause = self.guide["requirements"][0]["clauses"][0]

    def file(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        return path

    def snapshot(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file() and not path.is_symlink()}

    def open(self):
        return atlas.Atlas(self.root, self.source, self.guide)

    def pin(self, key):
        alias, rest = key.split("/", 1)
        path = self.root / self.source[alias] / rest.partition("#")[0]
        return dict(source=key, sha256=sha256(path.read_bytes()).hexdigest())

    def observation(self, target, status="pass", **changes):
        self.source["evidence"] = "proofs"
        path = str(len(self.clause["evidence"])) + ".json"
        result = "显示新值" if status == "pass" else "显示旧值"
        record = dict(kind="real", requirement="R17", clause="c", target=target, version="1", status=status,
                      at="2026-12-12T12:00:03+08:00", environment="隔离验收", input="店长提交",
                      expected="列表：显示新值", actual="列表：" + result,
                      product=self.pin("product/spec.md#L2"), readback=json.dumps({"列表": result}, ensure_ascii=False),
                      assertion={"expected": {"列表": "显示新值"}, "actual": {"列表": result},
                                 "readback": {"列表": result}},
                      implementations=[self.pin("client/save.ts"), self.pin("api/save.ts")])
        record.update(changes)
        self.file("proofs/" + path, json.dumps(record))
        self.clause["evidence"].append(dict(kind="real", target=target, source=self.pin("evidence/" + path)))

    def verdict(self, expected):
        data = self.open().data
        clause = data["requirements"][0]["clauses"][0]
        self.assertEqual(clause["status"], expected, clause)
        self.assertIn(expected, atlas_facts.brief(data))
        return clause

    def server(self, model):
        server = reader.create_server(model)
        worker = threading.Thread(target=lambda: server.serve_forever(0.02), daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 1)
        self.addCleanup(server.shutdown)
        self.base = "http://127.0.0.1:" + str(server.server_port)

    def get(self, route, expected=200, **kwargs):
        try:
            result = urlopen(Request(self.base + route, **kwargs), timeout=10)
        except HTTPError as error:
            result = error
        with result:
            body = result.read()
            self.assertEqual(result.status, expected, body[:180])
            self.assertEqual(result.headers["Cache-Control"], "no-store")
            return body

    def test_scope_same_name_and_no_write(self):
        self.file("rules/guide.md", "[可查](spec.md) [保密](../other/avoid-me.md) ![示例](pic.png)")
        self.file("rules/pic.png", b"\x89PNG\r\n\x1a\npng")
        self.file("rules/.env.json", "private-string")
        self.file("rules/credentials.json", "private-string")
        before = self.snapshot()
        with patch.object(atlas_sources, "source_bytes", wraps=reader.source_bytes) as reads:
            model = self.open()
            text, links = atlas.render_text("product/guide.md", model.selected.original("product/guide.md"),
                                            model.selected)
        self.assertNotIn("avoid-me", text + model.body.decode())
        self.assertNotIn("private-string", model.body.decode())
        self.assertFalse(any("other" in str(attempt) for attempt in reads.call_args_list))
        self.assertEqual(set(links.values()), {"product/spec.md", "product/pic.png"})
        self.assertIn("引用超出", text)
        self.assertNotEqual(model.selected.files["client/save.ts"]["key"], model.selected.files["api/save.ts"]["key"])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(model.data["progress"], {"done": 0, "total": 0, "history": 0})
        self.assertIn("暂无", atlas_facts.brief(model.data))

    def test_heading_links_are_filtered_before_indexing_and_truncation(self):
        self.file("rules/ref.md", "# [说明](../other/avoid-me.md) [产品](spec.md)")
        self.file("rules/long.md", "# " + "a" * 84 + " [秘密](avoid-me-outside-selection.md)")
        model = atlas.Atlas(self.root, {"product": "rules"}, {})
        title = model.selected.files["product/ref.md"]["title"]
        self.assertIn("引用超出", title)
        self.assertIn("产品", title)
        self.assertNotIn("avoid-me", model.body.decode() + atlas_facts.brief(model.data))

    def test_reference_titles_follow_the_whole_selected_document(self):
        definitions = "[限额]:\r\n  <secret.md>\r\n[可查]: spec.md\r\n"
        self.file("rules/secret.md", "# 核销原件")
        docs = {
            "ref.md": "# [外部核销限额为八万][限额] [公开][可查]\r\n" + definitions,
            "inline.md": "# [隐藏行内标题](\nsecret.md)\n正文\n",
            "nested.md": "# [隐藏[电脑]\n隐藏第二行][限额]\n" + definitions,
            "wrapped.md": "# [隐藏折行题名]\n[限额]\n" + definitions,
            "picture.md": "# [公开 ![隐藏图片][限额]](spec.md)\n" + definitions,
            "short.md": "# [隐藏短名][]\n[隐藏短名]: secret.md\n",
        }
        for name, value in docs.items():
            self.file("rules/" + name, value)
        before = self.snapshot()
        for include in (False, True, False):
            files = [*docs, "spec.md"] + (["secret.md"] if include else [])
            with patch.object(atlas_sources, "readable", wraps=atlas_sources.readable) as reads:
                model = atlas.Atlas(self.root, {"product": "rules"}, {"sources": [{"id": "product", "files": files}]})
                body = model.body.decode() + atlas_facts.brief(model.data)
                for name, value in docs.items():
                    key = "product/" + name
                    text = atlas.render_text(key, model.selected.original(key), model.selected)[0]
                    self.assertEqual(len(text.splitlines()), len(value.splitlines()))
                    title = model.selected.files[key]["title"]
                    requirement = next(r for r in model.data["requirements"] if r["source"]["file"] == key)
                    self.assertEqual(requirement["title"], title)
                    self.assertEqual(atlas_sources.OUTSIDE in title, not include)
                    body += text
            if shutil.which("node"):
                route = "req/" + model.data["requirements"][0]["id"]
                body += json.dumps(self.reader_views(model.data, route), ensure_ascii=False)
            self.assertIn("公开", model.selected.files["product/ref.md"]["title"])
            self.assertEqual("secret.md" in str(reads.call_args_list), include)
            for token in ("外部核销限额为八万", "隐藏行内标题", "隐藏[电脑]", "隐藏第二行", "隐藏短名",
                          "隐藏折行题名", "隐藏图片", "secret.md"):
                self.assertEqual(token in body, include, token)
        self.assertEqual(self.snapshot(), before)

    def test_nested_references_stay_out_of_the_original_search_and_saved_guide(self):
        self.file("rules/spec.md", "# [说明[PC]](secret.md)\n[可读[手机]](spec.md)\n"
                  "![图[1]](hidden(1).png) [引用]: forbidden.md\n[页]:\n  secret.md\n")
        self.file("rules/secret.md", "private-string")
        self.guide["sources"][0]["files"] = ["spec.md"]
        self.guide["summary"] = "参考 [说明[PC]](product/secret.md) 与 product/secret.md"
        self.guide["features"][0]["refs"].append(
            dict(source="product/secret.md", sha256="a" * 64, quote="private-string"))
        self.guide["changes"] = [dict(title="新变化", source="product/secret.md", detail="private-string")]
        model = self.open()
        self.server(model)
        key = model.selected.files["product/spec.md"]["key"]
        file = self.get("/api/atlas/file?snapshot=" + model.version + "&id=" + key).decode()
        self.assertIn("可读[手机]", file)
        self.assertIn("引用超出", file)
        permit = dict(thread="t", turn="t1", item="u", sha256="b" * 64)
        with patch("codex_host.require_decision", return_value=permit):
            saved = (self.root / model.save()).read_text()
        again = atlas.Atlas(self.root, self.source, json.loads(saved))
        self.assertEqual(again.version, model.version)
        shown = file + self.get("/api/atlas").decode() + atlas_facts.brief(model.data) + saved
        for value in ("secret.md", "hidden(1).png", "private-string", "a" * 64):
            self.assertNotIn(value, shown)

    def test_same_line_routes_remain_distinct_and_ambiguous_calls_are_not_bound(self):
        self.file("client/route.js", 'app.get("/a",read);app.post("/a",save);app.get("/a",other)\n'
                  'fetch("/a");fetch("/a")')
        model = atlas.Atlas(self.root, {"client": "client"}, {})
        methods = [f for f in model.data["features"] if "服务入口" in f["title"]]
        self.assertEqual(len({f["id"] for f in methods}), 3)
        self.assertIn("GET", methods[0]["title"])
        self.assertIn("POST", methods[1]["title"])
        calls = [flow for flow in model.data["flows"] if flow["title"] == "/a"]
        self.assertEqual(len({flow["id"] for flow in calls}), 2)
        self.assertTrue(all("待核对" in flow["steps"][1]["title"] for flow in calls))

    def test_unselected_step_has_only_a_break_in_the_map_and_saved_guide(self):
        self.file("client/private.ts", "restricted-code")
        self.guide["sources"].append({"id": "client", "files": ["save.ts"]})
        steps = self.guide["flows"][0]["steps"]
        steps[0].update(method="submit", to="待审")
        details = {k: "restricted-" + k for k in ("title", "detail", "actor", "from", "to", "exception",
                                                  "method", "role", "environment", "baseline", "extension")}
        pin = dict(source="client/private.ts#L1", sha256="c" * 64, quote="restricted-quote")
        steps.extend(dict(details, source=s) for s in ("client/private.ts", pin))
        self.guide["features"].append(dict(details, id="other", source=pin))
        model = self.open()
        self.server(model)
        result = json.loads(self.get("/api/atlas"))
        visible = result["flows"][0]["steps"]
        self.assertEqual((visible[0]["method"], visible[0]["to"]), ("submit", "待审"))
        for step in visible[-2:]:
            self.assertIn("note", step["source"])
            self.assertIn("引用超出", step["title"])
        permit = dict(thread="t", turn="t1", item="u", sha256="b" * 64)
        with patch("codex_host.require_decision", return_value=permit):
            saved = (self.root / model.save()).read_text()
        reopened = atlas.Atlas(self.root, self.source, json.loads(saved))
        self.assertEqual(reopened.version, model.version)
        shown = saved + model.body.decode() + atlas_facts.brief(result) + reopened.body.decode()
        for token in ("restricted-", "private.ts", pin["sha256"]):
            self.assertNotIn(token, shown)
        version = dict(title="restricted-feature", detail="restricted-detail", role="restricted-role",
                       environment="restricted-env", baseline="restricted-base", revision=1,
                       source="client/private.ts", sourceBinding={"status": "text"}, recordedAt="2026-01-01")
        feature = dict(id="legacy", title=version["title"], versions=[version])
        project = dict(schema="project-panorama/1", revision=1, features=[feature], requirements=[], tasks=[])
        self.file("model.json", json.dumps(project))
        hidden = atlas.Atlas(self.root, {"m": "model.json"}, {})
        raw = atlas.render_text("m/model.json", hidden.selected.original("m/model.json"), hidden.selected)[0]
        self.assertNotIn("restricted-", raw + hidden.body.decode() + atlas_facts.brief(hidden.data))
        visible = atlas.Atlas(self.root, {"m": "model.json", "pc": "client/private.ts"}, {})
        self.assertEqual(visible.data["roles"], ["restricted-role"])
        self.assertEqual(visible.data["features"][0]["title"], "restricted-feature")

    def test_bare_references_and_leads_use_the_complete_selected_file_list(self):
        self.file("client/routes.ts", 'path: "../other/avoid-me.md"\npath: "private.ts"\n'
                  'path: "./save.ts"\npath: "/orders"\nfetch("private.ts")\napp.post("private.ts", save)\n'
                  '// private.ts#L2 .ssh/id_rsa node_modules/package/readme.md ../other/noextension\n'
                  '// ./restricted restricted(1).png blocked.svg save.ts:1\n')
        self.file("client/private.ts", "restricted")
        self.file("client/notes.md", "# private.ts 和 save.ts\n见 private.ts 和 .env.local")
        guide = {"sources": [{"id": "pc", "files": ["routes.ts", "notes.md", "save.ts"]}]}
        with patch.object(atlas_sources, "source_bytes", wraps=reader.source_bytes) as reads:
            model = atlas.Atlas(self.root, {"pc": "client"}, guide)
            shown = model.body.decode() + atlas_facts.brief(model.data)
            for key in model.selected.files:
                shown += atlas.render_text(key, model.selected.original(key), model.selected)[0]
        for token in ("private.ts", "avoid-me", "id_rsa", "node_modules", "noextension", ".env.local",
                      "restricted", "blocked.svg"):
            self.assertNotIn(token, shown)
            self.assertNotIn(token, str(reads.call_args_list))
        self.assertIn("引用超出", shown)
        self.assertIn("save.ts:1", shown)
        leads = [lead["value"] for lead in model.data["leads"]]
        self.assertIn("./save.ts", leads)
        self.assertIn("/orders", leads)
        self.assertIn("/apply/save", leads)
        self.assertFalse(any(f["title"] == atlas_sources.OUTSIDE for f in model.data["flows"]))

    def test_filtered_original_keeps_multiline_markdown_and_json_line_numbers(self):
        self.file("rules/spec.md", "\ufeff[页]:\r\n  spec.md\r\n条款\r\n其他内容\n[标签](\nprivate.ts)\n"
                  "<img\n src='other.pdf'>\n第九行\r第十行\n[隐藏标题][外]\n[外]:\n private.ts")
        self.clause["source"] = dict(self.pin("product/spec.md#L3"), quote="条款")
        self.file("rules/steps.json", '[\n  {"source":"client/hidden.ts","method":"restricted",'
                  '"other":{"text":"hidden"}},\n  {"source":"client/save.ts","method":"submit"}\n]')
        model = self.open()
        self.server(model)
        self.assertEqual(model.data["requirements"][0]["clauses"][0]["source"]["line"], 3)
        def original(name):
            key = model.selected.files["product/" + name]["key"]
            return json.loads(self.get("/api/atlas/file?snapshot=" + model.version + "&id=" + key))["text"]
        text = original("spec.md").splitlines()
        self.assertEqual((text[2], text[3], text[8], text[9]), ("条款", "其他内容", "第九行", "第十行"))
        self.assertIn("#file/", text[1])
        self.assertNotIn("隐藏标题", str(text))
        self.assertNotIn("private.ts", str(text))
        doc = original("steps.json")
        self.assertNotIn("restricted", doc)
        self.assertNotIn("hidden", doc)
        self.assertIn("submit", doc.splitlines()[2])
        self.assertEqual(json.loads(doc)[1]["source"], "client/save.ts")

    def test_document_and_legacy_record_open_the_original_line(self):
        from panorama import make_model
        self.file("rules/spec.md", "\ufeff# 第一行\r\n第二行\r\n第三行\n")
        self.file("rules/ref.md", "[条款](spec.md#L3)\n[规则][页]\n[页]: spec.md#L2\n"
                  "[越界](spec.md#L4) [未选](../other/avoid-me.md#L1)")
        proof = "../rules/spec.md#L3"
        card = make_model(dict(id="R1", title="旧卡", source="旧需求", raw_request="申请", goal="提交",
                               records=[dict(id="check", kind="verification", title="核对", detail="模拟",
                                             expected="保存", actual="成功", sources=[proof])]))
        card["work"]["records"][0]["sourceBindings"] = {
            proof: {"status": "bound", "sha256": sha256(self.product.read_bytes()).hexdigest()}}
        self.file("cards/model.json", json.dumps(card))
        model = atlas.Atlas(self.root, {"card": "cards/model.json", "product": "rules"}, {})
        key = model.selected.files["product/spec.md"]["key"]
        text, links = atlas.render_text("product/ref.md", model.selected.original("product/ref.md"), model.selected)
        self.assertIn(f"[条款](#file/{key}/3)", text)
        self.assertIn(f"[页]: #file/{key}/2", text)
        self.assertNotIn("avoid-me", text)
        self.assertNotIn(f"{key}/4", text)
        self.assertEqual(links[key], "product/spec.md")
        record = model.data["requirements"][0]["records"][0]
        self.assertEqual(record["refs"], [{"file": "product/spec.md", "line": 3}])
        original = "card/model.json"
        raw = atlas.render_text(original, model.selected.original(original), model.selected)[0]
        self.assertEqual(json.loads(raw)["work"]["records"][0]["sources"], [proof])
        denied = atlas.Atlas(self.root, {"card": "cards/model.json"}, {})
        raw = atlas.render_text(original, denied.selected.original(original), denied.selected)[0]
        self.assertNotIn("spec.md", raw + denied.body.decode())
        self.assertIn("note", denied.data["requirements"][0]["records"][0]["refs"][0])
        if shutil.which("node"):
            views = self.reader_views(model.data, "record/R1/check")
            self.assertIn(f'href="#file/{key}/3"', views["record/R1/check"])
            self.assertIn('href="#record/R1/check"', views["product/spec.md"])

    def test_line_column_pins_use_the_line_for_cards_guides_and_markdown(self):
        from panorama import make_model
        doc = self.file("cards/rules.md", "\ufeff" + "\r\n".join(f"第 {i} 行" for i in range(1, 13)))
        pins = ["rules.md:12:2", "rules.md:13:2", "rules.md#L3", "rules.md:0:1"]
        card = make_model(dict(id="R1", title="旧卡", source="历史记录", raw_request="申请", goal="提交",
                               records=[dict(id="check", kind="verification", title="复查", detail="历史",
                                             expected="保存", actual="成功", sources=pins)]))
        card["work"]["records"][0]["sourceBindings"] = {
            p: {"status": "bound", "sha256": sha256(doc.read_bytes()).hexdigest()} for p in pins}
        self.file("cards/model.json", json.dumps(card))
        self.file("cards/ref.md", "\n".join(f"[条款]({p})" for p in pins))
        guide = {"features": [{"id": "f", "title": "申请", "source": "src/" + pins[0],
                                "refs": ["src/" + p for p in pins]}]}
        model = atlas.Atlas(self.root, {"src": "cards"}, guide)
        record = model.data["requirements"][0]["records"][0]
        self.assertEqual(model.data["features"][0]["source"], {"file": "src/rules.md", "line": 12})
        for refs in (record["refs"], model.data["features"][0]["refs"]):
            self.assertEqual([v["line"] for v in refs], [12, 0, 3, 0])
            self.assertEqual([v["oldLine"] for v in refs if "note" in v], [13, 0])
        key = model.selected.files["src/rules.md"]["key"]
        text = atlas.render_text("src/ref.md", model.selected.original("src/ref.md"), model.selected)[0]
        self.assertEqual(text.splitlines(), [f"[条款](#file/{key}/12)", atlas_sources.OUTSIDE,
                                             f"[条款](#file/{key}/3)", atlas_sources.OUTSIDE])
        if shutil.which("node"):
            view = self.reader_views(model.data, "record/R1/check")["record/R1/check"]
            self.assertIn(f'href="#file/{key}/12"', view)
            self.assertNotIn(f'href="#file/{key}/2"', view)

    def test_plain_directories_recheck_worktree_bare_and_unreadable_markers(self):
        original = Path.lstat
        marker = None
        def probe(path):
            if path.name in (".git", "HEAD"):
                if path == marker:
                    return object()
                if marker == "denied":
                    raise PermissionError()
                raise FileNotFoundError()
            return original(path)
        with patch.object(Path, "lstat", probe), patch.object(atlas_sources, "git", return_value=b"changed") as git:
            model = atlas.Atlas(self.root, {"pc": "client"}, {})
            model.selected.verify()
            git.assert_not_called()
            for name in (".git", "HEAD"):
                marker = self.root / name
                with self.assertRaises(reader.ReaderError):
                    model.selected.verify()
                git.assert_called_once_with(self.root / "client", "rev-parse", "--verify", "HEAD")
                git.reset_mock()
                marker = None
                model.selected.verify(reselect=True)
            marker = "denied"
            with self.assertRaises(reader.ReaderError):
                model.selected.verify()
            self.assertTrue(model.selected.invalid)

    def test_saved_map_requires_equivalent_resolution_of_project_relative_references(self):
        self.clause["refs"] = ["server/save.ts"]
        model = self.open()
        saved = dict(schema="lw-map/1", guide=self.guide, version=model.version,
                     files={k: v["sha256"] for k, v in model.selected.files.items()})
        self.assertEqual(atlas.Atlas(self.root, self.source, saved).version, model.version)
        with tempfile.TemporaryDirectory() as other:
            api = Path(other).resolve() / "server"
            shutil.copytree(self.root / "server", api)
            self.source["api"] = str(api)
            changed = self.open()
            self.assertEqual(changed.selected.fingerprint, model.selected.fingerprint)
            self.assertNotEqual(changed.version, model.version)
            self.assertIn("note", changed.data["requirements"][0]["clauses"][0]["refs"][0])
            with self.assertRaisesRegex(ValueError, "已保存版本"):
                atlas.Atlas(self.root, self.source, saved)
            self.clause["refs"] = ["api/save.ts"]
            moved = self.open()
            self.source["api"] = "server"
            self.assertEqual(self.open().version, moved.version)

    def test_scoped_git_enumeration_no_hook_or_unselected_directory(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, check=True)
        git("init", "-q")
        git("add", "client", "server", "other")
        git("-c", "user.name=LW", "-c", "user.email=local@example.invalid", "-c", "commit.gpgsign=false",
            "commit", "-qm", "local test")
        self.file("client/.gitignore", "ignored.ts\n")
        self.file("client/ignored.ts", 'fetch("/private-string")')
        git("config", "--local", "core.fsmonitor", "touch forbidden")
        before = self.snapshot()
        with patch.object(atlas_sources, "git", wraps=atlas_sources.git) as calls:
            model = atlas.Atlas(self.root, {"pc": "client"}, {})
        self.assertEqual(list(model.selected.files), ["pc/save.ts"])
        self.assertEqual(self.snapshot(), before)
        queries = [c.args for c in calls.call_args_list if c.args[1] == "ls-files"]
        self.assertTrue(queries)
        self.assertTrue(all(q[0] == self.root / "client" and q[-2:] == ("--", ".") for q in queries))
        self.assertNotIn("private-string", model.body.decode())

    def test_directory_grant_can_be_narrowed_to_exact_files(self):
        self.file("client/sibling.ts", 'fetch("/private-string")')
        self.guide["sources"].append({"id": "client", "files": ["save.ts"]})
        model = self.open()
        self.assertNotIn("private-string", model.body.decode())
        self.assertNotIn("sibling", model.body.decode())
        self.assertIsNone(model.selected.lookup("client/sibling.ts"))
        self.assertIsNone(atlas_sources.resolve_local("client/save.ts", "%2e%2e/other/avoid-me.md"))
        self.assertIsNone(atlas_sources.resolve_local("client/save.ts", "https://example.invalid/out"))
        self.assertIsNone(atlas_sources.resolve_local("client/save.ts", "file:///private"))

    def test_links_and_credential_paths_rejected(self):
        if os.name != "nt":
            (self.root / "client/link.md").symlink_to(self.root / "other/avoid-me.md")
            (self.root / "alias").symlink_to(self.root / "other", target_is_directory=True)
            self.source["escaped"] = "alias"
        os.link(self.root / "other/avoid-me.md", self.root / "client/hardlink.md")
        self.file("client/.codex/auth.json", "forbidden")
        data = self.open().body.decode()
        for value in ("private-string", "avoid-me", "hardlink.md", "auth.json", "link.md"):
            self.assertNotIn(value, data)
        for pairs in (["a=x", "a=y"], ["abc"], ["path/to/it=x"], ["=x"], ["a="]):
            with self.assertRaises(ValueError):
                atlas_sources.mapping(pairs)

    def test_discovery_and_missing_sources(self):
        model = atlas.Atlas(self.root, {"app": "client", "server": "server"}, {})
        self.assertEqual(model.data["flows"][0]["steps"][1]["source"]["file"], "server/save.ts")
        model = atlas.Atlas(self.root, {"app": "client"}, {"sources": [{"id": "product"}, {"id": "api"}]})
        self.assertIn("服务入口待核对", atlas_facts.brief(model.data))
        self.assertIn("缺少产品依据", atlas_facts.brief(model.data))
        self.assertEqual(model.data["sources"][0]["status"], "未选择")
        self.assertNotIn("server/save.ts", model.body.decode())
        product = atlas.Atlas(self.root, {"prd": "rules/spec.md"}, {})
        self.assertEqual(product.data["requirements"][0]["title"], "保存")
        self.assertFalse(product.data["features"])
        self.assertEqual(atlas.Atlas(self.root, {}, {}).data["progress"]["total"], 0)

    def test_markdown_inside_a_code_source_does_not_imply_a_product_requirement(self):
        self.file("client/README.md", "# 如何构建")
        for guide in ({}, {"sources": [{"id": "app", "kind": "design"}]}):
            model = atlas.Atlas(self.root, {"app": "client"}, guide)
            self.assertIn("app/README.md", model.selected.files)
            self.assertEqual(model.data["requirements"], [])
            self.assertIn("缺少产品依据", atlas_facts.brief(model.data))
        for alias, guide in (("product", {}), ("manual", {"sources": [{"id": "manual", "kind": "product"}]})):
            guide["features"] = [{"id": "save", "title": "保存申请"}]
            model = atlas.Atlas(self.root, {alias: "rules"}, guide)
            self.assertEqual([req["title"] for req in model.data["requirements"]], ["保存"])
            self.assertNotIn("缺少产品依据", atlas_facts.brief(model.data))
        override = {"sources": [{"id": "prd", "kind": "code"}]}
        self.assertFalse(atlas.Atlas(self.root, {"prd": "client"}, override).data["requirements"])

    def test_relative_guide_and_bindings_are_both_project_relative(self):
        self.file("guide.json", json.dumps({"title": "本项目"}))
        self.file("b.json", json.dumps({"p": "rules"}))
        self.file("cwd/guide.json", json.dumps({"title": "其他项目"}))
        self.file("cwd/b.json", json.dumps({"p": "other"}))
        args = [sys.executable, "-B", str(SCRIPTS / "reader.py"), "--project", str(self.root), "--map",
                "guide.json", "--bindings", "b.json", "--json"]
        def run():
            return subprocess.run(args, cwd=self.root / "cwd", capture_output=True)
        output = run()
        self.assertEqual(output.returncode, 0, output.stderr)
        data = json.loads(output.stdout)
        self.assertEqual(data["title"], "本项目")
        self.assertEqual([f["id"] for f in data["files"]], ["p/spec.md"])
        (self.root / "b.json").unlink()
        self.assertNotEqual(run().returncode, 0)

    def test_map_cli_in_strict_legacy_and_utf8_pipes(self):
        title = "门店申请 🍀"
        self.file("guide.json", json.dumps({"title": title}))
        args = [sys.executable, "-B", str(SCRIPTS / "reader.py"), "--project", str(self.root),
                "--map", "guide.json", "--source", "product=rules"]
        for encoding in ("ascii", "cp1252", "utf-8"):
            with self.subTest(encoding=encoding):
                env = {**os.environ, "PYTHONIOENCODING": encoding + ":strict"}
                result = subprocess.run([*args, "--json"], env=env, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["title"], title)
                with subprocess.Popen([*args, "--port", "0"], env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT) as server:
                    timer = threading.Timer(10, server.kill)
                    timer.start()
                    try:
                        output = []
                        for line in server.stdout:
                            output.append(line)
                            if line.startswith(b"Local: "):
                                break
                        self.assertTrue(output and output[-1].startswith(b"Local: "), output)
                        self.assertIn(title.encode(encoding, "backslashreplace"), b"".join(output))
                        self.base = output[-1].decode("ascii").split()[1].rstrip("/")
                        self.assertRegex(self.base, r"^http://127\.0\.0\.1:\d+$")
                        self.assertEqual(json.loads(self.get("/api/atlas"))["title"], title)
                    finally:
                        timer.cancel()
                        server.terminate()

    def test_reread_evidence_obeys_the_same_scope_as_the_original(self):
        token = "other/avoid-me.md"
        row = {"alias": "结果见 " + token, "note": "x" * 547 + " " + token}
        shown = "alias：" + row["alias"] + "；note：" + row["note"]
        self.observation("电脑", expected=shown, actual=shown, readback=json.dumps(row, ensure_ascii=False),
                         input="x" * 584 + " " + token,
                         assertion={k: row for k in ("expected", "actual", "readback")})
        self.observation("手机", "fail")
        for chosen in (False, True):
            with self.subTest(chosen=chosen):
                if chosen:
                    self.source["other"] = "other"
                model = self.open()
                record = "evidence/0.json"
                text = atlas.render_text(record, model.selected.original(record), model.selected)[0]
                clause = model.data["requirements"][0]["clauses"][0]
                self.assertEqual(clause["outcomes"], {"电脑": "pass", "手机": "fail"})
                self.assertEqual(clause["evidence"][0]["actual"], json.loads(text)["actual"])
                shown = [text, model.body.decode(), json.dumps(clause["evidence"][0]["assertion"])]
                if shutil.which("node"):
                    views = self.reader_views(model.data, "clause/R17/c")
                    shown.extend([views["clause/R17/c"], views["search"]["clause/R17/c"]])
                for content in shown:
                    self.assertEqual(token in content, chosen, content[:200])
                    if not chosen:
                        self.assertNotIn("avoid-me", content)
                if not chosen:
                    self.assertNotIn(token, atlas_facts.brief(model.data))
                    self.assertIn(atlas_sources.OUTSIDE, clause["evidence"][0]["actual"])

    def test_evidence_text_resolves_real_project_paths_even_when_an_alias_shadows_them(self):
        token = "pc/record.ts"
        for folder in ("mobile", "pc"):
            self.file(folder + "/record.ts", "// 结果")
        row = {"alias": "见 " + token}
        self.observation("电脑", expected="alias：" + row["alias"], actual="alias：" + row["alias"],
                         readback=json.dumps(row, ensure_ascii=False), input=row["alias"],
                         assertion={k: row for k in ("expected", "actual", "readback")})
        original_sources = self.source.copy()
        for bindings, visible in (({"pc": "mobile"}, False), ({"pc": "pc"}, True), ({"desktop": "pc"}, True),
                                  ({"pc": "mobile", "desktop": "pc"}, True), ({"pc": "mobile"}, False),
                                  ({}, False)):
            with self.subTest(bindings=bindings):
                self.source = {**original_sources, **bindings}
                model = self.open()
                key = "evidence/0.json"
                source = json.loads(atlas.render_text(key, model.selected.original(key), model.selected)[0])
                clause = model.data["requirements"][0]["clauses"][0]
                item = clause["evidence"][0]
                self.assertEqual(clause["outcomes"]["电脑"], "pass")
                for field in ("input", "actual", "expected", "readback"):
                    self.assertEqual(item[field], source[field])
                    self.assertEqual(token in item[field], visible)
                self.assertEqual(token in json.dumps(item["assertion"]), visible)
                if shutil.which("node"):
                    views = self.reader_views(model.data, "clause/R17/c")
                    self.assertEqual(token in views["clause/R17/c"], visible)
                    self.assertEqual(token in views["search"]["clause/R17/c"], visible)

    def test_model_projection_keeps_unselected_result_details_out_of_search_and_changes(self):
        secret = self.file("secret.md", "未获选原文")
        checksum = sha256(secret.read_bytes()).hexdigest()
        row = dict(detail="见[说明](secret.md)", source="secret.md", recordedAt="2026-01-01",
                   sourceBinding={"status": "bound", "sha256": checksum})
        task = dict(**row, id="T1", title="任务", contexts=[],
                    results=[dict(**row, context=None, gap="涉及未获选原文")])
        note = dict(row, source="口头交接", sourceBinding={"status": "text"}, detail="见[说明[旧版]](secret.md)")
        other = dict(**note, id="T2", title="交接记录", contexts=[],
                     results=[dict(**note, context=None, gap="检查 secret.md内容")])
        model = dict(schema="project-panorama/1", revision=1, tasks=[task, other], features=[], requirements=[])
        self.file("model.json", json.dumps(model, ensure_ascii=False))
        result = atlas.Atlas(self.root, {"m": "model.json"}, {})
        self.server(result)
        key = result.selected.files["m/model.json"]["key"]
        shown = (self.get("/api/atlas/file?snapshot=" + result.version + "&id=" + key).decode()
                 + self.get("/api/atlas").decode() + atlas_facts.brief(result.data))
        for token in ("secret.md", "未获选原文", checksum):
            self.assertNotIn(token, shown)
        self.assertIn("note", result.data["changes"][0]["source"])
        self.assertIn("引用超出", result.data["tasks"][0]["results"][0]["detail"])
        self.assertEqual(result.data["tasks"][1]["title"], "交接记录")
        self.assertIn("引用超出", result.data["changes"][1]["detail"])
        selected = atlas.Atlas(self.root, {"m": "model.json", "doc": "secret.md"}, {})
        self.assertEqual(selected.data["changes"][0]["source"]["file"], "doc/secret.md")
        self.assertIn("未获选原文", selected.data["tasks"][0]["results"][0]["gap"])

    def test_only_the_canonical_project_model_keeps_the_larger_reader_limit(self):
        task = dict(detail="试用。" * 840, source="本地记录", sourceBinding={"status": "text"},
                    recordedAt="2026-01-01", title="任务", contexts=[], results=[])
        model = dict(schema="project-panorama/1", revision=288, features=[], requirements=[],
                     tasks=[dict(task, id="task-" + str(i)) for i in range(288)])
        raw = json.dumps(model, ensure_ascii=False).encode()
        self.assertGreater(len(raw), reader.MAX_BYTES)
        path = ".requirements/panorama/model.json"
        self.file(path, raw)
        self.file("other/model.json", raw)
        selected = atlas.Atlas(self.root, {"m": path, "other": "other/model.json"}, {})
        self.assertEqual(selected.selected.original("m/model.json"), raw)
        self.assertEqual(selected.data["progress"]["history"], 288)
        self.assertNotIn("other/model.json", selected.selected.files)
        with (self.root / path).open("r+b") as stream:
            stream.truncate(reader.PROJECT_FILE_LIMIT + 1)
        self.assertFalse(atlas.Atlas(self.root, {"m": path}, {}).selected.files)

    def test_risk_text_keeps_legacy_snapshot_and_explicit_sources_stay_scoped(self):
        message = "请核对 R17 和 T2，旧行 515，现行 320"
        original = self.open()
        self.guide["risks"] = [message, message]
        old = self.open()
        self.assertEqual(old.version, atlas_sources.digest(dict(
            guide=self.guide, files=original.selected.fingerprint, facts=dict(original.facts, risks=[message]))))
        self.assertEqual(old.data["riskLinks"], [[]])
        saved = dict(schema="lw-map/1", guide=old.guide, version=old.version,
                     files={k: v["sha256"] for k, v in old.selected.files.items()})
        self.assertEqual(atlas.Atlas(self.root, self.source, saved).data, old.data)

        title = "R17 · 刷新列表　待确认"
        self.clause["conflict"] = "仍需核对"
        first = dict(title=title, source="client/save.ts#L1")
        self.guide["risks"].extend([
            first, first, dict(title=title, source="api/save.ts#L1"),
            dict(title="行号待核", source="product/spec.md#L515", quote="第 1 条"),
            dict(title="不可见的内部说明", source="other/avoid-me.md#L42", quote="private-string", sha256="b" * 64),
        ])
        model = self.open()
        self.assertEqual(model.data["risks"], [message, title, "行号待核", atlas.OUTSIDE])
        literal, shared, stale, hidden = model.data["riskLinks"]
        self.assertEqual(literal, [])
        self.assertEqual(shared, [dict(kind="source", source=dict(file=f"{alias}/save.ts", line=1))
                                  for alias in ("client", "api")] + [dict(kind="clause", id="R17", clause="c")])
        self.assertEqual(stale[0]["source"], dict(file="product/spec.md", line=0, oldLine=515,
                                                 candidates=[2], note="位置已变，待确认"))
        self.assertEqual(set(hidden[0]["source"]), {"note"})
        self.assertEqual(model.guide["risks"][-1], dict(title=atlas.OUTSIDE, source=atlas.OUTSIDE))
        saved.update(guide=model.guide, version=model.version)
        self.assertEqual(atlas.Atlas(self.root, self.source, saved).data, model.data)
        public = json.dumps(model.guide, ensure_ascii=False) + model.body.decode() + atlas_facts.brief(model.data)
        for secret in ("不可见的内部说明", "avoid-me", "private-string", "b" * 64):
            self.assertNotIn(secret, public)

    def test_risk_source_remap_distinguishes_project_paths_from_portable_aliases(self):
        self.file("copy/save.ts", (self.root / "server/save.ts").read_bytes())
        self.source["otherApi"] = "copy"
        swapped = dict(self.source, api="copy", otherApi="server")
        for pin in ("server/save.ts#L1", "api/save.ts#L1"):
            self.guide["risks"] = [dict(title="核对写入", source=pin)]
            model = self.open()
            saved = dict(schema="lw-map/1", guide=model.guide, version=model.version,
                         files={k: v["sha256"] for k, v in model.selected.files.items()})
            self.assertEqual(atlas.Atlas(self.root, self.source, saved).version, model.version)
            remap = atlas.Atlas(self.root, swapped, self.guide)
            self.assertEqual(model.selected.fingerprint, remap.selected.fingerprint)
            if pin.startswith("api/"):
                self.assertEqual(atlas.Atlas(self.root, swapped, saved).version, model.version)
            else:
                self.assertEqual(remap.data["riskLinks"][0][0]["source"]["file"], "otherApi/save.ts")
                with self.assertRaisesRegex(ValueError, "已保存版本"):
                    atlas.Atlas(self.root, swapped, saved)

    def test_bom_byte_pin_and_ambiguous_quote(self):
        pin = self.pin("product/spec.md#L2")
        pin["quote"] = "第 1 条"
        self.clause["source"] = pin
        self.assertNotIn("note", self.verdict("未验证")["source"])
        text = self.product.read_text(encoding="utf-8-sig")
        self.product.write_bytes(text.encode())
        self.assertIn("原件已变", self.verdict("未验证")["source"]["note"])
        self.product.write_bytes("新开头\n修改\n第 1 条\n第 1 条".encode())
        changed = self.verdict("未验证")["source"]
        self.assertEqual(changed["candidates"], [3, 4])
        self.assertEqual(changed["line"], 0)
        self.assertEqual(changed["oldLine"], 2)

    def test_fail_beats_partial_in_both_orders(self):
        for first in ("手机", "电脑"):
            other = "电脑" if first == "手机" else "手机"
            for a, b, expected in (("pass", None, "部分完成"), ("fail", None, "存在缺口"),
                                   ("pass", "fail", "存在缺口"), ("fail", "pass", "存在缺口"),
                                   ("fail", "fail", "存在缺口"), ("pass", "pass", "已满足")):
                with self.subTest(first=first, a=a, b=b):
                    self.clause["evidence"].clear()
                    self.observation(first, a)
                    if b:
                        self.observation(other, b)
                    clause = self.verdict(expected)
                    self.assertEqual(clause["outcomes"], {first: a, other: b or "unknown"})

    def test_rule_conflict_keeps_known_failures(self):
        self.clause["conflict"] = "是否应发送给店长待确认"
        self.observation("手机", "fail")
        self.assertEqual(self.verdict("待确认")["outcomes"]["手机"], "fail")

    def test_stale_version_mock_or_empty_success_are_not_assertions(self):
        for extra in (dict(kind="mock"), dict(environment="mock-api"), dict(actual=""), dict(readback=""),
                      dict(expected=""), dict(version="0"), dict(at="2026-01-01"), dict(clause="different"),
                      dict(product=self.pin("client/save.ts")), dict(implementations=[])):
            self.observation("电脑", **extra)
        self.clause["evidence"].append({"kind": "real", "status": "pass", "target": "手机", "exit": 0})
        self.file("client/unrelated.ts", "no relation")
        self.observation("电脑", implementations=[self.pin("client/unrelated.ts")])
        self.assertTrue(all(not item["valid"] for item in self.verdict("未验证")["evidence"]))

    def test_all_implementations_for_each_target_are_required(self):
        self.file("client/phone.ts", "save()")
        self.clause["refs"] = [{"source": "client/save.ts", "targets": ["电脑"]},
                               {"source": "client/phone.ts", "targets": ["手机"]}, "api/save.ts"]
        self.observation("电脑", implementations=[self.pin("client/save.ts")])
        self.verdict("未验证")
        self.file("server/save.ts", "changed()")
        self.verdict("未验证")
        self.observation("电脑")
        self.verdict("部分完成")
        self.observation("手机", implementations=[self.pin("client/phone.ts"), self.pin("api/save.ts")])
        self.verdict("已满足")
        self.file("client/phone.ts", "changed()")
        self.assertEqual(self.verdict("部分完成")["outcomes"], {"电脑": "pass", "手机": "unknown"})
        self.clause["refs"].append("api/unavailable.ts")
        self.verdict("未验证")

    def test_business_values_and_readback_must_support_claimed_verdict(self):
        self.clause["targets"] = ["电脑"]
        for values in (None, {}, {"expected": {}, "actual": {}, "readback": {}},
                       {"expected": {"count": 1}, "actual": {"count": True}, "readback": {"count": 1}},
                       {"expected": {"value": "new"}, "actual": {"value": "old"}, "readback": {"value": "old"}},
                       {"expected": {"value": "new"}, "actual": {"value": "new"}, "readback": {"method": "GET"}},
                       {"expected": {"value": "new"}, "actual": {"value": "new"}, "readback": {"value": "old"}}):
            self.observation("电脑", actual="显示旧值", readback="重新查询仍显示旧值", assertion=values)
        self.observation("电脑", actual="显示旧值", readback="GET")
        self.observation("电脑", readback="GET /list")
        self.assertTrue(all(not e["valid"] for e in self.verdict("未验证")["evidence"]))
        self.observation("电脑", actual="列表：显示旧值", readback="列表：显示旧值")
        self.observation("电脑", actual="保存后列表展示了更新值", readback="重新打开页面，查到新值")
        self.assertTrue(all(not e["valid"] for e in self.verdict("未验证")["evidence"]))
        self.observation("电脑", actual='{"列表":"显示新值"}', readback="列表：显示新值")
        self.verdict("已满足")

    def test_feature_summary_uses_only_explicit_links_and_retains_failed_observations(self):
        self.guide["features"].append(dict(id="other", title="其他操作"))
        req = self.guide["requirements"][0]
        req["features"].append("other")
        req["clauses"].append(dict(id="unlinked", title="还未明确功能"))
        self.observation("手机", "fail")
        self.observation("电脑")
        data = self.open().data
        save, other = data["features"]
        self.assertEqual(save["verification"], "存在缺口 1 条")
        self.assertEqual(other["verification"], "尚未实测")
        self.assertIn(save["verification"], atlas_facts.brief(data))
        self.clause["conflict"] = "等待业务决定"
        self.assertIn("待确认项含实测失败", self.open().data["features"][0]["verification"])
        self.source.pop("evidence")
        self.clause.pop("conflict")
        self.assertEqual(self.open().data["features"][0]["verification"], "未验证 1 条")

        self.guide["roles"] = ["门店"]
        self.guide["features"][0]["role"] = "门店、运营指导"
        self.guide["features"][1]["role"] = "门店、 审核系统、运营/客服"
        self.guide["features"].append(dict(id="query", title="查询"))
        req["features"].append("query")
        req["clauses"].extend([dict(id="check", title="检查必填项", feature="save"),
                               dict(id="show", title="保存后回显", feature="save"),
                               dict(id="review", title="审核通过", feature="other")])
        chat = atlas_facts.brief(self.open().data).splitlines()
        self.assertIn("参与角色  门店、运营指导、审核系统、运营/客服、店长、服务端", chat)
        self.assertIn("本功能核对  未验证 3 条", chat)
        start = chat.index("R17 · 需求共 5 条，明确关联本功能 3 条")
        self.assertEqual(chat[start + 1:start + 6], [
            "R17 · 刷新列表　未验证 · 电脑未验证、手机未验证",
            "R17 · 还未明确功能　未验证 · 完整流程未验证",
            "R17 · 检查必填项　未验证 · 完整流程未验证",
            "R17 · 保存后回显　未验证 · 完整流程未验证",
            "R17 · 审核通过　未验证 · 完整流程未验证",
        ])
        self.guide["focus"] = "query"
        chat = atlas_facts.brief(self.open().data).splitlines()
        self.assertIn("本功能核对  暂无明确关联的条款", chat)
        self.assertIn("R17 · 需求共 5 条，明确关联本功能 0 条", chat)

    def test_one_task_pass_does_not_cover_another_task_or_case(self):
        self.clause.update(targets=["电脑"], tasks=["T1", "T2"])
        self.observation("电脑", task="T1", case="C1")
        self.verdict("未验证")
        self.observation("电脑", task="T2", case="C1")
        self.verdict("已满足")
        self.clause["evidence"].append({"kind": "real", "target": "电脑", "task": "T2", "case": "C2"})
        self.verdict("未验证")
        self.observation("电脑", "fail", task="T1", case="C2")
        self.verdict("存在缺口")

    def test_brief_uses_current_references_without_changing_the_saved_facts(self):
        self.clause.update(targets=["电脑"])
        self.observation("电脑", task="T1", case="C1", round=1)
        self.observation("电脑", task="T1", case="C1", round=2)
        self.observation("电脑", task="T2", case="C2", version="0")
        self.clause["evidence"].append(dict(kind="mock", target="电脑", task="T3"))
        model = self.open()
        clause = model.data["requirements"][0]["clauses"][0]
        self.assertEqual(model.data["taskReferences"]["R17"]["c"], dict(ids=["T1"], pending=[]))
        self.assertEqual(clause["tasks"], [])
        self.assertNotIn("taskReferences", model.facts)
        self.assertEqual(model.facts["requirements"], model.data["requirements"])
        self.assertEqual(model.version, model._version(model.selected.sources))
        self.assertEqual(atlas_facts.brief(model.data).count("缺少任务原件 · T1"), 1)
        self.assertTrue(clause["evidence"][0]["historical"])
        self.assertTrue(clause["evidence"][2]["historical"])
        self.clause["evidence"][1].update(task="T1", case="C1", round=2)
        self.guide["sources"].append(dict(id="evidence", files=["0.json", "2.json"]))
        missing = self.open().data
        clause = missing["requirements"][0]["clauses"][0]
        self.assertEqual(missing["taskReferences"]["R17"]["c"], dict(ids=[], pending=["T1"]))
        self.assertEqual(clause["status"], "未验证")
        self.assertNotIn("缺少任务原件", atlas_facts.brief(missing))
        self.assertIn("任务引用待核对 · T1", atlas_facts.brief(missing))

    def test_case_identity_only_in_the_original_is_required_even_when_unavailable(self):
        self.clause.update(targets=["电脑"], tasks=["T1"])
        self.observation("电脑", task="T1", case="C1")
        self.observation("电脑", task="T1", case="C2")
        self.verdict("已满足")
        path = self.root / "proofs/1.json"
        original = path.read_bytes()
        path.unlink()
        self.verdict("未验证")
        path.write_bytes(original + b"\n")
        self.verdict("未验证")
        path.write_bytes(original)
        self.verdict("已满足")
        self.guide["sources"].append({"id": "evidence", "files": ["0.json"]})
        self.verdict("未验证")
        self.guide["sources"][-1]["files"].append("1.json")
        self.verdict("已满足")
        self.guide["sources"].pop()
        self.clause["evidence"].clear()
        self.observation("电脑", task="T1", case="C1", round=1)
        self.observation("电脑", task="T1", case="C2", round=2)
        self.verdict("未验证")
        self.observation("电脑", task="T1", case="C1", round=2)
        self.assertTrue(self.verdict("已满足")["evidence"][0]["historical"])

    def test_missing_new_round_with_the_same_case_cannot_reactivate_an_old_pass(self):
        self.clause.update(targets=["电脑"], tasks=["T1"])
        for n, verdict in enumerate(("pass", "fail"), 1):
            keys = dict(task="T1", case="C1", round=n)
            self.observation("电脑", verdict, **keys)
            self.clause["evidence"][-1].update(keys)
        self.verdict("存在缺口")
        self.guide["sources"].append({"id": "evidence", "files": ["0.json"]})
        missing = self.verdict("未验证")
        self.assertTrue(missing["evidence"][0]["historical"])
        self.assertEqual(missing["evidence"][1]["round"], 2)
        self.clause["evidence"][1].pop("round")
        self.verdict("未验证")
        self.guide["sources"][-1]["files"].append("1.json")
        self.verdict("存在缺口")
        self.clause["evidence"][1]["round"] = 2
        self.observation("电脑", task="T1", case="C1", round=2)
        self.guide["sources"][-1]["files"] = ["0.json", "2.json"]
        self.verdict("未验证")
        self.observation("电脑", task="T1", case="C1", round=3)
        self.guide["sources"][-1]["files"].append("3.json")
        self.verdict("已满足")

    def test_same_case_original_without_input_blocks_another_pass_in_either_order(self):
        self.clause.update(targets=["电脑"], tasks=["T1"])
        identity = dict(task="T1", case="C1", round=1)
        for first in ("pass", "fail"):
            for missing in ("pass", "fail"):
                with self.subTest(first=first, missing=missing):
                    self.clause["evidence"].clear()
                    order = [first, "fail" if first == "pass" else "pass"]
                    for state in order:
                        self.observation("电脑", state, input="条件一" if state == "pass" else "条件二", **identity)
                    index = order.index(missing)
                    path = self.root / "proofs" / f"{index}.json"
                    original = json.loads(path.read_bytes())
                    for remove in (True, False):
                        record = dict(original)
                        if remove:
                            del record["input"]
                        path.write_text(json.dumps(record))
                        self.clause["evidence"][index]["source"] = self.pin(f"evidence/{index}.json")
                        expected = "未验证" if remove and missing == "fail" else "存在缺口"
                        result = self.verdict(expected)
                        self.assertEqual(result["evidence"][index]["valid"], not remove)
                        if remove:
                            self.assertIn("输入", result["evidence"][index]["reason"])
        self.clause["evidence"].clear()
        self.observation("电脑", "fail", input="   ", **identity)
        self.observation("电脑", **dict(identity, round=2))
        self.verdict("已满足")

    def test_same_case_must_verify_each_original_before_crediting_a_sibling_pass(self):
        self.clause.update(targets=["电脑"], tasks=["T1"])
        self.guide["requirements"][0]["design"] = "product/spec.md#L1"
        identity = dict(task="T1", case="C1", round=1, design=self.pin("product/spec.md#L1"))
        for order in (("pass", "fail"), ("fail", "pass")):
            self.clause["evidence"].clear()
            for state in order:
                self.observation("电脑", state, input="甲" if state == "pass" else "乙", **identity)
            for index, state in enumerate(order):
                path = self.root / "proofs" / f"{index}.json"
                original = json.loads(path.read_bytes())
                for key in ("readback", "expected", "actual", "assertion", "at", "environment",
                            "status", "product", "design", "implementations"):
                    with self.subTest(order=order, state=state, key=key):
                        incomplete = dict(original)
                        del incomplete[key]
                        path.write_text(json.dumps(incomplete))
                        self.clause["evidence"][index]["source"] = self.pin(f"evidence/{index}.json")
                        result = self.verdict("未验证" if state == "fail" else "存在缺口")
                        self.assertFalse(result["evidence"][index]["valid"])
                path.write_text(json.dumps(original))
                self.clause["evidence"][index]["source"] = self.pin(f"evidence/{index}.json")
                self.verdict("存在缺口")
        # Only an independently complete later round can retire this case's gap.
        self.observation("电脑", **dict(identity, round=2))
        self.verdict("已满足")

    def test_both_ends_need_product_fields_even_when_transport_labels_are_translated(self):
        for data, expected in (({"HTTP状态": 200}, "未验证"), ({"HTTP 请求状态": 200, "字节数": 34}, "未验证"),
                               ({"网络响应耗时": 20}, "未验证"), ({"未知字段": 0}, "未验证"),
                               ({"状态": "待处理"}, "已满足"), ({"业务": {"批次可用": False}}, "已满足"),
                               ({"business": {"inputValid": False}}, "已满足"),
                               ({"business": {"credit_total": 0}}, "已满足")):
            with self.subTest(data=data):
                self.clause["evidence"].clear()
                text = json.dumps(data, ensure_ascii=False)
                for target in self.clause["targets"]:
                    self.observation(target, actual=text, expected=text, readback=text,
                                     assertion={k: data for k in ("expected", "actual", "readback")})
                self.verdict(expected)

    def test_same_transport_result_on_both_ends_cannot_supply_business_evidence(self):
        for data, expected in (({"Retry-After": 30}, "未验证"), ({"status": 200, "Retry-After": 30}, "未验证"),
                               ({"status": 200, "Unknown": "abc"}, "未验证"), ({"Link": "next"}, "未验证"),
                               ({"status": "已部署v1"}, "未验证"), ({"状态": "部署完成！"}, "未验证"),
                               ({"business": {"order": {"state": "released v1"}}}, "未验证"),
                               ({"response": {"Priority": 2}}, "未验证"), ({"headers": {"priority": 0}}, "未验证"),
                               ({"business": {"order": {"priority": 0}}}, "已满足"),
                               ({"业务": {"工单": {"priority": False}}}, "已满足"), ({"status": "已撤回"}, "已满足"),
                               ({"amount": 200}, "已满足"), ({"次数": 0}, "已满足"), ({"recipients": []}, "已满足"),
                               ({"authorized": False}, "已满足"), ({"申请状态": "已撤回"}, "已满足")):
            with self.subTest(data=data):
                self.clause["evidence"].clear()
                text = json.dumps(data)
                for target in self.clause["targets"]:
                    self.observation(target, actual=text, expected=text, readback=text,
                                     assertion={k: data for k in ("expected", "actual", "readback")})
                clause = self.verdict(expected)
                self.assertTrue(all(row["valid"] == (expected == "已满足") for row in clause["evidence"]))

    def test_command_and_transport_metadata_do_not_prove_business_values(self):
        self.clause["targets"] = ["电脑"]
        for sample in ({"exitCode": 0}, {"exit_code": 0}, {"status": 200}, {"returnCode": 0},
                       {"ok": True}, {"success": True}, {"nested": {"退出码": 0}}, {"result": []},
                       {"results": [{"exitCode": 0}]}):
            self.observation("电脑", assertion={k: sample for k in ("expected", "actual", "readback")})
        for result in ("命令退出0", "exit code 0", "HTTP 200", "200 OK"):
            self.observation("电脑", readback=result)
        self.assertFalse(any(p["valid"] for p in self.verdict("未验证")["evidence"]))
        text = "canWithdraw：false；pending：0"
        self.observation("电脑", actual=text, expected=text, readback=text,
                         assertion={k: {"canWithdraw": False, "pending": 0}
                                    for k in ("expected", "actual", "readback")})
        self.verdict("已满足")

    def test_dual_transport_headers_are_not_business_observations_even_when_all_values_match(self):
        for data in ({"status": 200, "connection": "keep-alive"}, {"response": "HTTP 200 OK, 0 bytes"},
                     {"requestHeaders": {"Accept": "application/json"}}, {"responseBytes": 0}):
            text = json.dumps(data)
            for target in self.clause["targets"]:
                self.observation(target, actual=text, expected=text, readback=text,
                                 assertion={k: data for k in ("expected", "actual", "readback")})
            clause = self.verdict("未验证")
            self.assertFalse(any(e["valid"] for e in clause["evidence"]))

    def test_requirement_and_clause_need_their_own_current_sources(self):
        requirement = self.guide["requirements"][0]
        requirement["source"] = dict(source="product/spec.md", sha256="1" * 64)
        for target in self.clause["targets"]:
            self.observation(target)
        self.verdict("未验证")
        requirement["source"] = self.pin("product/spec.md")
        self.verdict("已满足")
        self.guide["features"][0]["source"] = dict(source="client/save.ts", sha256="2" * 64)
        self.verdict("未验证")
        self.guide["features"][0]["source"] = self.pin("client/save.ts")
        self.verdict("已满足")
        self.file("rules/parent.md", "# 保存需求")
        requirement["source"] = self.pin("product/parent.md")
        self.verdict("未验证")
        for target in self.clause["targets"]:
            self.observation(target, requirementSource=self.pin("product/parent.md"))
        self.verdict("已满足")
        self.file("rules/parent.md", "# 修订")
        self.verdict("未验证")

    def test_changed_inputs_revoke_a_previous_pass(self):
        self.clause["targets"] = ["电脑"]
        self.observation("电脑")
        self.verdict("已满足")
        for name in ("client/save.ts", "rules/spec.md", "proofs/0.json", "server/save.ts"):
            path = self.root / name
            original = path.read_bytes()
            self.file(name, original + b"\n")
            self.verdict("未验证")
            self.file(name, original)
            self.verdict("已满足")
        self.source.pop("evidence")
        self.verdict("未验证")
        self.source["evidence"] = "proofs"
        self.verdict("已满足")

    def test_loopback_api_denies_catalog_cross_site_and_foreign_snapshots(self):
        self.file("rules/prompt.md", "[超出](../other/avoid-me.md) <img src='https://example.invalid'>")
        pic = self.file("rules/example.png", b"\x89PNG\r\n\x1a\nexample")
        model = self.open()
        self.server(model)
        self.assertIn("atlas.js", self.get("/").decode())
        self.assertEqual(json.loads(self.get("/api/atlas"))["snapshot"], model.version)
        self.get("/api/catalog", 404)
        self.get("/api/atlas", 403, headers={"Sec-Fetch-Site": "cross-site"})
        self.get("/api/atlas", 405, method="POST")
        self.get("/api/atlas/file?id=unknown", 409)
        route = "/api/atlas/file?snapshot=" + model.version + "&id="
        self.get(route + "../other", 404)
        self.get(route + "x&id=y", 404)
        text = self.get(route + model.selected.files["product/prompt.md"]["key"]).decode()
        self.assertNotIn("example.invalid", text)
        self.assertNotIn("avoid-me", text)
        self.assertEqual(self.get(route + model.selected.files["product/example.png"]["key"]), pic.read_bytes())

    def test_changed_or_denied_source_closes_all_routes_until_reselected(self):
        model = self.open()
        self.server(model)
        self.get("/api/atlas")
        path = "/api/atlas/file?snapshot=" + model.version + "&id=" + model.selected.files["api/save.ts"]["key"]
        raw = self.product.read_bytes()
        self.product.write_bytes(b"new version")
        for route in (path, "/api/atlas", "/api/atlas/check?snapshot=" + model.version):
            self.assertNotIn("店长", self.get(route, 409).decode())
        self.product.write_bytes(raw)
        with patch.object(model.selected, "original", side_effect=AssertionError("denied read")):
            self.get(path, 409)
        self.get("/api/atlas", 409)
        self.get("/api/atlas?reselect=" + model.version)
        self.get(path)
        if os.name != "nt":
            self.product.chmod(0)
            self.get("/api/atlas", 409)
            self.product.chmod(0o600)
            self.get("/api/atlas?reselect=" + model.version)
            self.product.unlink()
            self.product.symlink_to(self.root / "other/avoid-me.md")
            self.get("/api/atlas", 409)

    def test_last_check_catches_an_in_flight_change(self):
        model = self.open()
        self.server(model)
        def change(*args):
            self.product.write_bytes(b"replacement")
            return "unreleased-response", {}
        with patch.object(atlas, "render_text", side_effect=change):
            response = self.get("/api/atlas/file?snapshot=" + model.version + "&id=" +
                                model.selected.files["api/save.ts"]["key"], 409)
        self.assertNotIn("unreleased-response", response.decode())
        self.assertTrue(model.selected.invalid)

    def test_mapping_is_watched_and_cannot_be_silently_redirected(self):
        file = self.file("local.json", json.dumps(self.source))
        watched = []
        model = atlas.Atlas(self.root, atlas.document(str(file), watched), self.guide, watched)
        self.assertNotIn(str(self.root), model.body.decode())
        file.write_bytes(b'{"client":"other"}')
        with self.assertRaises(reader.ReaderError):
            model.selected.verify()

    def test_no_permission_no_project_write_and_saved_copy_remaps(self):
        model = self.open()
        before = self.snapshot()
        self.assertIn(model.version[:16], model.save_sentence())
        with patch("codex_host.require_decision", side_effect=ValueError("本人未确认")):
            with self.assertRaisesRegex(ValueError, "未确认"):
                model.save()
        for text in ("本机/home/alice", "本机/Users/alice", "本机/private/tmp", "本机/var/log",
                     "本机/tmp/temp", "本机/Volumes/Data", r"本机C:\secret", "本机file:///data",
                     "本机../", "本机..\\", "本机" + str(self.root / "server")):
            with self.subTest(text=text), patch("codex_host.require_decision") as grant:
                unsafe = atlas.Atlas(self.root, self.source, dict(self.guide, extra=[{"details": [text]}]))
                with self.assertRaisesRegex(ValueError, "本机路径"):
                    unsafe.save()
                grant.assert_not_called()
        with self.assertRaisesRegex(ValueError, "本机路径"):
            self.save_map(atlas.Atlas(self.root, self.source, dict(self.guide, extra={"本机/home/user": True})))
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.root / ".requirements").exists())
        permit = dict(thread="t", turn="t1", item="u", sha256="a" * 64)
        with patch("codex_host.require_decision", return_value=permit) as grant:
            path = model.save()
            self.assertEqual(grant.call_args.kwargs["previous"], permit)
            self.assertEqual(path, model.save())
        raw = (self.root / path).read_text(encoding="utf-8")
        self.assertNotIn(str(self.root), raw)
        self.assertNotIn("private-string", raw)
        saved = json.loads(raw)
        self.assertEqual(saved["decision"], permit)
        self.assertEqual(saved["guide"], self.guide)
        for name in self.source.values():
            shutil.copytree(self.root / name, self.root / "computer2" / name)
        again = atlas.Atlas(self.root / "computer2", self.source, saved)
        self.assertEqual(again.version, model.version)
        self.product.write_bytes(b"another version")
        with self.assertRaisesRegex(ValueError, "已保存版本"):
            atlas.Atlas(self.root, self.source, saved)

    def map_commit(self, root, *files):
        def git(*args):
            return subprocess.run(["git", "-C", str(root), "-c", "core.hooksPath=" + os.devnull,
                                   "-c", "user.name=LW", "-c", "user.email=local@example.invalid",
                                   "-c", "commit.gpgsign=false", *args], check=True, capture_output=True).stdout.strip()
        if not (root / ".git").exists():
            git("init", "-q")
        git("add", "--", *files)
        git("commit", "-qm", "shared map test")
        return git("rev-parse", "HEAD").decode()

    def save_map(self, model):
        permit = dict(thread="t", turn="t1", item="u", sha256="a" * 64)
        with patch("codex_host.require_decision", return_value=permit):
            name = model.save()
        return name, json.loads((model.project / name).read_bytes())

    def preview_map(self, binding, guide, scripts=SCRIPTS):
        args = [sys.executable, "-B", str(scripts / "reader.py"), "--project", str(self.root),
                "--map", "-", "--source", binding, "--preview-save"]
        return subprocess.run(args, input=json.dumps(guide).encode(), capture_output=True, check=True,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout.decode()

    def test_preview_save_requires_the_same_readable_sources_as_publication(self):
        before = self.snapshot()
        for binding, guide, issue in (
            ("prd=missing.md", {}, "prd"),
            ("prd=rules", {"sources": [{"id": "api"}]}, "api"),
            ("prd=rules", {"sources": [{"id": "prd", "files": ["spec.md", "missing.md"]}]}, "未全部可读"),
            ("prd=rules", {"extra": "本机/home/alice"}, "本机路径"),
        ):
            with self.subTest(binding=binding, guide=guide), patch("codex_host.require_decision") as grant:
                model = atlas.Atlas(self.root, atlas.mapping([binding]), guide)
                with self.assertRaisesRegex(ValueError, issue) as saved:
                    model.save()
                grant.assert_not_called()
                with self.assertRaises(subprocess.CalledProcessError) as preview:
                    self.preview_map(binding, guide)
                self.assertEqual(preview.exception.returncode, 2)
                self.assertEqual(preview.exception.stderr.decode().strip(), str(saved.exception))
                self.assertNotIn("确认保存", preview.exception.stdout.decode())
        self.assertEqual(before, self.snapshot())
        model = atlas.Atlas(self.root, {"prd": "rules"}, {})
        preview = self.preview_map("prd=rules", {})
        self.assertIn(model.save_sentence(), preview)
        self.assertEqual(before, self.snapshot())
        with patch("codex_host.require_decision", return_value={"thread": "t"}) as grant:
            model.save()
        self.assertEqual(grant.call_args.args[1], preview.splitlines()[-1])

    def test_save_preflight_rejects_blocked_destinations_and_oversize_records_before_consent(self):
        binding = "prd=rules"

        def reject(guide, reason):
            model = atlas.Atlas(self.root, atlas.mapping([binding]), guide)
            before = self.snapshot()
            with self.assertRaises(subprocess.CalledProcessError) as preview:
                self.preview_map(binding, guide)
            self.assertEqual(preview.exception.returncode, 2)
            self.assertNotIn("确认保存", preview.exception.stdout.decode())
            with patch("codex_host.require_decision") as approval, self.assertRaisesRegex(ValueError, reason) as error:
                model.save()
            approval.assert_not_called()
            self.assertEqual(preview.exception.stderr.decode().strip(), str(error.exception))
            self.assertEqual(before, self.snapshot())

        # The input is below the cap, but the indented record alone exceeds it.
        guide = {"risks": ["x" * 640] * 3230}
        self.assertLess(len(json.dumps(guide)), reader.MAX_BYTES)
        reject(guide, "2 MiB")
        directory = self.file(".requirements", "保留原件")
        reject({}, "目录")
        directory.unlink()
        if os.name != "nt":
            directory.symlink_to(self.root / "other", target_is_directory=True)
            reject({}, "链接")
            self.assertFalse((self.root / "other/atlas").exists())
            directory.unlink()
        model = atlas.Atlas(self.root, atlas.mapping([binding]), {})
        path = self.file(f".requirements/atlas/{model.version}.json", "{}")
        reject({}, "同版地图")
        path.unlink()
        # The destination can still change while the two host reads are underway.

        def decision(*args, previous=None):
            if previous:
                path.write_text("{}", encoding="utf-8")
            return {"thread": "t"}

        with patch("codex_host.require_decision", side_effect=decision), self.assertRaisesRegex(ValueError, "同版地图"):
            model.save()
        self.assertEqual(path.read_bytes(), b"{}")

    def test_save_preflight_checks_write_access_only_where_new_entries_are_needed(self):
        model = atlas.Atlas(self.root, {"prd": "rules"}, {})
        directory = self.root / ".requirements/atlas"
        destination = directory / (model.version + ".json")
        access = os.access

        def deny_write(folder):
            def allowed(path, mode):
                return not (path == folder and mode & os.W_OK) and access(path, mode)
            return patch.object(os, "access", side_effect=allowed)

        for parent, missing in ((self.root, directory.parent), (directory.parent, directory), (directory, destination)):
            parent.mkdir(exist_ok=True)
            with self.subTest(parent=parent.name), patch("codex_host.require_decision") as approval:
                # Also cover access denied by the OS despite writable mode bits.
                with deny_write(parent):
                    with self.assertRaisesRegex(ValueError, "写入"):
                        model.preview_save()
                    with self.assertRaisesRegex(ValueError, "写入"):
                        model.save()
                if os.name != "nt":
                    mode = parent.stat().st_mode
                    parent.chmod(0o555)
                    try:
                        with self.assertRaises(subprocess.CalledProcessError) as preview:
                            self.preview_map("prd=rules", {})
                        self.assertEqual(preview.exception.returncode, 2)
                        self.assertNotIn("确认保存", preview.exception.stdout.decode())
                        self.assertIn("写入", preview.exception.stderr.decode())
                    finally:
                        parent.chmod(mode)
                approval.assert_not_called()
                self.assertFalse(missing.exists())

        # No need to create .requirements again when atlas is already writable.
        with deny_write(directory.parent):
            self.assertEqual(model.preview_save(), model.save_sentence())
            name, _ = self.save_map(model)
        before = self.snapshot()
        mode = directory.stat().st_mode
        if os.name != "nt":
            directory.chmod(0o555)
        try:
            self.assertIn(model.save_sentence(), self.preview_map("prd=rules", {}))
            with patch.object(atlas, "atomic", side_effect=AssertionError("same map must be reused")):
                self.assertEqual(self.save_map(model)[0], name)
            self.assertEqual(self.snapshot(), before)
        finally:
            if os.name != "nt":
                directory.chmod(mode)

    def test_claude_save_preview_hands_off_to_codex_without_a_confirmation(self):
        scripts = self.root / ".claude/skills/requirement-flow/scripts"
        scripts.mkdir(parents=True)
        for source in SCRIPTS.glob("*.py"):
            shutil.copyfile(source, scripts / source.name)
        previous = None
        for text in ("允许改期", "禁止改期"):
            self.product.write_text(text, encoding="utf-8")
            before = self.snapshot()
            model = atlas.Atlas(self.root, {"prd": "rules/spec.md"}, {})
            fingerprint = f"[{model.version[:16]}]"
            self.assertNotEqual(fingerprint, previous)
            previous = fingerprint
            codex = self.preview_map("prd=rules/spec.md", {})
            preview = self.preview_map("prd=rules/spec.md", {}, scripts)
            self.assertIn(model.save_sentence(), codex)
            self.assertIn(fingerprint, codex)
            self.assertIn(fingerprint, preview)
            self.assertIn("prd prd 可读", preview)
            self.assertIn("Codex 桌面", preview)
            self.assertIn("--preview-save", preview)
            self.assertIn("--save-map", preview)
            self.assertNotIn("确认保存", preview)
            self.assertEqual(self.snapshot(), before)
            self.assertFalse((self.root / ".requirements").exists())

    def test_unborn_source_requires_reselection_even_after_the_original_first_commit(self):
        server = self.root / "server"
        subprocess.run(["git", "init", "-q", str(server)], check=True)
        self.file("independent/save.ts", (server / "save.ts").read_bytes())
        self.map_commit(self.root / "independent", "save.ts")
        bindings = {"api": "server"}
        guide = {"sources": [{"id": "api", "version": "人工版本"}]}
        before = self.snapshot()
        model = atlas.Atlas(self.root, bindings, guide)
        self.assertEqual(model.selected.revisions, {"api": ""})
        self.assertIn("api/save.ts", model.selected.files)
        preview = self.preview_map("api=server", guide)
        self.assertIn("首个提交", preview)
        self.assertNotIn("确认保存", preview)
        with patch("codex_host.require_decision") as grant, self.assertRaisesRegex(ValueError, "首个提交.*重新选择"):
            model.save()
        grant.assert_not_called()
        self.assertEqual(self.snapshot(), before)

        # Format written before the save guard. Identical bytes and a manual
        # version cannot identify either this repo or its first commit.
        old = dict(schema="lw-map/1", guide=guide, version=model.version, heads={"api": ""},
                   files={k: v["sha256"] for k, v in model.selected.files.items()})
        path = self.file("old-map.json", json.dumps(old))
        for source in ("server", "independent"):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "已保存版本.*历史.*重新选择"):
                atlas.Atlas(self.root, {"api": source}, atlas.document(path, []))
        first = self.map_commit(server, "save.ts")
        with self.assertRaisesRegex(ValueError, "已保存版本.*历史.*重新选择"):
            atlas.Atlas(self.root, bindings, atlas.document(path, []))
        fresh = atlas.Atlas(self.root, bindings, guide)
        _, saved = self.save_map(fresh)
        self.assertEqual(saved["heads"], {"api": first})
        self.assertEqual(atlas.Atlas(self.root, bindings, saved).version, fresh.version)
        self.assertEqual(json.loads(path.read_bytes()), old)

    def test_unborn_nested_source_cannot_borrow_a_checkout_with_identical_files(self):
        repo = self.file("team/repo/page.ts", "submit()").parent
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        other = self.file("copy/repo/page.ts", "submit()").parent
        self.map_commit(other, "page.ts")
        for spec in ({"id": "team"}, {"id": "team", "files": ["repo/page.ts"]}):
            with self.subTest(spec=spec):
                model = atlas.Atlas(self.root, {"team": "team"}, {"sources": [spec]})
                self.assertEqual(model.selected.revisions, {"team/repo": ""})
                with self.assertRaisesRegex(ValueError, "首个提交"):
                    self.save_map(model)
                old = dict(schema="lw-map/1", guide=model.guide, version=model.version, heads={"team/repo": ""},
                           files={k: v["sha256"] for k, v in model.selected.files.items()})
                for source in ("team", "copy"):
                    with self.assertRaisesRegex(ValueError, "已保存版本.*历史.*重新选择"):
                        atlas.Atlas(self.root, {"team": source}, old)
        self.assertFalse((self.root / ".requirements").exists())

    def test_legacy_map_without_nested_history_needs_reselection(self):
        repo = self.file("team/repo/page.ts", "submit()").parent
        self.map_commit(repo, "page.ts")
        bindings = {"team": "team"}
        model = atlas.Atlas(self.root, bindings, {})
        _, saved = self.save_map(model)
        self.assertEqual(atlas.Atlas(self.root, bindings, saved).version, model.version)
        legacy = {k: v for k, v in saved.items() if k != "heads"}
        sources = [{k: v for k, v in s.items() if k not in ("scope", "nestedHeads")} for s in model.selected.sources]
        legacy["version"] = atlas_sources.digest(dict(guide={}, files=model.selected.fingerprint,
                                                      facts=dict(model.facts, sources=sources)))
        with self.assertRaisesRegex(ValueError, "已保存版本.*历史.*重新选择"):
            atlas.Atlas(self.root, bindings, legacy)

    def test_filename_source_id_survives_preview_save_and_remap_only_in_source_declarations(self):
        self.file("machine/service/save.ts", (self.root / "server/save.ts").read_bytes())
        for narrow in (False, True):
            spec = {"id": "api.js", "kind": "service"}
            if narrow:
                self.file("server/unlisted.ts", "private-string")
                self.file("machine/service/unlisted.ts", "other contents")
                spec.update(files=["save.ts"], label="unlisted.ts", version="服务版 2")
            guide = dict(title="api.js", sources=[spec], summary="api.js/unlisted.ts",
                         extra={"sources": [{"id": "api.js", "files": ["save.ts"]}]},
                         risks=[dict(title="保存需核对", source="api.js/save.ts#L1"),
                                dict(title="隐藏的说明", source="api.js/unlisted.ts#L1", quote="private-string")])
            with self.subTest(narrow=narrow):
                model = atlas.Atlas(self.root, {"api.js": "server"}, guide)
                preview = self.preview_map("api.js=server", guide)
                self.assertIn(model.save_sentence(), preview)
                self.assertIn("api.js " + (atlas.OUTSIDE if narrow else "api.js"), preview)
                _, saved = self.save_map(model)
                public = saved["guide"]
                self.assertEqual(public["sources"][0]["id"], "api.js")
                self.assertEqual(public["sources"][0].get("files"), spec.get("files"))
                self.assertEqual(public["title"], atlas.OUTSIDE)
                self.assertEqual(public["extra"]["sources"], [{"id": atlas.OUTSIDE, "files": [atlas.OUTSIDE]}])
                live = atlas.Atlas(self.root / "machine", {"api.js": "service"}, saved)
                self.assertEqual(live.version, model.version)
                self.assertEqual(live.data["riskLinks"][0], [dict(kind="source", source=dict(file="api.js/save.ts", line=1))])
                self.assertEqual(set(live.data["riskLinks"][1][0]["source"]), {"note"})
                shown = json.dumps(saved, ensure_ascii=False) + live.body.decode() + preview + atlas_facts.brief(live.data)
                for secret in ("隐藏的说明", "unlisted.ts", "private-string", str(self.root)):
                    self.assertNotIn(secret, shown)
        spec["files"].append("missing.ts")
        partial = atlas.Atlas(self.root, {"api.js": "server"}, guide)
        self.assertEqual(partial.guide["sources"][0]["files"], ["save.ts", atlas.OUTSIDE])
        with self.assertRaisesRegex(ValueError, "未全部可读"):
            self.save_map(partial)

        paths = [f"src/{part}/save.ts" for part in ("home", "private", "var", "Users", "tmp", "Volumes")]
        for name in paths:
            self.file("server/" + name, "submit()\nreadback()")
        self.map_commit(self.root / "server", "src")
        shutil.copytree(self.root / "server", self.root / "machine/service2")
        ref = "api.js/src/home/save.ts"
        for declared, linked in ((True, False), (False, True), (True, True)):
            with self.subTest(declared=declared, linked=linked):
                guide = {"sources": [dict(id="api.js", files=paths) if declared else {"id": "api.js"}]}
                if linked:
                    guide.update(risks=[dict(title="回读", source=ref + "#L1")],
                                 features=[dict(id="save", title="保存", refs=[ref + ":2:3"])],
                                 summary="参考 " + ref + "#L1 和 api.js/src/private/save.ts:2")
                    guide["summary"] += "".join("\n参考 " + ref + suffix for suffix in (
                        "#L1: submit()", ":1-2 说明", "#L1-L2 说明", ":2:3 说明", ":1-L2 说明",
                        "#L1:2 指定", ":1: submit()", ":1-2: submit()", ":2:3: readback()",
                        ":2，回读", "#L1。", " 参考", "：提交", " - 提交", "#L1-2: 提交"))
                model = atlas.Atlas(self.root, {"api.js": "server"}, guide)
                self.assertIn(model.save_sentence(), self.preview_map("api.js=server", guide))
                _, saved = self.save_map(model)
                self.assertEqual(saved["guide"], guide)
                self.assertNotIn(str(self.root), json.dumps(saved))
                live = atlas.Atlas(self.root / "machine", {"api.js": "service2"}, saved)
                self.assertEqual(live.version, model.version)
                self.assertEqual(live.guide, guide)
                if linked:
                    self.assertEqual(live.data["riskLinks"][0][0]["source"], dict(file=ref, line=1))
                    self.assertEqual(live.data["features"][0]["refs"], [dict(file=ref, line=2)])
                    self.assertEqual(live.selected.original(ref), b"submit()\nreadback()")

        guide = dict(sources=[dict(id="api.js", files=paths[:1])], summary="参考 " + ref + "#L1 和 /home/user/private.ts",
                     risks=[dict(title="隐藏的说明", source=path) for path in (
                         "api.js/src/private/save.ts", "api.js/src/../home/save.ts", "api.js//src/home/save.ts",
                         "/home/save.ts", "other/src/home/save.ts", r"api.js\src\home\save.ts")])
        _, saved = self.save_map(atlas.Atlas(self.root, {"api.js": "server"}, guide))
        self.assertEqual(saved["guide"]["summary"], "参考 " + ref + "#L1 和 " + atlas.OUTSIDE)
        self.assertEqual(saved["guide"]["risks"], [dict(title=atlas.OUTSIDE, source=atlas.OUTSIDE)] * 6)
        self.assertEqual(set(saved["files"]), {ref})
        for suffix in (" 本机/home/alice", "/unlisted", r"\unlisted", "#L1/unlisted", ".bak",
                       ":1-2/unlisted", "#L1:2:../unlisted", ":1-L2.bak", ":2:3: 本机/home/alice"):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(ValueError, "本机路径"):
                unsafe = dict(guide, summary="参考 " + ref + suffix)
                self.save_map(atlas.Atlas(self.root, {"api.js": "server"}, unsafe))

    def test_map_only_commit_rechecks_original_and_uses_live_snapshot(self):
        before = self.map_commit(self.root, "client", "server", "rules")
        self.guide["sources"][0]["version"] = "产品第 3 版"
        model = self.open()
        name, saved = self.save_map(model)
        self.assertEqual(saved["heads"], dict.fromkeys(self.source, before))
        self.assertNotIn(str(self.root), json.dumps(saved))
        after = self.map_commit(self.root, name)
        self.assertNotEqual(before, after)
        with self.assertRaises(reader.ReaderError):
            model.answer(None, "/api/atlas/check", "snapshot=" + model.version)
        watched = []
        live = atlas.Atlas(self.root, self.source, atlas.document(name, watched, self.root), watched)
        self.assertNotEqual(live.version, model.version)
        self.assertEqual(live.version, live.data["snapshot"])
        self.assertNotEqual(live.save_sentence(), model.save_sentence())
        for source in live.data["sources"]:
            self.assertEqual(source["head"], after)
            self.assertEqual(source["version"], "产品第 3 版" if source["id"] == "product" else after[:12])
        self.assertEqual(json.loads((self.root / name).read_bytes()), saved)
        with self.assertRaises(reader.ReaderError):
            live.answer(None, "/api/atlas/check", "snapshot=" + model.version)
        self.product.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "已保存版本"):
            atlas.Atlas(self.root, self.source, saved)

    def test_root_map_excludes_its_own_output_and_legacy_requires_exact_revision(self):
        self.map_commit(self.root, "client", "rules", "server")
        bindings = {"workspace": "."}
        model = atlas.Atlas(self.root, bindings, {})
        name, saved = self.save_map(model)
        legacy = dict(saved)
        del legacy["heads"]
        derived = {"riskLinks", "requirementProgress", "taskReferences", "snapshot"}
        facts = {k: v for k, v in model.data.items() if k not in derived}
        facts["sources"] = [{k: v for k, v in src.items() if k != "scope"} for src in facts["sources"]]
        legacy["version"] = atlas_sources.digest(dict(guide={}, files=model.selected.fingerprint, facts=facts))
        self.assertEqual(atlas.Atlas(self.root, bindings, legacy).version, model.version)
        self.map_commit(self.root, name)
        current = atlas.Atlas(self.root, bindings, saved)
        self.assertEqual(current.selected.fingerprint, model.selected.fingerprint)
        self.assertNotEqual(current.version, model.version)
        for bad in (legacy, dict(saved, heads={}), dict(saved, heads={"workspace": "a" * 40})):
            with self.assertRaisesRegex(ValueError, "已保存版本"):
                atlas.Atlas(self.root, bindings, bad)

    def test_shared_map_distinguishes_moved_checkout_sibling_and_unrelated_repository(self):
        server = self.root / "server"
        body = (server / "save.ts").read_bytes()
        self.file("server/another/save.ts", body)
        original = self.map_commit(server, "save.ts", "another/save.ts")
        self.guide["sources"][1]["files"] = ["save.ts"]
        name, saved = self.save_map(self.open())
        self.assertEqual(saved["heads"], {"api": original})
        moved = server.rename(self.root / "other-machine")
        self.source["api"] = str(moved)
        self.file("other-machine/unselected.md", "unselected")
        latest = self.map_commit(moved, "unselected.md")
        live = atlas.Atlas(self.root, self.source, saved)
        self.assertEqual(live.data["sources"][1]["head"], latest)
        self.assertNotIn("unselected", live.body.decode())
        self.file("unrelated/save.ts", body)
        self.map_commit(self.root / "unrelated", "save.ts")
        for path in ("other-machine/another", "unrelated"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "已保存版本"):
                atlas.Atlas(self.root, {**self.source, "api": path}, saved)
        with patch.object(atlas_sources, "unmerged_paths", return_value={"save.ts"}):
            with self.assertRaises(reader.ReaderError):
                live.selected.verify()
            with self.assertRaisesRegex(ValueError, "已保存版本"):
                atlas.Atlas(self.root, self.source, saved)
        self.assertEqual(json.loads((self.root / name).read_bytes()), saved)

    def test_nested_map_rechecks_the_checkout_that_supplied_each_file(self):
        project = self.file("team/repo/page.ts", "submit()").parent
        before = self.map_commit(project, "page.ts")
        bindings = {"team": str(self.root / "team")}
        model = atlas.Atlas(project, bindings, {})
        name, saved = self.save_map(model)
        self.assertEqual(saved["heads"], {"team/repo": before})
        latest = self.map_commit(project, name)
        with self.assertRaises(reader.ReaderError):
            model.selected.verify()
        live = atlas.Atlas(project, bindings, saved)
        self.assertEqual(live.data["sources"][0]["nestedHeads"], {"team/repo": latest})
        self.assertNotEqual(live.version, model.version)
        self.file("copy/repo/page.ts", "submit()")
        with self.assertRaisesRegex(ValueError, "已保存版本"):
            atlas.Atlas(project, {"team": str(self.root / "copy")}, saved)

    def test_saved_map_requires_full_files_and_evidence_version(self):
        self.observation("电脑")
        _, saved = self.save_map(self.open())
        files = saved["files"]
        for change in ({"files": {k: v for k, v in files.items() if k != "api/save.ts"}},
                       {"files": {**files, "client/extra.ts": "a" * 64}},
                       {"files": {**files, "product/spec.md": "b" * 64}},
                       {"heads": {"api": "a" * 40}}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "已保存版本"):
                atlas.Atlas(self.root, self.source, {**saved, **change})
        saved["guide"]["requirements"][0]["clauses"][0]["evidence"][0]["version"] = "2"
        with self.assertRaisesRegex(ValueError, "已保存版本"):
            atlas.Atlas(self.root, self.source, saved)

    def project_case(self):
        import test_lifecycle
        case = test_lifecycle.LifecycleTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def lifecycle_case(self, configure=None, req="R17"):
        case = self.project_case()
        if configure is None and req == "R17":
            case.use_prefix(type(case).delivered_prefix)
        else:
            if configure:
                configure(case)
            case.start(req=req)
            case.plan_round()
            case.deliver()
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                 "code": "T1.py", "plan": "plan.md", "cases": "cases.md"}
        self.proofs(case, scope)
        return case, scope

    def proofs(self, case, scope, index=0):
        rd = case.model()["tasks"][index]["rounds"][-1]
        for check in rd["reviews"]:
            if check["stage"] in ("integration", "test"):
                name = "proof" if check["stage"] == "test" else "integration"
                name += str(index + 1) if index else ""
                for i, observation in enumerate(check["report"]["observations"]):
                    scope[name + ("-" + str(i) if i else "")] = observation["source"]

    def test_saved_map_with_retired_repair_fields_replays_only_the_exact_old_projection(self):
        from project import summary
        for limit in (None, 0, 7):
            with self.subTest(limit=limit):
                case = self.project_case()
                case.use_prefix(type(case).review_prefix)
                case.stage("pre", case.defect("B1"))
                scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                         "code": "T1.py", "plan": "plan.md", "cases": "cases.md", "proof": "evidence.log"}
                if limit is not None:
                    model = case.model()
                    model["tasks"][0]["limit"] = limit
                    case.file(scope["model"], json.dumps(model))
                if limit == 7:
                    self.map_commit(case.root, *scope.values())

                def legacy(model, task):
                    status = summary(model, task)
                    status["remaining"] = max(0, task.get("limit", 2) - status["used"])
                    status["next"] = ("核对缺陷范围和修复余额" if status["remaining"]
                                      else "修复额度已用尽，保留现场并请本人决定")
                    return status

                with patch("project.summary", legacy):
                    old = atlas.Atlas(case.root, scope, {})
                    name, record = self.save_map(old)
                original = (case.root / name).read_bytes()
                before = case.snapshot()
                if limit == 7:
                    self.map_commit(case.root, name)
                current = atlas.Atlas(case.root, scope, {})
                opened = atlas.Atlas(case.root, scope, record)
                self.assertNotEqual(old.version, current.version)
                self.assertEqual(opened.data, current.data)
                self.assertNotIn("remaining", opened.data["tasks"][0]["stages"])
                self.assertNotIn("修复额度已用尽", str(opened.data["risks"]))
                self.assertNotEqual(opened.save_sentence(), old.save_sentence())
                with patch("codex_host.require_decision", side_effect=ValueError("缺少同意")) as check:
                    with self.assertRaisesRegex(ValueError, "缺少同意"):
                        opened.save()
                    check.assert_called_once_with(case.root, current.save_sentence())
                self.assertEqual((case.root / name).read_bytes(), original)
                self.assertEqual(case.snapshot(), before)
                with self.assertRaisesRegex(ValueError, "无法核实已保存版本"):
                    atlas.Atlas(case.root, scope, dict(record, version="1" * 64))
                case.file(scope["product"], "资料有变")
                with self.assertRaises(ValueError):
                    atlas.Atlas(case.root, scope, record)

    def previous_maps(self, case, scope, *, verified):
        """Save both former projections using the former offline checks."""
        from functools import partial
        from lifecycle import adopted
        from project import summary

        def previous_summary(model, task):
            result = summary(model, task, previous_release=True)
            if counted:
                result["remaining"] = max(0, task.get("limit", 2) - result["used"])
            return result

        material = atlas_facts.Facts.material

        def product_only(facts, row, **options):
            return material(facts, {k: v for k, v in row.items() if k != "proof"}, **options)

        records = []
        adopt = partial(adopted, previous_release=True)
        progress = patch.object(atlas_facts.Facts, "progress_record", side_effect=ValueError("原件无法回读"))
        with patch("project.summary", previous_summary), patch("lifecycle.adopted", adopt):
            with patch.object(atlas_facts.Facts, "material", product_only), progress:
                for counted in (True, False):
                    old = atlas.Atlas(case.root, scope, {})
                    self.assertEqual(old.data["tasks"][0]["rounds"][-1]["verified"], verified)
                    records.append(self.save_map(old))
        self.assertNotEqual(records[0][0], records[1][0])
        current = atlas.Atlas(case.root, scope, {})
        self.assertNotEqual(current.data["tasks"][0]["rounds"][-1]["verified"], verified)
        before = case.snapshot()
        for name, record in records:
            original = (case.root / name).read_bytes()
            opened = atlas.Atlas(case.root, scope, record)
            self.assertEqual(opened.data, current.data)
            self.assertNotEqual(opened.version, record["version"])
            with patch("codex_host.require_decision", side_effect=ValueError("请重新确认")) as check:
                with self.assertRaisesRegex(ValueError, "请重新确认"):
                    opened.save()
                check.assert_called_once_with(case.root, current.save_sentence())
            self.assertEqual((case.root / name).read_bytes(), original)
        self.assertEqual(case.snapshot(), before)
        return [record for _, record in records]

    def test_saved_handoff_maps_require_the_exact_originals_but_show_current_test_results(self):
        case = self.project_case()
        case.check_resumed_files(swap=False)
        scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html", plan="plan.md",
                     cases="cases.md", code="T1.py", extra="extra.py", progress="progress.json")
        self.proofs(case, scope)
        records = self.previous_maps(case, scope, verified=False)
        path = scope.pop("progress")
        for changed in (False, True):
            if changed:
                scope["progress"] = path
                case.file(path, (case.root / path).read_text() + " ")
            fresh = atlas.Atlas(case.root, scope, {})
            self.assertFalse(fresh.data["tasks"][0]["rounds"][-1]["verified"])
            for record in records:
                with self.assertRaisesRegex(ValueError, "无法核实已保存版本"):
                    atlas.Atlas(case.root, scope, record)
                files = {k: f["sha256"] for k, f in fresh.selected.files.items()}
                with self.assertRaisesRegex(ValueError, "无法核实已保存版本"):
                    atlas.Atlas(case.root, scope, dict(record, files=files))

    def test_intent_goal_failure_is_visible_even_when_state_and_logic_pass(self):
        case = self.project_case()
        case.approved("open", "--title", "撤回接口", "--key", "T1", "--source", "spec.md",
                      "--new-requirement", "撤回", data=case.terms())
        case.cmd("draft", "T1", "--revision", 0, data=case.target)
        review = case.goal_review()
        review["goal"].update(verdict="fail", issues=["现有产品稿漏掉本人撤回的入口"])
        case.stage("requirements", review)
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html"}
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        req = data["requirements"][0]
        self.assertEqual((req["state"], req["logic"], req["reviews"][0]["goal"]["status"]), ("pass", "pass", "fail"))
        self.assertIn("现有产品稿漏掉本人撤回的入口", req["conflict"])
        self.assertEqual(data["tasks"][0]["status"], "blocked")

    def test_main_development_is_not_a_product_review_and_still_needs_test_evidence(self):
        case = self.project_case()
        case.file("desk.py", "from T1 import withdraw")
        from test_lifecycle import PASS
        case.owner_query()
        case.stage("pre", PASS)
        case.stage("test", case.query_report())
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "code": "T1.py",
                 "caller": "desk.py", "selftest": "evidence.log"}
        self.proofs(case, scope)
        def task(files):
            return atlas.Atlas(case.root.resolve(), files, {}).data["tasks"][0]
        shown = task(scope)
        self.assertEqual(shown["stages"]["status"], "delivered")
        self.assertTrue(shown["rounds"][0]["verified"])
        self.assertFalse(shown["goal"]["reviews"])
        self.assertNotEqual(shown["goal"]["logic"], "pass")
        for missing in ("caller", "selftest", "proof", "product"):
            with self.subTest(missing=missing):
                self.assertFalse(task({k: v for k, v in scope.items() if k != missing})["rounds"][0]["verified"])

    def test_owner_correction_still_needs_original_failure_and_both_self_tests(self):
        from test_lifecycle import PASS
        case = self.project_case()
        corrected = case.owner_failure()
        case.cmd("submit", "T1", "--round", 1, "--bug", "B1", data=corrected)
        case.stage("pre", PASS)
        case.stage("test", dict(case.query_report(), regression="相邻日期", retested=["B1"]))
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "code": "T1.py",
                 "failure": "evidence-T1-2-0.json", "first": "evidence.log", "after": "after.log"}
        self.proofs(case, scope)
        def verified(files):
            return atlas.Atlas(case.root.resolve(), files, {}).data["tasks"][0]["rounds"][0]["verified"]
        self.assertTrue(verified(scope))
        for key in ("failure", "first", "after", "proof"):
            with self.subTest(missing=key):
                self.assertFalse(verified({k: v for k, v in scope.items() if k != key}))

    def test_confirmed_query_uses_signed_criteria_and_originals_without_plan_files(self):
        case = self.project_case()
        case.register()
        case.read_only_goal("query", "query", "--requirement", "R17@0")
        case.cmd("prepare", "T1", "--round", 1, data=dict(case.params, steps="按天过滤，复查边界"))
        case.cmd("approve", "T1", "both", "--round", 1)
        case.stage("develop", case.code())
        from test_lifecycle import PASS
        case.stage("pre", PASS)
        report = case.query_report()
        report["observations"].append(dict(report["observations"][0], input="零点后一分钟", exploratory=True))
        case.stage("test", report)
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "code": "T1.py"}
        self.proofs(case, scope)
        def progress():
            return atlas.Atlas(case.root.resolve(), scope, {}).data["requirementProgress"]["R17"]
        self.assertEqual(progress(), "已交付")
        scope.pop("proof")
        self.assertEqual(progress(), "进行中")
        extra = dict(target="PC", valid=True, exploratory=True, status="pass")
        self.assertEqual(atlas_facts.evidence_status(["PC"], [extra])[0], "未验证")
        self.assertEqual(atlas_facts.evidence_status(["PC"], [dict(extra, status="fail")])[0], "存在缺口")

    def test_retest_of_query_in_a_new_round_checks_the_original_criteria(self):
        from test_lifecycle import AT, PASS, outcome
        case = self.project_case()
        case.register()
        case.read_only_goal("query", "query", "--requirement", "R17@0")
        case.cmd("prepare", "T1", "--round", 1, data=dict(case.params, steps="按日过滤"))
        case.cmd("approve", "T1", "both", "--round", 1)
        case.stage("develop", case.code())
        case.stage("pre", PASS)
        failure = dict(case.query_report()["observations"][0], verdict="fail", **outcome({"数量": 1}, {"数量": 0}))
        case.stage("test", dict(case.defect("B1"), observations=[failure]))
        case.stage("fix", lambda: dict(case.code(value="fixed"), rootCause="跨夜", fixedAt=AT),
                   more=("--bug", "B1", "--owner", "t" + str(case.n), "--owner-role", "lw-tester"))
        case.round = 2
        case.design["cases"] = case.model()["tasks"][0]["rounds"][0]["cases"]["cases"]
        case.plan_round()
        case.stage("develop", case.code(value="fixed"))
        case.stage("pre", PASS)
        case.stage("test", dict(case.query_report(), retested=["B1"], regression="再次验证跨夜"))
        self.assertEqual(case.cmd("resume", "T1")["gate"]["testing"], "已通过")
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md",
                 "code": "T1.py", "plan": "plan.md", "cases": "cases.md"}
        self.proofs(case, scope)
        self.assertEqual(atlas.Atlas(case.root.resolve(), scope, {}).data["requirementProgress"]["R17"], "已交付")

    def test_intent_delivery_and_historical_release_keep_distinct_proofs(self):
        from test_lifecycle import DUAL
        case = self.project_case()
        case.register()
        case.approved("open", "--title", "撤回接口", "--key", "T1", "--source", "spec.md",
                      "--requirement", "R17@0", data=case.terms())
        case.cmd("draft", "T1", "--revision", 0, data=case.target)
        case.stage("requirements", case.goal_review())
        case.plan_round()
        case.deliver()
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                 "code": "T1.py", "plan": "plan.md", "cases": "cases.md"}
        self.proofs(case, scope)
        def progress():
            return atlas.Atlas(case.root.resolve(), scope, {}).data["requirementProgress"]["R17"]
        self.assertEqual(progress(), "已交付")
        proof = scope.pop("proof")
        self.assertEqual(progress(), "进行中")
        scope["proof"] = proof
        case.stage("archive-requirement", DUAL, "R17")
        case.approved("archive", "R17", "requirement", "--revision", 1)
        self.assertEqual(progress(), "整项已归档")
        case.host["main_thread"] = lambda p: "next-main"
        self.assertEqual(case.cmd("resume", "T1")["gate"]["status"], "verified")
        case.auth.pop(next(line for line in case.auth if line.startswith("确认需求并授权 ")))
        self.assertEqual(case.cmd("resume", "T1")["gate"]["status"], "paused")

    def test_requirement_progress_distinguishes_delivery_archive_and_a_later_draft(self):
        from test_lifecycle import DUAL
        case, scope = self.lifecycle_case()
        def check(expected):
            before = case.snapshot()
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            self.assertEqual(data["requirementProgress"], {"R17": expected})
            self.assertEqual(case.snapshot(), before)
            chat = atlas_facts.brief(data).splitlines()
            self.assertIn("进行中需求  " + ("1 项　R17 · 撤回" if expected == "进行中" else "暂无记录"), chat)
            self.assertIn(expected, next(line for line in chat if line.startswith("R17 · ") and "状态机" in line))
        check("已交付待归档")
        proof = scope.pop("proof")
        check("进行中")
        scope["proof"] = proof
        case.approved("archive", "T1", "task", "--round", 1)
        check("已交付待归档")
        case.stage("archive-requirement", DUAL)
        case.approved("archive", "R17", "requirement", "--revision", 1)
        check("整项已归档")
        case.cmd("draft", "T1", "--revision", 1, data={**case.target, "detail": "仅本人在审核前操作"})
        check("未开始")

    def test_archive_review_request_reused_by_another_object_tracks_the_approved_delivery(self):
        from test_lifecycle import DUAL
        case, scope = self.lifecycle_case()
        dispatch = case.dispatch

        def review(key):
            with patch.object(case, "dispatch", lambda *a, **kw: dispatch(*a, request="shared", **kw)):
                case.stage("archive-requirement", DUAL, key)

        review("T1")
        case.round = 2
        case.plan_round()
        case.deliver()
        self.proofs(case, scope)
        review("R17")
        case.approved("archive", "R17", "requirement", "--revision", 1)
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        self.assertEqual(data["requirementProgress"], {"R17": "整项已归档"})
        self.assertEqual(data["requirements"][0]["versions"][0]["tasks"], [dict(task="T1", round=2)])
        self.assertEqual(data["tasks"][0]["release"], dict(id="R17", revision="1"))
        model = case.model()
        task = model["tasks"][0]
        adopted = case.tools["life"]["adopted"]
        self.assertEqual(adopted(model, task, released_requirement="R17"), task["rounds"][1]["adopted"])
        reviews = model["requirements"][0]["drafts"][0]["reviews"]
        with patch.dict(reviews[-1], task="T1"):
            with self.assertRaisesRegex(ValueError, "原授权对象"):
                adopted(model, task, released_requirement="R17")
        reviews.pop()  # The other object's older pass cannot replace the missing original.
        with self.assertRaises(ValueError):
            adopted(model, task, released_requirement="R17")
        case.file("model.json", json.dumps(model))
        data = atlas.Atlas(case.root.resolve(), {**scope, "model": "model.json"}, {}).data
        self.assertNotIn("release", data["tasks"][0])

    def test_requirement_progress_handles_partial_delivery_and_untracked_documents(self):
        self.assertEqual(self.open().data["requirementProgress"], {"R17": "暂无进度记录"})
        case, scope = self.lifecycle_case(lambda c: c.target.update(scope=["PC", "手机"]))
        case.register("R18")
        case.approved("archive", "T1", "task", "--round", 1)
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        self.assertEqual(data["requirementProgress"], {"R17": "进行中", "R18": "未开始"})
        self.assertIn("进行中需求  1 项　R17 · 撤回", atlas_facts.brief(data).splitlines())

    def test_cross_task_review_holds_before_ack_and_survives_a_later_pass(self):
        from copy import deepcopy
        from test_lifecycle import DUAL
        case, scope = self.lifecycle_case()
        case.add("T2")
        failed = deepcopy(DUAL)
        failed["state"].update(issues=["迟到请求覆盖已撤回状态"])
        request = case.create("T2", "requirements", failed)["request"]["id"]
        case.create("R17", "requirements", DUAL)
        pending = case.dispatch("T2", "requirements", request=request, action="receipt", data=failed)

        def paused():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            req = data["requirements"][0]
            self.assertEqual((req["state"], req["logic"]), ("fail", "pass"))
            self.assertTrue(all(t["status"] == "blocked" and t["stages"]["state"] == "fail" for t in data["tasks"]))
            self.assertIn("状态机不通过", atlas_facts.brief(data))
            return req

        req = paused()
        self.assertTrue(req["reviews"][-1]["pending"])
        self.assertIn("收讫", req["conflict"])
        case.receive(pending)
        case.dispatch("T2", "requirements", request=request, action="ack")
        case.receive(case.dispatch("R17", "requirements", action="receipt", data=DUAL))
        case.dispatch("R17", "requirements", action="ack")
        req = paused()
        self.assertIn("迟到请求覆盖已撤回状态", req["conflict"])
        self.assertEqual([v["current"] for v in req["reviews"]], [False, True, False])
        case.cmd("draft", "R17", "--revision", 1, data={**case.target, "detail": "按当前状态拒绝迟到请求"})
        case.stage("requirements", DUAL)
        req = atlas.Atlas(case.root.resolve(), scope, {}).data["requirements"][0]
        self.assertEqual((req["state"], req["logic"], req["clauses"][0]["status"]), ("pass", "pass", "未验证"))
        self.assertNotIn("conflict", req)

    def test_archive_review_and_pending_receipt_reach_filters_detail_and_search(self):
        from copy import deepcopy
        from test_lifecycle import DUAL
        for stage in ("archive-prd", "archive-ui", "archive-requirement"):
            with self.subTest(stage=stage):
                case, scope = self.lifecycle_case()
                bad = deepcopy(DUAL)
                bad["logic"].update(verdict="fail", issues=["复核接收人待确认"], basis="通知对象不一致")
                case.create("R17", stage, bad)
                case.dispatch("R17", stage, action="receipt", data=bad)
                for pending in (True, False):
                    if not pending:
                        case.dispatch("R17", stage, action="ack")
                    data = atlas.Atlas(case.root.resolve(), scope, {}).data
                    req = data["requirements"][0]
                    self.assertEqual((req["state"], req["logic"]), ("pass", "fail"))
                    self.assertEqual([a["stage"] for a in req["reviews"]], ["requirements", stage])
                    old, new = req["reviews"]
                    self.assertFalse(old["current"])
                    self.assertEqual((new["pending"], new["current"]), (pending, not pending))
                    self.assertEqual(req["clauses"][0]["outcomes"], {"PC": "pass"})
                    self.assertIn("前后端逻辑闭环不通过", atlas_facts.brief(data))
                    if shutil.which("node"):
                        views = self.reader_views(data, "requirements?audit=fail", "requirements?audit=pass",
                                                  "review/R17/logic", "req/R17")
                        self.assertIn('href="#req/R17"', views["requirements?audit=fail"])
                        self.assertNotIn('href="#req/R17"', views["requirements?audit=pass"])
                        self.assertEqual("待收讫" in views["req/R17"], pending)
                        for token in ("归档复核", new["thread"], "通知对象不一致", "复核接收人待确认"):
                            self.assertIn(token, views["review/R17/logic"])
                            self.assertIn(token, views["search"]["review/R17/logic"])

    def test_downstream_rule_hold_keeps_failures_and_only_marks_the_identified_clause(self):
        from test_lifecycle import CASE, PASS, WITHDRAWN, outcome

        def setup(case):
            case.target.update(acceptance=["通知", "保存", "通知记录"])
            case.design["cases"] = [dict(CASE, id="C" + str(i), rule=rule)
                                    for i, rule in enumerate(case.target["acceptance"], 1)]
            single = case.observations
            case.observations = lambda: {**PASS, "observations": [
                dict(single()["observations"][0], case=c["id"]) for c in case.design["cases"]]}

        for binding in ({"rule": "通知"}, {"case": "C1"}, {}):
            with self.subTest(binding=binding):
                case, scope = self.lifecycle_case(setup)
                case.add("T2")
                case.params.update(dependencies=["T1"], integration="required")
                case.plan_round("T2")
                case.stage("develop", case.code("T2"), "T2")
                case.stage("pre", PASS, "T2")
                report = dict(case.observations(), verdict="fail", kind="rule", issues=["通知记录或收件人冲突"],
                              basis="原文未明确", **binding)
                for obs in report["observations"][:2]:
                    obs.update(verdict="fail", **outcome(WITHDRAWN, {**WITHDRAWN, "通知次数": 2}))
                case.stage("integration", report, "T2")
                scope["code2"] = "T2.py"
                self.proofs(case, scope, 1)
                data = atlas.Atlas(case.root.resolve(), scope, {}).data
                self.assertEqual([t["status"] for t in data["tasks"]], ["blocked", "blocked"])
                req = data["requirements"][0]
                notify, save, history = req["clauses"]
                self.assertEqual((notify["outcomes"], save["outcomes"]), ({"PC": "fail"}, {"PC": "fail"}))
                self.assertEqual(notify["status"], "待确认" if binding else "存在缺口")
                self.assertEqual(save["status"], "存在缺口")
                self.assertNotIn("通知记录或收件人冲突", history["conflict"])
                self.assertNotEqual(history["status"], "已满足")
                self.assertIn("实测失败", atlas_facts.brief(data))
                self.assertIn("通知记录或收件人冲突", req["conflict"])
                scope.pop("integration2")
                missing = atlas.Atlas(case.root.resolve(), scope, {}).data["requirements"][0]["clauses"]
                self.assertNotEqual(missing[0]["outcomes"]["PC"], "fail")
                self.assertEqual(missing[1]["outcomes"]["PC"], "fail")

    def test_original_input_retest_cannot_be_replaced_by_another_pass_on_the_same_case(self):
        from test_lifecycle import AT, CASE, DENIED, PASS, WITHDRAWN, brief, outcome
        case = self.project_case()
        case.design["cases"] = [dict(CASE, precondition="跨店", steps="跨店撤回", expected=brief(DENIED))]
        case.start()
        case.plan_round()
        case.stage("develop", case.code())
        case.stage("pre", PASS)
        base = {**case.observations()["observations"][0], "input": "跨店撤回", **outcome(DENIED)}
        failed = {**base, "verdict": "fail", **outcome(DENIED, WITHDRAWN)}
        case.stage("test", {**case.defect("B1"), "observations": [failed]})
        case.stage("fix", lambda: {**case.code(value="fixed"), "rootCause": "遗漏门店", "fixedAt": AT},
                   more=("--bug", "B1", "--owner", "t" + str(case.n), "--owner-role", "lw-tester"))
        case.stage("pre", dict(verdict="fail", kind="environment", issues=["断网"], basis="连接中断"))
        case.round = 2
        case.params.update(integration="required")
        case.plan_round()
        case.stage("develop", case.code(value="revalidated"))
        case.stage("pre", PASS)
        for stage in ("integration", "test"):
            case.stage(stage, {**PASS, "regression": "复查跨店", "retested": ["B1"],
                               "observations": [dict(base), dict(base, input="非管理员")]})
            if stage == "integration":
                case.stage("post", PASS)
        scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html",
                     code="T1.py", plan="plan.md", cases="cases.md", old=failed["source"])
        self.proofs(case, scope)

        def status():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            task = data["tasks"][0]
            self.assertEqual(task["issues"][0]["status"], "closed" if data["progress"]["done"] else "待复验")
            return data["requirements"][0]["clauses"][0]["status"], task["stages"]["testing"], data["progress"]["done"]

        self.assertEqual(status(), ("已满足", "已通过", 1))
        for key in ("proof", "integration"):
            original = scope.pop(key)
            self.assertEqual(status(), ("未验证", "待复验", 0))
            scope[key] = original
            self.assertEqual(status(), ("已满足", "已通过", 1))

    def test_project_rejects_consistently_pinned_results_that_disagree_with_approved_text(self):
        from lifecycle import digest, envelope
        from test_lifecycle import CASE, DENIED, PASS, WITHDRAWN, brief, outcome

        def setup(case):
            case.design["cases"] = [dict(CASE, precondition="跨店", steps="跨店撤回", expected=brief(DENIED))]
            single = case.observations
            case.observations = lambda: {**PASS, "observations": [
                {**single()["observations"][0], "input": "跨店撤回", **outcome(DENIED)}]}

        case, scope = self.lifecycle_case(setup)
        scope.update(model="model.json")
        for expected, actual in ((WITHDRAWN, WITHDRAWN), (DENIED, WITHDRAWN), (DENIED, DENIED)):
            with self.subTest(expected=expected, actual=actual):
                model = case.model()
                task = model["tasks"][0]
                rd = task["rounds"][0]
                review = rd["reviews"][-1]
                obs = review["report"]["observations"][0]
                obs.update(outcome(expected))
                obs["expected"] = brief(DENIED)
                obs["actual"] = outcome(actual)["actual"]
                doc = case.tools["life"]["dispatcher"]()["observation_document"](task, rd, review, obs)
                obs.update(case.file(obs["source"], json.dumps(doc)))
                dispatch = task["dispatches"][review["request"]]
                dispatch["envelopeSha256"] = digest(envelope(dispatch, review["report"]))
                rd["delivery"]["sha256"] = digest([review["version"], review])
                case.file("model.json", json.dumps(model))
                data = atlas.Atlas(case.root.resolve(), scope, {}).data
                valid = actual == expected == DENIED
                self.assertEqual(data["requirements"][0]["clauses"][0]["status"], "已满足" if valid else "未验证")
                self.assertEqual(data["tasks"][0]["stages"]["testing"], "已通过" if valid else "待复验")

    def test_formal_version_uses_only_its_delivered_changes_even_when_same_device_was_deferred(self):
        from test_lifecycle import DUAL
        case = self.project_case()
        change = dict(title="列表", detail="撤回列表", source="board.txt", scope="PC", role="申请人",
                      baseline="pc@123", environment="本地隔离", task="T1")
        case.file("board.txt", "本期列表依据")
        case.file("late.txt", "延期详情依据")
        case.register()
        case.add()
        case.add("T2")
        case.target["changes"] = [change, dict(change, title="详情", task="T2", source="late.txt", detail="详情撤回"),
                                  dict(change, title="通知", source="本人确认通知口径", detail="仅通知申请人")]
        case.cmd("draft", "T1", "--revision", 0, data=case.target)
        case.stage("requirements", DUAL)
        case.plan_round()
        case.deliver()
        case.cmd("prepare", "T2", "--round", 1, data=case.params)
        case.approved("defer", "T2", "--round", 1, "--reason", "等待设备", "--next", "核对详情")
        case.stage("archive-requirement", DUAL)
        case.approved("archive", "R17", "requirement", "--revision", 1)
        scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html",
                     code="T1.py", plan="plan.md", cases="cases.md", board="board.txt", later="late.txt")
        self.proofs(case, scope)
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        req = data["requirements"][0]
        self.assertFalse(req["draft"])
        self.assertEqual([x["title"] for x in data["features"]], ["列表", "通知"])
        self.assertEqual([c.get("file") for c in req["versions"][0]["changes"]], ["board/board.txt", None])
        self.assertEqual(req["drafts"][0]["changes"][1]["file"], "later/late.txt")
        if shutil.which("node"):
            views = self.reader_views(data, "req/R17", "req/R17/version/1", "req/R17/draft/1")
            late = next(f for f in data["files"] if f["id"] == "later/late.txt")
            for route in ("req/R17", "req/R17/version/1"):
                self.assertNotIn(late["key"], views[route])
                self.assertIn("本人确认通知口径", views[route])
            self.assertIn(late["key"], views["req/R17/draft/1"])
            self.assertNotIn('href="#req/R17"', views["later/late.txt"])
            self.assertIn('href="#req/R17/draft/1"', views["later/late.txt"])
        scope.pop("later")
        req = atlas.Atlas(case.root.resolve(), scope, {}).data["requirements"][0]
        self.assertEqual((req["logic"], req["clauses"][0]["status"]), ("pass", "已满足"))
        scope.pop("board")
        req = atlas.Atlas(case.root.resolve(), scope, {}).data["requirements"][0]
        self.assertEqual((req["logic"], req["clauses"][0]["status"]), ("pending", "未验证"))

    def test_formal_scope_checks_each_clause_and_device_and_excludes_only_its_explicit_deferral(self):
        from test_lifecycle import CASE, DUAL
        for first, second in (("PC", "手机"), ("手机", "PC")):
            with self.subTest(first=first):
                case = self.project_case()
                case.target.update(scope=["PC", "手机"], acceptance=["刷新", "二次确认"])
                case.start()
                case.params.update(integration="required")
                scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html",
                             plan="plan.md", cases="cases.md")
                for i, (key, devices, rule) in enumerate((("T1", [first], "刷新"), ("T2", ["PC", "手机"], "二次确认"))):
                    if i:
                        case.add(key)
                    case.params.update(scope=devices, acceptance=[rule])
                    case.design["cases"] = [dict(CASE, rule=rule)]
                    case.plan_round(key)
                    case.deliver(key)
                    scope["code" + str(i)] = key + ".py"
                    self.proofs(case, scope, i)
                req = atlas.Atlas(case.root.resolve(), scope, {}).data["requirements"][0]
                self.assertEqual([c["status"] for c in req["clauses"]], ["部分完成", "已满足"])
                self.assertEqual(req["clauses"][0]["outcomes"], {first: "pass", second: "unknown"})
                case.add("T3")
                case.params.update(scope=[second], acceptance=["刷新"])
                case.cmd("prepare", "T3", "--round", 1, data=case.params)
                case.approved("defer", "T3", "--round", 1, "--reason", "等待设备", "--next", "补验刷新")
                case.stage("archive-requirement", DUAL, "R17")
                case.approved("archive", "R17", "requirement", "--revision", 1)
                data = atlas.Atlas(case.root.resolve(), scope, {}).data
                req = data["requirements"][0]
                self.assertEqual(req["clauses"][0]["outcomes"], {first: "pass"})
                self.assertEqual(req["clauses"][1]["outcomes"], {"PC": "pass", "手机": "pass"})
                self.assertEqual(req["drafts"][0]["scope"], ["PC", "手机"])
                self.assertEqual(data["tasks"][-1]["status"], "deferred")

    def test_corrected_target_repair_summary_is_bound_to_the_new_request_and_original_charge(self):
        selected = self.open().selected
        charge = dict(round=1, bugs=["B1"])
        version = atlas_sources.digest(charge)
        report = dict(after="补正后改动", rootCause="遗漏读回", files=[self.pin("client/save.ts")])
        review = dict(stage="fix", request="resume", report=report, version=version)
        progress = {"source": "first.json"}
        dispatch = dict(id="resume", task="T1", stage="fix", previous="first", state="done", round=2, executor="new",
                        batch=charge, version=version, progressSource=progress, progress=atlas_sources.digest(progress))
        prior = dict(round=1, request="first")
        batch = dict(**charge, request="first", resumedBy="resume", executor="new",
                     changes=report["after"], rootCause=report["rootCause"])
        rd = dict(round=2, priorFix=prior, reviews=[review])
        first = dict(id="first", task="T1", stage="fix", round=1, state="failed", next="resume", batch=charge,
                     version=version, executor="old", terminal={"executor": "old"}, written=progress)
        task = dict(id="T1", rounds=[dict(round=1, reviews=[]), rd], batches=[batch],
                    dispatches=dict(first=first, resume=dispatch))

        def read():
            return selected.visible_batches(task, self.root)[0]["changes"]

        self.assertEqual(read(), report["after"])
        for source, key, invalid in ((rd, "priorFix", dict(prior, request="other")), (dispatch, "previous", "other"),
                                     (dispatch, "round", 1), (batch, "executor", "other"),
                                     (report, "files", [{"source": "other/avoid-me.md"}])):
            with patch.dict(source, {key: invalid}):
                self.assertEqual(read(), atlas_sources.OUTSIDE)
            self.assertEqual(read(), report["after"])

    def test_recovered_launch_needs_each_recovery_record_and_last_writers_progress(self):
        case = self.project_case()
        case.finish_cancelled_takeovers()
        scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html", plan="plan.md",
                     cases="cases.md", code="T1.py", original="partial.json")
        for index in range(1, 4):
            scope[f"retry{index}"] = f"a{index}-recovery.json"
        self.proofs(case, scope)

        def read():
            model = atlas.Atlas(case.root, scope, {})
            progress = model.data["repairProgress"]["T1"]
            self.assertEqual(len(progress), 4)
            self.assertTrue(any("未启动单 a3" in point["label"] for point in progress))
            return model.data["tasks"][0]["rounds"][-1]["verified"]

        self.assertTrue(read())
        for key in ("original", "retry1", "retry2", "retry3"):
            path = scope.pop(key)
            self.assertFalse(read())
            scope[key] = path
        self.assertTrue(read())

    def test_consecutive_repair_needs_all_selected_progress_originals_for_current_credit(self):
        case = self.project_case()
        case.finish_consecutive_repair()
        scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html", plan="plan.md",
                     cases="cases.md", code="T1.py", extra="extra.py", first="second.json", second="third.json")
        self.proofs(case, scope)
        before = case.snapshot()

        def read():
            model = atlas.Atlas(case.root, scope, {})
            task = model.data["tasks"][0]
            self.assertEqual(task["issues"][0]["cause"], "缺少读回")
            handoffs = model.data["repairProgress"]["T1"]
            self.assertEqual(len(handoffs), 2)
            self.assertIn("接手单 third", handoffs[-1]["label"])
            return task["rounds"][-1]["verified"]

        self.assertTrue(read())
        for key in ("first", "second"):
            path = scope.pop(key)
            self.assertFalse(read())
            scope[key] = path
            text = (case.root / path).read_text()
            case.file(path, text + " ")
            self.assertFalse(read())
            case.file(path, text)
        self.assertTrue(read())
        self.assertEqual(case.snapshot(), before)

    def test_independent_text_material_is_evidence_without_assuming_unselected_files_are_available(self):
        def configure(case):
            case.target.pop("ui")
            case.target.pop("prd")
            case.target.update(source="本人本次确认", detail="审核前可撤回")
        case, scope = self.lifecycle_case(configure, req=None)
        del scope["product"], scope["ui"]
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        self.assertNotIn("缺少产品依据", atlas_facts.brief(data))
        self.assertEqual(data["tasks"][0]["goal"]["clauses"][0]["status"], "已满足")
        case, scope = self.lifecycle_case(req=None)
        del scope["product"]
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        self.assertIn("缺少产品依据", atlas_facts.brief(data))
        self.assertEqual(data["tasks"][0]["goal"]["clauses"][0]["status"], "未验证")

    def test_submitted_prototype_cannot_borrow_the_prd_review_or_advance_without_its_own_review(self):
        from test_lifecycle import DUAL
        case = self.project_case()
        ui = case.target.pop("ui")
        case.start()
        scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html")

        def read():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            req = data["requirements"][0]
            return req["state"], req["logic"], data["tasks"][0]["status"]

        self.assertEqual(read()[:2], ("pass", "pass"))
        case.stage("ui", {"version": "u1", "detail": "仅申请人可操作", **case.ui})
        designer = "t" + str(case.n)
        self.assertEqual(read(), ("pending", "pending", "blocked"))
        case.cmd("draft", "R17", "--revision", 1, data={**case.target, "ui": ui})
        self.assertEqual(read(), ("pending", "pending", "blocked"))
        case.stage("requirements", DUAL, more=("--owner", designer, "--owner-role", "lw-ui"))
        self.assertEqual(read()[:2], ("pass", "pass"))

    def failed_round(self, *, stage="test", verdict="untested", kind="environment", first="PC"):
        import test_lifecycle
        case = self.project_case()
        case.params.update(scope=[first, "手机" if first == "PC" else "PC"], integration="required")
        case.target.update(scope=case.params["scope"])
        case.start()
        case.plan_round()
        case.stage("develop", case.code())
        case.stage("pre", test_lifecycle.PASS)
        if stage == "test":
            case.stage("integration", case.observations())
            case.stage("post", test_lifecycle.PASS)
        report = case.observations()
        report.update(verdict="fail", kind=kind, basis="核对撤回后的通知实况",
                      issues=["通知对象有争议"] if kind == "rule" else ["断网未完成测试"])
        obs = report["observations"][1]
        if verdict == "fail":
            actual = {**test_lifecycle.WITHDRAWN, "界面提示": "重复通知", "通知次数": 2}
            obs.update(verdict=verdict, **test_lifecycle.outcome(test_lifecycle.WITHDRAWN, actual))
        else:
            obs.update(verdict=verdict, actual="断网未测")
            obs.pop("assertion")
        if stage == "test":
            report["milestones"] = [
                dict(kind="deployment", environment="隔离", actual="已部署", verdict="pass"),
                dict(kind="acceptance", environment="隔离", actual="业务验收未过", verdict="fail")]
        case.stage(stage, report)
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                 "code": "T1.py", "plan": "plan.md", "cases": "cases.md"}
        self.proofs(case, scope)
        for milestone in report.get("milestones", []):
            scope[milestone["kind"]] = milestone["source"]
        return case, scope

    def test_mixed_test_keeps_only_verified_observations_per_target(self):
        for first in ("PC", "手机"):
            other = "PC" if first == "手机" else "手机"
            for verdict, label in (("untested", "部分完成"), ("fail", "存在缺口")):
                with self.subTest(first=first, other=verdict):
                    case, scope = self.failed_round(first=first, verdict=verdict)
                    data = atlas.Atlas(case.root.resolve(), scope, {}).data
                    task = data["tasks"][0]
                    clause = data["requirements"][0]["clauses"][0]
                    self.assertEqual(clause["status"], label)
                    self.assertEqual(clause["outcomes"], {first: "pass", other: "unknown" if verdict == "untested" else "fail"})
                    self.assertEqual((task["status"], task["rounds"][0]["verified"], data["progress"]["done"]),
                                     ("blocked", False, 0))
                    self.assertNotEqual(task["stages"]["testing"], "已通过")
                    self.assertIn(label, atlas_facts.brief(data))
                    for key in ("proof", "integration", "plan", "code"):
                        origin = scope.pop(key)
                        target = atlas.Atlas(case.root.resolve(), scope, {}).data["requirements"][0]["clauses"][0]
                        self.assertEqual(target["outcomes"][first], "unknown")
                        scope[key] = origin
                    if verdict == "fail":
                        scope.pop("proof-1")
                        partial = atlas.Atlas(case.root.resolve(), scope, {}).data["requirements"][0]["clauses"][0]
                        self.assertEqual(partial["status"], "部分完成")

    def test_rule_conflict_preserves_current_failure_but_never_credits_an_old_target(self):
        for stage in ("integration", "test"):
            with self.subTest(stage=stage):
                case, scope = self.failed_round(stage=stage, verdict="fail", kind="rule")
                data = atlas.Atlas(case.root.resolve(), scope, {}).data
                req, task = data["requirements"][0], data["tasks"][0]
                clause = req["clauses"][0]
                self.assertEqual(task["status"], "blocked")
                self.assertFalse(task["rounds"][0]["verified"])
                self.assertEqual(clause["status"], "待确认")
                self.assertIn("通知对象有争议", clause["conflict"])
                self.assertEqual(clause["outcomes"], {"PC": "unknown" if stage == "integration" else "pass", "手机": "fail"})
                self.assertIn("实测失败", atlas_facts.brief(data))
                self.assertIn("通知对象有争议", atlas_facts.brief(data))
                proof = scope.pop("integration-1" if stage == "integration" else "proof-1")
                lost = atlas.Atlas(case.root.resolve(), scope, {}).data
                self.assertEqual(lost["requirements"][0]["clauses"][0]["outcomes"]["手机"], "unknown")
                self.assertNotIn("实测失败", atlas_facts.brief(lost))
                scope["original"] = proof
                case.cmd("draft", "T1", "--revision", 1, data={**case.target, "detail": "只通知申请人一次"})
                newer = atlas.Atlas(case.root.resolve(), scope, {}).data
                clause = newer["requirements"][0]["clauses"][0]
                self.assertEqual((clause["status"], clause["conflict"], clause["evidence"]), ("未验证", "", []))
                self.assertFalse(any(o["valid"] for o in newer["tasks"][0]["rounds"][0]["checks"]))

    def test_business_acceptance_needs_its_current_original_even_with_a_real_deployment(self):
        from lifecycle import digest, envelope
        from test_lifecycle import CASE

        def setup(case):
            observations = case.observations
            case.observations = lambda: dict(observations(), milestones=[
                dict(kind="deployment", verdict="pass", environment="隔离发布", actual="已部署 v1"),
                dict(kind="acceptance", verdict="pass", environment="隔离发布", actual=CASE["expected"])])

        case, scope = self.lifecycle_case(setup)
        model = case.model()
        task = model["tasks"][0]
        rd = task["rounds"][0]
        review = rd["reviews"][-1]
        deployment, acceptance = review["report"]["milestones"]
        scope["deployment"] = deployment["source"]

        def check(expected):
            entry = atlas.Atlas(case.root.resolve(), scope, {}).data["tasks"][0]
            stages = entry["stages"]
            self.assertEqual((stages["testing"], stages["deployment"], stages["acceptance"]), ("已通过", "已通过", expected))
            self.assertEqual(entry["rounds"][0]["milestones"][1]["bound"], expected == "已通过")

        check("待复验")
        scope["acceptance"] = acceptance["source"]
        check("已通过")
        # Keep all candidate, time, original and receipt bindings current.
        # Only the claimed acceptance result has become a deployment label.
        document = json.loads((case.root / acceptance["source"]).read_bytes())
        document["milestone"]["actual"] = acceptance["actual"] = deployment["actual"]
        acceptance.update(case.file("relabelled.json", json.dumps(document)))
        dispatch = task["dispatches"][review["request"]]
        dispatch["envelopeSha256"] = digest(envelope(dispatch, review["report"]))
        rd["delivery"]["sha256"] = digest([review["version"], review])
        case.file("model.json", json.dumps(model))
        scope.update(model="model.json", acceptance=acceptance["source"])
        check("待复验")

    def test_bound_but_negative_deployment_does_not_receive_map_credit(self):
        from lifecycle import digest, envelope
        from test_lifecycle import CASE

        def setup(case):
            observations = case.observations
            case.observations = lambda: dict(observations(), milestones=[
                dict(kind="deployment", verdict="pass", environment="隔离发布", actual="已部署"),
                dict(kind="acceptance", verdict="pass", environment="业务验收", actual=CASE["expected"])])

        case, scope = self.lifecycle_case(setup)
        model = case.model()
        task = model["tasks"][0]
        rd = task["rounds"][0]
        review = rd["reviews"][-1]
        deployment, acceptance = review["report"]["milestones"]
        document = json.loads((case.root / deployment["source"]).read_bytes())
        dispatch = task["dispatches"][review["request"]]
        for actual, verdict, expected in (("未部署", "pass", "待复验"), ("部署失败", "pass", "待复验"),
                                          ("部署失败", "fail", "未通过"), ("已部署 v1", "pass", "已通过")):
            with self.subTest(actual=actual, verdict=verdict):
                for row in (document["milestone"], deployment):
                    row.update(actual=actual, verdict=verdict)
                deployment.update(case.file("deployment.json", json.dumps(document)))
                dispatch["envelopeSha256"] = digest(envelope(dispatch, review["report"]))
                rd["delivery"]["sha256"] = digest([review["version"], review])
                case.file("model.json", json.dumps(model))
                scope.update(model="model.json", deployment=deployment["source"], acceptance=acceptance["source"])
                entry = atlas.Atlas(case.root.resolve(), scope, {}).data["tasks"][0]
                stages = entry["stages"]
                self.assertEqual((stages["testing"], stages["deployment"], stages["acceptance"]),
                                 ("已通过", expected, "已通过"))
                self.assertEqual(entry["rounds"][0]["milestones"][0]["bound"], expected != "待复验")

    def test_current_milestones_are_independent_of_failed_or_unavailable_tests(self):
        case, scope = self.failed_round(verdict="fail")
        def read():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            task = data["tasks"][0]
            self.assertFalse(task["rounds"][0]["verified"])
            stages = task["stages"]
            return stages["deployment"], stages["acceptance"], stages["testing"]
        self.assertEqual(read(), ("已通过", "未通过", "未通过"))
        for key, expected in (("proof-1", ("已通过", "未通过", "待复验")),
                              ("deployment", ("待复验", "未通过", "未通过")),
                              ("acceptance", ("已通过", "待复验", "未通过")),
                              ("code", ("待复验", "待复验", "待复验"))):
            original = scope.pop(key)
            self.assertEqual(read(), expected)
            scope[key] = original
        case.file("T1.py", "withdraw = 'changed'")
        self.assertEqual(read(), ("待复验", "待复验", "待复验"))

    def test_textual_requirement_source_is_reviewable_without_a_file(self):
        import test_lifecycle
        def configure(case):
            case.target.pop("prd")
            case.target.pop("ui")
            case.target.update(source="本人本次确认", detail="申请人审核前可撤回")
        case, scope = self.lifecycle_case(configure)
        del scope["product"], scope["ui"]
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        req = data["requirements"][0]
        self.assertEqual((req["state"], req["logic"], req["reviews"][0]["current"]), ("pass", "pass", True))
        self.assertEqual(req["clauses"][0]["status"], "已满足")
        self.assertNotIn("缺少产品依据", atlas_facts.brief(data))
        self.assertIn("本人本次确认", atlas_facts.brief(data))
        changed = case.model()
        changed["requirements"][0]["drafts"][0]["detail"] = "改为审核后"
        case.file("model.json", json.dumps(changed))
        invalid = atlas.Atlas(case.root.resolve(), dict(scope, model="model.json"), {}).data
        self.assertEqual(invalid["requirements"][0]["state"], "pending")
        self.assertEqual(invalid["requirements"][0]["clauses"][0]["status"], "未验证")
        case.cmd("draft", "R17", "--revision", 1, data={**case.target, "detail": "本店且审核前"})
        case.stage("requirements", {**test_lifecycle.DUAL, "logic": {
            **test_lifecycle.DUAL["logic"], "verdict": "fail", "issues": ["写入去向待核实"]}})
        req = atlas.Atlas(case.root.resolve(), scope, {}).data["requirements"][0]
        self.assertEqual((req["state"], req["logic"]), ("pass", "fail"))
        self.assertEqual([r["current"] for r in req["reviews"]], [False, True])

    def test_registered_origin_and_fact_proof_keep_distinct_pinned_sources(self):
        case = self.project_case()
        case.register()
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md"}
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        req = data["requirements"][0]
        self.assertEqual(req["source"]["file"], "product/spec.md")
        self.assertEqual((req["state"], req["logic"], req["tasks"]), ("pending", "pending", []))
        self.assertNotIn("缺少产品依据", atlas_facts.brief(data))
        self.assertIn("缺少产品依据", atlas_facts.brief(atlas.Atlas(case.root.resolve(), {"model": scope["model"]}, {}).data))
        case.file("spec.md", "其他规则")
        drift = atlas.Atlas(case.root.resolve(), scope, {}).data
        self.assertIn("原件已变", drift["requirements"][0]["source"]["note"])
        self.assertIn("缺少产品依据", atlas_facts.brief(drift))
        case.file("spec.md", "申请人，审核前撤回")
        case.file("source.py", "\ufeffdef read():\n    return '申请人可撤回'")
        case.approved("feature", "--title", "撤回", "--source", "spec.md", "--role", "本人",
                      "--environment", "当前代码", "--baseline", "pc@1", "--detail", "申请人可撤回",
                      "--proof", "source.py:2", "--quote", "return '申请人可撤回'")
        blocked = atlas.Atlas(case.root.resolve(), scope, {})
        self.assertNotIn("source.py", blocked.body.decode() + atlas_facts.brief(blocked.data))
        self.assertEqual(blocked.data["features"][0]["source"]["file"], "product/spec.md")
        self.assertEqual(blocked.data["features"][0]["detail"], atlas_sources.OUTSIDE)
        proof_only = atlas.Atlas(case.root.resolve(), {"model": scope["model"], "code": "source.py"}, {})
        self.assertIn("note", proof_only.data["features"][0]["source"])
        self.assertEqual(proof_only.data["features"][0]["proof"], {"file": "code/source.py", "line": 2})
        scope.update(code="source.py")
        feature = atlas.Atlas(case.root.resolve(), scope, {}).data["features"][0]
        self.assertEqual(feature["source"]["file"], "product/spec.md")
        self.assertEqual(feature["proof"], {"file": "code/source.py", "line": 2})
        self.assertEqual(feature["versions"][0]["proof"], feature["proof"])
        case.file("source.py", "# moved\n\ndef read():\n    return '申请人可撤回'\n    return '申请人可撤回'")
        updated = atlas.Atlas(case.root.resolve(), scope, {}).data["features"][0]["proof"]
        self.assertEqual((updated["line"], updated["oldLine"], updated["candidates"]), (0, 2, [4, 5]))

    def pinned_delivery(self, case):
        case.use_prefix(type(case).released_pin_prefix)
        return dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html", plan="plan.md",
                    cases="cases.md", fact="fact.md", specimen="source.py", code="T1.py", second="T2.py")

    def test_saved_releases_recheck_the_original_adopted_feature_after_a_later_change(self):
        from test_lifecycle import DUAL
        case = self.project_case()
        scope = self.pinned_delivery(case)
        case.target["changes"] = [dict(id=case.target["features"][0], base=1, title="既有权限", detail="同店待审可撤回",
                                       source="spec.md", scope="PC", role="申请人", baseline="pc@2",
                                       environment="本地隔离", task="T2")]
        case.reopen_deferred()
        case.plan_round("T2")
        case.deliver("T2")
        case.stage("archive-requirement", DUAL, "R17")
        case.approved("archive", "R17", "requirement", "--revision", 2)
        self.proofs(case, scope)
        self.proofs(case, scope, 1)
        self.previous_maps(case, scope, verified=False)
        scope.pop("specimen")
        snapshots = atlas.Atlas(case.root, scope, {}).data["tasks"]
        self.assertEqual([t["stages"]["testing"] for t in snapshots], ["待复验", "已通过"])

    def test_a_later_writer_must_have_a_verified_formal_delivery_to_replace_the_specimen(self):
        from test_lifecycle import DUAL
        case = self.project_case()
        scope = self.pinned_delivery(case)
        scope.pop("second")
        path = case.root / scope["specimen"]
        old = path.read_bytes()
        case.reopen_deferred()
        case.params["files"] = ["./source.py"]
        case.plan_round("T2")
        case.deliver("T2", candidate=lambda: case.code("./source", "已核实的接续交付"))
        self.proofs(case, scope)
        self.proofs(case, scope, 1)

        def verified():
            data = atlas.Atlas(case.root, scope, {}).data
            return [task["rounds"][-1]["verified"] for task in data["tasks"]]

        self.assertEqual(verified(), [False, True])
        case.stage("archive-requirement", DUAL, "R17")
        case.approved("archive", "R17", "requirement", "--revision", 2)
        self.assertEqual(verified(), [True, True])
        proof = scope.pop("proof2")
        self.assertEqual(verified(), [False, False])
        scope["proof2"] = proof
        latest = path.read_bytes()
        for invalid in (old, b"unrelated"):
            path.write_bytes(invalid)
            self.assertEqual(verified(), [False, False])
        path.write_bytes(latest)
        self.assertEqual(verified(), [True, True])

    def test_bound_fact_needs_its_specimen_for_delivery_and_dependents_even_after_archive(self):
        from test_lifecycle import DUAL
        case = self.project_case()
        scope = self.pinned_delivery(case)
        case.params["dependencies"] = ["T1"]
        case.plan_round("T2")
        case.deliver("T2")
        self.proofs(case, scope)
        self.proofs(case, scope, 1)

        def check(valid):
            data = atlas.Atlas(case.root, scope, {}).data
            for task in data["tasks"]:
                self.assertEqual(task["stages"]["testing"], "已通过" if valid else "待复验")
                self.assertEqual(task["rounds"][-1]["verified"], valid)
            self.assertEqual(data["requirements"][0]["clauses"][0]["status"], "已满足" if valid else "未验证")

        for archived in (False, True):
            if archived:
                case.stage("archive-requirement", DUAL, "R17")
                case.approved("archive", "R17", "requirement", "--revision", 1)
            check(True)
            path = scope.pop("specimen")
            check(False)
            if archived:
                self.previous_maps(case, scope, verified=True)
            scope["specimen"] = path
            original = (case.root / path).read_bytes()
            case.file(path, "rule='允许跨店撤回'")
            check(False)
            (case.root / path).unlink()
            check(False)
            (case.root / path).write_bytes(original)
            check(True)

    def test_only_verified_writes_can_replace_proof_code_or_a_recorded_test_input(self):
        for execution in (False, True):
            with self.subTest(execution=execution):
                case = self.project_case()
                scope = dict(model=".requirements/panorama/model.json", product="spec.md", ui="page.html",
                             plan="plan.md", cases="cases.md", code="source.py")
                if execution:
                    (case.root / "base").mkdir()
                    case.file("base/source.py", "current = True")
                    case.file("base/other.py", "scope = 'local'")
                    proof = case.fact_receipt("base", "禁止跨店撤回")
                    fid = case.approved("feature", "--title", "既有权限", "--source", "spec.md", "--role", "申请人",
                                        "--detail", "禁止跨店撤回", "--environment", "本地隔离",
                                        "--baseline", "pc@123", *proof)["id"]
                    scope.update(code="base/source.py", other="base/other.py", receipt="test.json",
                                 log="test.json.output.txt")
                else:
                    _, fid = case.source_fact()
                    scope.update(fact="fact.md")
                case.target["features"] = [fid]
                case.start()
                case.approved("link", "T1", "--feature", fid + "@1", "--baseline", "pc@123")
                case.params["files"] = [scope["code"]]
                case.plan_round()
                case.deliver(candidate=lambda: case.code(scope["code"][:-3], "改为核对门店"))
                self.proofs(case, scope)

                def verified():
                    return atlas.Atlas(case.root, scope, {}).data["tasks"][0]["rounds"][-1]["verified"]

                self.assertTrue(verified())
                for key in (("code", "other", "receipt", "log") if execution else ("code", "fact")):
                    path = scope.pop(key)
                    self.assertFalse(verified())
                    scope[key] = path
                    original = (case.root / path).read_bytes()
                    case.file(path, "未核实的改动")
                    self.assertFalse(verified())
                    (case.root / path).write_bytes(original)
                self.assertTrue(verified())
                if execution:
                    case.file("base/extra.py", "scope = 'other'")
                    scope["extra"] = "base/extra.py"
                    self.assertFalse(verified())

    def test_text_primary_does_not_disclose_an_unselected_fact_specimen(self):
        case = self.project_case()
        quote = "rule='受限原句'"
        case.file("specimen.py", quote)
        fid = case.approved("feature", "--title", "受限标题", "--source", "本人确认", "--role", "受限角色",
                            "--environment", "受限环境", "--baseline", "受限基线", "--detail", "受限原句",
                            "--proof", "specimen.py:1", "--quote", quote)["id"]
        case.approved("requirement", "--title", "受限标题", "--source", "本人确认", "--detail", "受限原句",
                      "--proof", "specimen.py:1", "--quote", quote)
        scope = {"m": ".requirements/panorama/model.json"}
        for chosen in (False, True):
            with self.subTest(chosen=chosen):
                if chosen:
                    scope["code"] = "specimen.py"
                model = atlas.Atlas(case.root.resolve(), scope, {})
                raw = atlas.render_text("m/model.json", model.selected.original("m/model.json"), model.selected)[0]
                shown = [raw, model.body.decode(), atlas_facts.brief(model.data)]
                if shutil.which("node"):
                    route = "feature/" + fid
                    views = self.reader_views(model.data, route, route + "/version/1")
                    shown.append(json.dumps(views, ensure_ascii=False))
                    if chosen:
                        self.assertIn(f'href="#{route}"', views["code/specimen.py"])
                for text in shown:
                    self.assertEqual("受限" in text, chosen, text[:200])
                    self.assertEqual("specimen.py" in text, chosen)
                for row in model.data["features"] + model.data["requirements"]:
                    self.assertEqual(row["sourceText"], "本人确认")
                    self.assertEqual("note" in row["proof"], not chosen)
                    self.assertEqual(row["versions"][0]["proof"], row["proof"])

    def test_fix_batch_and_issue_copies_follow_their_implementation(self):
        import test_lifecycle
        case = self.project_case()
        case.start()
        case.plan_round()
        case.stage("develop", case.code())
        case.stage("pre", case.defect("B1"))
        case.stage("fix", lambda: {**case.code(value="fixed"), "rootCause": "受限原因",
                                   "after": "受限改动", "fixedAt": test_lifecycle.AT}, more=("--bug", "B1"))
        scope = {"m": ".requirements/panorama/model.json", "prd": "spec.md", "plan": "plan.md"}
        for chosen in (False, True):
            with self.subTest(chosen=chosen):
                if chosen:
                    scope["code"] = "T1.py"
                model = atlas.Atlas(case.root.resolve(), scope, {})
                text = atlas.render_text("m/model.json", model.selected.original("m/model.json"), model.selected)[0]
                batch = json.loads(text)["tasks"][0]["batches"][0]
                task = model.data["tasks"][0]
                self.assertEqual(task["rounds"][0]["plan"], case.plan["detail"])
                self.assertEqual(task["issues"][0]["cause"], batch["rootCause"])
                self.assertEqual(task["rounds"][0]["implementation"]["after"], batch["changes"])
                for content in (text, model.body.decode()):
                    self.assertEqual("受限改动" in content, chosen)
                    self.assertEqual("受限原因" in content, chosen)
                if not chosen:
                    self.assertIn(atlas_sources.OUTSIDE, batch["changes"])
        case.stage("pre", case.defect("B2"))
        def second_fix():
            report = case.code(value="next")
            report["files"].append(case.file("second.py", "added = True"))
            return {**report, "rootCause": "另一原因", "after": "另一改动", "fixedAt": test_lifecycle.AT}
        case.stage("fix", second_fix, more=("--bug", "B2"))
        model = atlas.Atlas(case.root.resolve(), scope, {})
        text = atlas.render_text("m/model.json", model.selected.original("m/model.json"), model.selected)[0]
        batches = json.loads(text)["tasks"][0]["batches"]
        self.assertEqual([b["changes"] for b in batches], ["受限改动", atlas_sources.OUTSIDE])
        self.assertEqual([i["cause"] for i in model.data["tasks"][0]["issues"]], ["受限原因", atlas_sources.OUTSIDE])
        self.assertNotIn("另一改动", text + model.body.decode())

    def test_same_release_feature_revision_never_explains_later_external_drift(self):
        import test_lifecycle
        case = self.project_case()
        case.file("source.py", "rule='原规则'")
        feature = ("feature", "--title", "已有撤回", "--source", "spec.md", "--role", "申请人",
                   "--environment", "本地隔离", "--baseline", "pc@1", "--detail", "原规则",
                   "--proof", "source.py:1", "--quote", "rule='原规则'")
        fid = case.approved(*feature)["id"]
        case.target["changes"] = [dict(id=fid, base=1, task="T1", title="已有撤回", detail="同店待审可撤回",
                                       source="spec.md", scope="PC", role="申请人", environment="本地隔离", baseline="pc@2")]
        case.start()
        case.approved("link", "T1", "--feature", fid + "@1")
        case.plan_round()
        case.deliver()
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                 "code": "T1.py", "plan": "plan.md", "cases": "cases.md", "orig": "source.py"}
        self.proofs(case, scope)
        def read():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            return data["features"][0], data["tasks"][0], data["requirements"][0]["clauses"][0]["status"]
        self.assertEqual(read()[2], "已满足")
        case.stage("archive-requirement", test_lifecycle.DUAL)
        case.approved("archive", "R17", "requirement", "--revision", 1)
        current, task, status = read()
        self.assertEqual((status, task["stages"]["testing"]), ("已满足", "已通过"))
        self.assertEqual(task["contexts"][0]["features"], [dict(id=fid, revision=1)])
        self.assertEqual(task["rounds"][0]["features"], [dict(id=fid, revision=2)])
        self.assertEqual(current["versions"][1]["tasks"], [dict(task="T1", round=1)])
        self.assertNotIn("tasks", current["versions"][0])
        altered = case.model()
        altered["features"][0]["versions"][1]["baseline"] = "pc@other"
        case.file("model.json", json.dumps(altered))
        unrelated = atlas.Atlas(case.root.resolve(), dict(scope, model="model.json"), {}).data
        self.assertNotIn("tasks", unrelated["features"][0]["versions"][1])
        self.assertEqual(unrelated["requirements"][0]["clauses"][0]["status"], "未验证")
        self.assertFalse(unrelated["tasks"][0]["rounds"][0]["verified"])
        for role in ("他人", "申请人"):
            latest = case.model()["features"][0]["versions"]
            extra = list(feature)
            extra[extra.index("申请人")] = role
            extra[extra.index("pc@1")] = "pc@3"
            case.approved(*extra, "--id", fid, "--revision", len(latest))
            self.assertEqual(read()[2], "已满足" if role == "他人" else "未验证")
        self.assertEqual(read()[1]["stages"]["testing"], "待复验")

    def test_archive_conflict_pauses_work_and_preserves_original_observations(self):
        import test_lifecycle
        case, scope = self.lifecycle_case()
        failed = {**test_lifecycle.DUAL, "logic": {
            **test_lifecycle.DUAL["logic"], "verdict": "fail", "issues": ["归档前接收人待确认"]}}
        case.create("R17", "archive-prd", failed)
        case.dispatch("R17", "archive-prd", action="receipt", data=failed)
        def read():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            req, task = data["requirements"][0], data["tasks"][0]
            self.assertEqual((task["status"], data["progress"]["done"]), ("blocked", 0))
            self.assertEqual(req["clauses"][0]["status"], "待确认")
            self.assertEqual(req["clauses"][0]["outcomes"], {"PC": "pass"})
            return req["conflict"]
        self.assertIn("收讫", read())
        case.dispatch("R17", "archive-prd", action="ack")
        self.assertIn("归档前接收人待确认", read())

    def test_text_source_cannot_stand_in_for_a_missing_product_document(self):
        def configure(case):
            case.target.update(source="本人本次确认")
        case, scope = self.lifecycle_case(configure)
        def read():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            req = data["requirements"][0]
            return req["state"], req["logic"], req["clauses"][0]["status"]
        self.assertEqual(read(), ("pass", "pass", "已满足"))
        for name in ("product", "ui"):
            raw = scope.pop(name)
            self.assertEqual(read(), ("pending", "pending", "未验证"))
            scope[name] = raw
        for source in ("spec.md", "spec.md ", "outside/not-selected.txt", "/tmp/source", "file:spec.md"):
            self.assertFalse(atlas_facts.text_source(dict(source=source, sourceBinding={"status": "text"})))

    def reader_views(self, data, *routes):
        # Exercise the actual view, reverse lookup and search data builders without a browser or a server.
        source = (SCRIPTS.parent / "reader/assets/atlas.js").read_text()
        script, trigger, _ = source.partition("  query.addEventListener('input'")
        self.assertTrue(trigger)
        js = "const document = {getElementById: () => ({})}\nconst [payload, routes] = "
        js += json.dumps([data, routes]) + "\n" + script + """
        loadSnapshot(payload)
        const views = {}
        for (const route of routes) {
          const [path, filters] = route.split('?')
          parts = path.split('/')
          params = new URLSearchParams(filters)
          views[route] = indexPage()
        }
        for (const file of payload.files) views[file.id] = relatedToFile(file)
        const index = searchIndex()
        views.search = Object.fromEntries(index.map(hit => [hit.id, hit.text]))
        views.titles = Object.fromEntries(index.map(hit => [hit.id, hit.title]))
        console.log(JSON.stringify(views))
        })()
        """
        output = subprocess.run(["node"], input=js, capture_output=True,
                                timeout=15, text=True)
        self.assertEqual(output.returncode, 0, output.stderr[-1500:])
        return json.loads(output.stdout)

    @unittest.skipUnless(shutil.which("node"), "仅阅读器的 JS 视图断言需要 Node")
    def test_reader_links_to_registration_and_fact_proof_in_both_directions(self):
        case = self.project_case()
        case.register()
        case.file("source.py", "rule='原规则'")
        fid = case.approved("feature", "--title", "已有撤回", "--source", "spec.md", "--role", "申请人",
                            "--environment", "本地隔离", "--baseline", "pc@1", "--detail", "原规则",
                            "--proof", "source.py:1", "--quote", "rule='原规则'")["id"]
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "code": "source.py"}
        feature = "feature/" + fid
        version = feature + "/version/1"
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        shown = self.reader_views(data, feature, version, "req/R17")
        self.assertIn('href="#req/R17"', shown["product/spec.md"])
        self.assertIn("spec.md", shown["req/R17"])
        self.assertIn("product/spec.md", shown["search"]["req/R17"])
        for route in (feature, version):
            self.assertIn('href="#' + route + '"', shown["code/source.py"])
            self.assertIn("source.py · L1", shown[route])
            self.assertIn("code/source.py", shown["search"][route])
        case.add()
        case.cmd("draft", "R17", "--revision", 0,
                 data={**{k: v for k, v in case.target.items() if k not in ("prd", "ui")}, "source": "本人本次确认"})
        import test_lifecycle
        case.stage("requirements", test_lifecycle.DUAL)
        revised = self.reader_views(atlas.Atlas(case.root.resolve(), scope, {}).data,
                                    "req/R17", "review/R17/state", "review/R17/logic", "clause/R17/1")
        self.assertIn('href="#req/R17"', revised["product/spec.md"])
        self.assertIn("登记时的原始口径", revised["req/R17"])
        for route in ("req/R17", "review/R17/state", "review/R17/logic", "clause/R17/1"):
            self.assertIn("本人本次确认", revised[route])
        scope.pop("code")
        restricted = atlas.Atlas(case.root.resolve(), scope, {}).data
        self.assertNotIn("source.py", json.dumps(self.reader_views(restricted, feature, version)))

    @unittest.skipUnless(shutil.which("node"), "仅阅读器的 JS 视图断言需要 Node")
    def test_reader_dispute_keeps_failure_visible_and_milestones_separate(self):
        case, scope = self.failed_round(kind="rule", verdict="fail")
        routes = ("overview", "req/R17", "clause/R17/1", "task/T1", "task/T1/round/1",
                  "requirements?audit=disputed", "requirements?audit=pass")
        def read():
            return self.reader_views(atlas.Atlas(case.root.resolve(), scope, {}).data, *routes)
        views = read()
        self.assertIn("实测失败", views["overview"])
        self.assertIn("暂停执行", views["req/R17"])
        self.assertIn("待确认", views["clause/R17/1"])
        self.assertIn("重复通知", views["search"]["clause/R17/1"])
        self.assertIn("通知对象有争议", views["search"]["req/R17"])
        self.assertIn('href="#req/R17"', views["requirements?audit=disputed"])
        self.assertNotIn('href="#req/R17"', views["requirements?audit=pass"])
        for route in routes[2:5]:
            self.assertIn("重复通知", views[route])
            self.assertIn("失败", views[route])
        self.assertIn("上线状态</dt><dd>已通过", views["task/T1"])
        self.assertIn("测试结果</dt><dd>未通过", views["task/T1"])
        self.assertIn("业务验收</dt><dd>未通过", views["task/T1"])
        del scope["proof-1"]
        changed = read()
        for route in routes:
            self.assertNotIn("重复通知", changed[route])
        self.assertNotIn("实测失败", changed["overview"])
        self.assertNotIn("重复通知", changed["search"]["clause/R17/1"])

    def test_project_paths_cannot_be_rebound_to_a_directory_with_the_same_alias(self):
        def setup(case):
            (case.root / "client").mkdir()
            (case.root / "peer").mkdir()
            code = case.code
            def paired(key, version):
                report = code(key, version)
                case.file("peer/save.ts", "withdraw = true")
                report["files"] = [case.file("client/save.ts", "withdraw = true")]
                return report
            case.code = paired
        case, scope = self.lifecycle_case(setup)
        scope.update(pc="client", client="peer")
        def read():
            guide = {"features": [{"id": "peer", "source": "client/save.ts"}]}
            data = atlas.Atlas(case.root.resolve(), scope, guide).data
            self.assertEqual(data["features"][0]["source"]["file"], "client/save.ts")
            return data["requirements"][0]["clauses"][0]
        self.assertEqual(read()["refs"][0]["file"], "pc/save.ts")
        self.assertEqual(read()["status"], "已满足")
        case.file("client/save.ts", "withdraw = false")
        self.assertEqual(read()["status"], "未验证")
        del scope["pc"]
        self.assertIn("note", read()["refs"][0])
        self.assertEqual(read()["status"], "未验证")

    def test_independent_task_loses_credit_with_missing_evidence_and_does_not_reuse_old_rounds(self):
        case, scope = self.lifecycle_case(req=None)
        def read():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            self.assertFalse(data["requirements"])
            return data["tasks"][0], data["progress"]["done"], atlas_facts.brief(data)
        self.assertEqual(read()[0]["stages"]["testing"], "已通过")
        scope["previous"] = scope.pop("proof")
        case.round = 2
        case.plan_round()
        case.deliver()
        self.proofs(case, scope)
        self.assertEqual(read()[1], 1)
        proof = scope.pop("proof")
        task, done, brief = read()
        self.assertEqual((task["status"], task["stages"]["testing"], done), ("blocked", "待复验", 0))
        self.assertEqual(task["goal"]["clauses"][0]["status"], "未验证")
        self.assertIn("待复验", brief)
        self.assertFalse(any(r["verified"] for r in task["rounds"]))
        scope["proof"] = proof
        task, done, _ = read()
        self.assertEqual((task["stages"]["testing"], done), ("已通过", 1))
        self.assertEqual([r["verified"] for r in task["rounds"]], [False, True])

    def test_change_material_is_part_of_both_audits_and_the_current_delivery(self):
        def setup(case):
            case.file("feature.md", "功能依据")
            case.target["changes"] = [dict(title="新入口", detail="回读", source="feature.md", scope="PC",
                                            role="本人", baseline="pc@1", environment="本地隔离")]
        case, scope = self.lifecycle_case(setup)
        def state():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            req = data["requirements"][0]
            task = data["tasks"][0]
            return req["state"], req["logic"], req["reviews"][0]["current"], task["status"], req["clauses"][0]["status"]
        denied = ("pending", "pending", False, "blocked", "未验证")
        valid = ("pass", "pass", True, "delivered", "已满足")
        self.assertEqual(state(), denied)
        scope["feature"] = "feature.md"
        self.assertEqual(state(), valid)
        case.file("feature.md", "另外一版")
        self.assertEqual(state(), denied)
        case.file("feature.md", "功能依据")
        self.assertEqual(state(), valid)

    def test_only_applicable_targets_are_required_with_integration_per_case(self):
        import test_lifecycle
        def setup(case):
            case.params.update(scope=["PC", "手机"], integration="required")
            case.target.update(scope=["PC", "手机"], acceptance=["离线推送"], acceptanceScope={"离线推送": ["手机"]})
            case.design["cases"] = [{**test_lifecycle.CASE, "rule": "离线推送"}]
            original = case.observations
            def mobile():
                result = original()
                result["observations"] = [o for o in result["observations"] if o["scope"] == "手机"]
                return result
            case.observations = mobile
        case, scope = self.lifecycle_case(setup)
        def read():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            clause = data["requirements"][0]["clauses"][0]
            self.assertEqual(clause["targets"], ["手机"])
            return clause["status"], clause["outcomes"], data["tasks"][0]["stages"]["testing"]
        self.assertEqual(read(), ("已满足", {"手机": "pass"}, "已通过"))
        for key in ("integration", "proof"):
            original = scope.pop(key)
            self.assertEqual(read(), ("未验证", {"手机": "unknown"}, "待复验"))
            scope[key] = original
        self.assertEqual(read(), ("已满足", {"手机": "pass"}, "已通过"))

    def test_current_integration_failure_counts_without_promoting_integration_success(self):
        import test_lifecycle
        case = test_lifecycle.LifecycleTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.params.update(scope=["PC", "手机"], integration="required")
        case.target.update(scope=case.params["scope"])
        case.start()
        case.plan_round()
        case.stage("develop", case.code())
        case.stage("pre", test_lifecycle.PASS)
        report = {**case.observations(), **case.defect("B1")}
        report["bugs"][0]["scope"] = "手机"
        failure = report["observations"][1]
        actual = {**test_lifecycle.DENIED, "界面提示": "仍在待审"}
        failure.update(verdict="fail", **test_lifecycle.outcome(test_lifecycle.WITHDRAWN, actual))
        case.stage("integration", report)
        scope = {"model": ".requirements/panorama/model.json", "product": "spec.md", "ui": "page.html",
                 "code": "T1.py", "plan": "plan.md", "cases": "cases.md"}
        self.proofs(case, scope)
        def read():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            self.assertFalse(data["tasks"][0]["rounds"][0]["verified"])
            self.assertEqual(data["tasks"][0]["stages"]["testing"], "未执行")
            return data["requirements"][0]["clauses"][0]
        clause = read()
        self.assertEqual(clause["status"], "存在缺口")
        self.assertEqual(clause["outcomes"], {"PC": "unknown", "手机": "fail"})
        self.assertEqual([(e["stage"], e["status"], e["valid"]) for e in clause["evidence"]],
                         [("integration", "pass", True), ("integration", "fail", True)])
        for key in ("integration-1", "cases", "code"):
            original = scope.pop(key)
            self.assertEqual(read()["status"], "未验证")
            scope[key] = original
        self.assertEqual(read()["status"], "存在缺口")

    def test_archived_feature_and_history_resolve_to_the_correct_task_round(self):
        import test_lifecycle
        def setup(case):
            case.params.update(scope=["PC", "移动"], integration="required")
            case.target.update(scope=["PC", "移动"], changes=[dict(title="新入口", detail="移动端回读",
                               source="spec.md", scope="移动", role="本人", baseline="mobile@1", environment="本地隔离")])
        case, scope = self.lifecycle_case(setup)
        case.stage("archive-requirement", test_lifecycle.DUAL)
        case.approved("archive", "R17", "requirement", "--revision", 1)
        def read():
            data = atlas.Atlas(case.root.resolve(), scope, {}).data
            return data["features"][0], data["requirements"][0], data["tasks"][0]
        feature, req, task = read()
        self.assertFalse(req["draft"])
        self.assertEqual(req["features"], [feature["id"]])
        self.assertEqual(req["drafts"][0]["features"], [])
        self.assertEqual(req["versions"][0]["tasks"], [{"task": "T1", "round": 1}])
        self.assertEqual(task["release"], {"id": "R17", "revision": "1"})
        self.assertEqual(task["features"], [feature["id"]])
        self.assertEqual(task["rounds"][0]["features"], [{"id": feature["id"], "revision": 1}])
        self.assertEqual(feature["versions"][0]["tasks"], [{"task": "T1", "round": 1}])
        self.assertEqual(req["clauses"][0]["status"], "已满足")
        case.cmd("draft", "T1", "--revision", 1,
                 data={**case.target, "title": "待核实版本", "features": [], "changes": []})
        feature, req, task = read()
        self.assertTrue(req["draft"])
        self.assertEqual((req["version"], req["features"]), ("2", []))
        self.assertEqual(req["versions"][0]["features"], [feature["id"]])
        self.assertEqual(task["rounds"][0]["release"], {"id": "R17", "revision": "1"})
        self.assertEqual(task["features"], [feature["id"]])
        self.assertEqual(feature["versions"][0]["tasks"], [{"task": "T1", "round": 1}])
        self.assertEqual(req["clauses"][0]["status"], "未验证")
        self.assertFalse(req["tasks"])
        self.assertEqual((task["status"], task["stages"]["testing"]), ("delivered", "已通过"))
        first = scope.pop("proof")
        self.assertEqual(read()[2]["stages"]["testing"], "待复验")
        scope["proof"] = first
        self.assertEqual(read()[2]["stages"]["testing"], "已通过")

    def test_same_scope_feature_delivery_needs_an_unambiguous_owner(self):
        import test_lifecycle
        def setup(case):
            change = dict(title="新入口", detail="回读", source="spec.md", scope="PC", role="本人",
                          baseline="pc@1", environment="本地隔离")
            case.target["changes"] = [dict(change, task="T1"), dict(change, title="同端其他功能")]
        case, scope = self.lifecycle_case(setup)
        case.add("T2")
        case.plan_round("T2")
        case.deliver("T2")
        scope.update(code2="T2.py")
        self.proofs(case, scope, 1)
        case.stage("archive-requirement", test_lifecycle.DUAL)
        case.approved("archive", "R17", "requirement", "--revision", 1)
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        named, ambiguous = data["features"]
        first, second = data["tasks"]
        self.assertEqual(first["features"], [named["id"]])
        self.assertEqual(first["rounds"][0]["features"], [dict(id=named["id"], revision=1)])
        self.assertEqual(named["versions"][0]["tasks"], [dict(task="T1", round=1)])
        self.assertFalse(second["features"])
        self.assertFalse(ambiguous["versions"][0].get("tasks"))

    def test_upstream_lost_evidence_invalidates_its_dependent_delivery(self):
        case, scope = self.lifecycle_case()
        case.add("T2")
        case.params["dependencies"] = ["T1"]
        case.plan_round("T2")
        case.deliver("T2")
        scope["code2"] = "T2.py"
        self.proofs(case, scope, 1)
        def status():
            return [t["stages"]["testing"] for t in atlas.Atlas(case.root.resolve(), scope, {}).data["tasks"]]
        self.assertEqual(status(), ["已通过", "已通过"])
        proof = scope.pop("proof")
        self.assertEqual(status(), ["待复验", "待复验"])
        scope["proof"] = proof
        self.assertEqual(status(), ["已通过", "已通过"])

    def test_same_as_project_lifecycle_preserves_proof_and_detects_stale_sources(self):
        from lifecycle import digest, envelope
        def setup(case):
            original = case.observations
            def observed():
                record = original()
                record["milestones"] = [dict(kind="deployment", verdict="pass", environment="隔离",
                                             at=record["observations"][0]["at"], actual="已部署",
                                             **case.file("deploy.log", "隔离部署记录"))]
                return record
            case.observations = observed
        case, scope = self.lifecycle_case(setup)
        def snapshot():
            return atlas.Atlas(case.root.resolve(), scope, {}).data
        data = snapshot()
        self.assertEqual(data["progress"], {"done": 1, "total": 1, "history": 0})
        self.assertEqual(data["tasks"][0]["rounds"][0]["cases"], case.design["detail"])
        self.assertEqual(data["tasks"][0]["rounds"][0]["implementation"]["methods"], "withdraw")
        restricted = atlas.Atlas(case.root.resolve(), {"model": scope["model"]}, {})
        text, _ = atlas.render_text("model/model.json", restricted.selected.original("model/model.json"),
                                    restricted.selected)
        for token in (case.design["detail"], case.plan["detail"], "沿用现有服务", "T1.py", "cases.md", "plan.md"):
            self.assertNotIn(token, restricted.body.decode() + text)
        r = data["requirements"][0]
        self.assertEqual((r["state"], r["logic"]), ("pass", "pass"))
        self.assertEqual(r["clauses"][0]["status"], "已满足")
        self.assertEqual(r["reviews"][0]["state"]["coverage"]["cancel"], "已逐项核对原文")
        self.assertEqual(data["tasks"][0]["stages"]["deployment"], "待复验")
        scope["deploy"] = case.model()["tasks"][0]["rounds"][0]["reviews"][-1]["report"]["milestones"][0]["source"]
        self.assertEqual(snapshot()["tasks"][0]["stages"]["deployment"], "已通过")
        # Keep receipt, hash and delivery self-consistent. A legacy log or a
        # document from another candidate still cannot prove this deployment.
        for legacy in (True, False):
            model = case.model()
            task = model["tasks"][0]
            rd = task["rounds"][0]
            check = rd["reviews"][-1]
            milestone = check["report"]["milestones"][0]
            original = json.loads((case.root / milestone["source"]).read_text())
            original["candidate"] = "earlier"
            milestone.update(case.file("old.json", "已部署" if legacy else json.dumps(original)))
            dispatch = task["dispatches"][check["request"]]
            dispatch["envelopeSha256"] = digest(envelope(dispatch, check["report"]))
            rd["delivery"]["sha256"] = digest([check["version"], check])
            case.file("model.json", json.dumps(model))
            previous = atlas.Atlas(case.root.resolve(), dict(scope, model="model.json", deploy="old.json"), {})
            task = previous.data["tasks"][0]
            self.assertEqual(task["stages"]["testing"], "已通过")
            self.assertEqual(task["stages"]["deployment"], "待复验")
            self.assertFalse(task["rounds"][0]["milestones"][0]["bound"])
        scope.pop("proof")
        self.assertEqual(snapshot()["requirements"][0]["clauses"][0]["status"], "未验证")
        self.assertEqual(snapshot()["tasks"][0]["stages"]["testing"], "待复验")
        case.file("page.html", "新版本")
        self.assertEqual(snapshot()["requirements"][0]["state"], "pending")
        self.assertEqual(snapshot()["tasks"][0]["status"], "blocked")

    def test_project_scopes_evidence_to_each_task_and_case(self):
        case, scope = self.lifecycle_case()
        case.add("T2")
        case.plan_round("T2")
        case.deliver("T2")
        scope.update(code2="T2.py")
        self.proofs(case, scope, 1)
        def snapshot():
            return atlas.Atlas(case.root.resolve(), scope, {}).data
        def clause(data):
            return data["requirements"][0]["clauses"][0]
        self.assertEqual(clause(snapshot())["status"], "已满足")
        del scope["proof2"]
        data = snapshot()
        self.assertEqual(clause(data)["status"], "未验证")
        self.assertEqual([t["stages"]["testing"] for t in data["tasks"]], ["已通过", "待复验"])
        self.assertEqual(clause(data)["tasks"], ["T1", "T2"])
        self.proofs(case, scope, 1)
        self.assertEqual(clause(snapshot())["status"], "已满足")

    def test_project_rejects_unbound_or_incomplete_assertions(self):
        from lifecycle import digest, envelope
        case, scope = self.lifecycle_case()
        scope["model"] = "model.json"
        for key in ("at", "input", "environment", "actual", "expected", "readback", "sha256", "assertion"):
            with self.subTest(key=key):
                model = case.model()
                task = model["tasks"][0]
                check = task["rounds"][0]["reviews"][-1]
                check["report"]["observations"][0].pop(key)
                # Simulate a consistent offline dispatch with a deficient report.
                dispatch = task["dispatches"][check["request"]]
                dispatch["envelopeSha256"] = digest(envelope(dispatch, check["report"]))
                case.file("model.json", json.dumps(model))
                data = atlas.Atlas(case.root.resolve(), scope, {}).data
                self.assertEqual(data["requirements"][0]["clauses"][0]["status"], "未验证")
                self.assertEqual(data["tasks"][0]["stages"]["testing"], "待复验")
        # Pin a real document from the wrong stage, keeping the stored envelope and delivery self-consistent.
        model = case.model()
        task = model["tasks"][0]
        rd = task["rounds"][0]
        check = rd["reviews"][-1]
        obs = check["report"]["observations"][0]
        raw = json.loads((case.root / obs["source"]).read_text())
        raw["stage"] = "integration"
        obs.update(case.file(obs["source"], json.dumps(raw)))
        dispatch = task["dispatches"][check["request"]]
        dispatch["envelopeSha256"] = digest(envelope(dispatch, check["report"]))
        rd["delivery"]["sha256"] = digest([check["version"], check])
        case.file("model.json", json.dumps(model))
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        clause = data["requirements"][0]["clauses"][0]
        self.assertEqual(clause["status"], "未验证")
        self.assertIn("实测原件", clause["evidence"][0]["reason"])

    def test_misattributed_or_reused_review_stays_in_history_only(self):
        import test_lifecycle
        case, scope = self.lifecycle_case()
        case.cmd("draft", "T1", "--revision", 1, data={**case.target, "title": "修订撤回"})
        case.stage("requirements", test_lifecycle.DUAL)
        data = atlas.Atlas(case.root.resolve(), scope, {}).data
        self.assertEqual([r["current"] for r in data["requirements"][0]["reviews"]], [False, True])
        scope["model"] = "model.json"
        for issue in ("thread", "task", "request", "ack", "report"):
            with self.subTest(issue=issue):
                model = case.model()
                first, second = model["requirements"][0]["drafts"]
                old, check = first["reviews"][0], second["reviews"][0]
                if issue == "thread":
                    old["receipt"]["thread"] = check["receipt"]["thread"]
                elif issue == "ack":
                    model["tasks"][0]["dispatches"][check["request"]]["acks"].clear()
                elif issue == "report":
                    check["report"]["logic"]["basis"] = "与原件不同的说法"
                else:
                    check[issue] = "wrong"
                case.file("model.json", json.dumps(model))
                data = atlas.Atlas(case.root.resolve(), scope, {}).data
                req = data["requirements"][0]
                self.assertEqual((req["state"], req["logic"]), ("pending", "pending"))
                self.assertFalse(any(r["current"] for r in req["reviews"]))
                self.assertEqual(data["tasks"][0]["status"], "blocked")

    def test_legacy_cards_preserve_stories_records_and_bound_sources_as_history(self):
        from panorama import make_model
        self.file("proofs/past.log", "当时观察")
        link = "../proofs/past.log"
        model = make_model(dict(id="R1", title="旧申请", source="旧需求", raw_request="补件", goal="补交材料",
                                features=[dict(id="correct", title="门店整改")],
                                records=[dict(id="check", kind="verification", title="旧记录", detail="模拟",
                                              expected="成功", actual="提醒", features=["correct"],
                                              sources=[link, "../other/avoid-me.md"])]))
        model["work"]["records"][0]["sourceBindings"] = {
            link: {"status": "bound", "sha256": sha256("当时观察".encode()).hexdigest()},
            "../other/avoid-me.md": {"status": "unavailable"}}
        self.file("cards/model.json", json.dumps(model))
        self.file("stories/model.json", json.dumps({"work": {"id": "R2", "title": "旧故事",
            "stories": {"s": {"title": "申请", "flow": ["确认", "提交"]}}}}))
        source = {"card": "cards/model.json", "story": "stories", "proof": "proofs/past.log"}
        data = atlas.Atlas(self.root, source, {}).data
        self.assertEqual(data["progress"], {"done": 0, "total": 0, "history": 0})
        self.assertEqual(data["features"][0]["title"], "门店整改")
        first, second = data["requirements"]
        self.assertEqual(first["features"], ["correct"])
        record = first["records"][0]
        self.assertEqual((record["expected"], record["actual"]), ("成功", "提醒"))
        self.assertEqual(record["refs"][0]["file"], "proof/past.log")
        self.assertIn("note", record["refs"][1])
        self.assertNotIn("avoid-me", json.dumps(data))
        self.assertEqual(second["clauses"][0]["steps"], ["确认", "提交"])
        self.file("proofs/past.log", "替换原件")
        refs = atlas.Atlas(self.root, source, {}).data["requirements"][0]["records"][0]["refs"]
        self.assertIn("已变", refs[0]["note"])

    def test_legacy_contexts_preserve_adopted_versions_without_cross_feature_inference(self):
        row = dict(detail="说明", source="rules/spec.md", sourceBinding={"status": "text"}, recordedAt="2026-01-01")
        feature = dict(**row, role="店长", environment="隔离", baseline="旧版")
        contexts = [dict(revision=n, recordedAt="2026-01-01", baseline=[], requirements=[dict(id="R", revision=n)],
                         features=[dict(id=fid, revision=1)]) for n, fid in enumerate(("A", "B"), 1)]
        model = {"schema": "project-panorama/1", "revision": 2, "tasks": [
                     dict(**row, id="T", title="任务", contexts=contexts, results=[])],
                 "features": [dict(id=fid, title=fid, versions=[dict(**feature, revision=1, title=fid)])
                              for fid in ("A", "B")],
                 "requirements": [dict(id="R", title="新版", versions=[
                     dict(**row, revision=1, title="旧版", features=["A"]),
                     dict(**row, revision=2, title="新版", features=["B"])])]}
        self.file("model.json", json.dumps(model))
        data = atlas.Atlas(self.root, {"model": "model.json", "product": "rules"}, {"focus": "A",
            "flows": [dict(id="fb", title="流程 B", feature="B", steps=[dict(title="提交 B")])]}).data
        task = data["tasks"][0]
        req = data["requirements"][0]
        self.assertEqual(task["contexts"], contexts)
        self.assertEqual(task["features"], ["B"])
        self.assertEqual(req["features"], ["B"])
        self.assertEqual(req["versions"][0]["title"], "旧版")
        self.assertEqual(data["progress"], {"done": 0, "total": 0, "history": 1})
        self.assertEqual(data["focus"], "A")
        self.assertEqual(data["flows"][0]["feature"], "B")
        with self.assertRaisesRegex(ValueError, "功能需要不重复的代号"):
            atlas.Atlas(self.root, {"model": "model.json"}, {"features": [dict(id="B", title="重复")]})
        self.assertNotIn("提交 B", atlas_facts.brief(data))
        self.assertIn("尚未核实", atlas_facts.brief(data))

    def test_invalid_map_reports_recoverable_input_errors(self):
        for invalid in ({"title": "仅有标题"}, {"source": "api/save.ts"}, {"title": "", "source": "api/save.ts"}):
            with self.subTest(risk=invalid), self.assertRaises(ValueError):
                atlas.Atlas(self.root, self.source, {"risks": [invalid]})
        self.guide["requirements"].append(self.guide["requirements"][0])
        with self.assertRaisesRegex(ValueError, "不重复"):
            self.open()
        self.guide["requirements"].pop()
        self.guide["sources"][0]["files"] = ["../other/avoid-me.md"]
        self.assertFalse(self.open().selected.sources[0]["count"])
        self.guide["risks"] = [str(self.root / "other/avoid-me.md")]
        with self.assertRaisesRegex(ValueError, "资料|路径"):
            self.open().save()


def adjacent_reference_cases():
    definitions = (
        "[公开说明]: public.md\n"
        "[核销限额八万]: private.md\n"
        "[可查]: public.md\n"
        "[限额]: private.md"
    )
    for kind, gap in (
        ("comment", "<!-- 普通注释 -->"),
        ("space", " "),
        ("newline", "\n"),
    ):
        for left, right, form in (
            ("[公开说明]", "[核销限额八万]", "short"),
            ("[公开说明][可查]", "[核销限额八万]", "public"),
            ("[公开说明]", "[核销限额八万][限额]", "private"),
            ("[公开说明][可查]", "[核销限额八万][限额]", "both"),
        ):
            for order, pair in enumerate(((left, right), (right, left))):
                name = f"pair-{kind}-{form}-{order}.md"
                yield name, (gap.join(pair), definitions)


class AtlasSourceScope08Test(unittest.TestCase):
    """Exercise bound API responses without starting an HTTP listener."""

    file = AtlasTest.file
    reader_views = AtlasTest.reader_views

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def response(self, model, route="/api/atlas", query=""):
        handler = unittest.mock.Mock()
        model.answer(handler, route, query)
        status, payload, *_ = handler.answer.call_args.args
        self.assertEqual(status, 200)
        return json.loads(payload)

    def original(self, model, key):
        query = "snapshot=" + model.version + "&id=" + model.selected.files[key]["key"]
        return self.response(model, "/api/atlas/file", query)

    def test_standalone_and_embedded_html_follow_link_selection_before_discovery(self):
        text = ('<a\n title="1 > 0" href="private.md#L1">核销限额八万\n'
                'app.get("/hidden-order")\n</a>\n<a href="public.md">公开文字</a>\n末行')
        inline = '\n<script>app.get("/public-order")</script>'
        self.file("private.md", "# 核销原件")
        self.file("public.md", "# 公开原件")
        docs = ["page.html", "draft.HTML", "spec.md"]
        for name in docs:
            self.file(name, text + inline if name.lower().endswith(".html") else text)
        for selected in (False, True, False):
            names = docs + ["public.md"] + (["private.md"] if selected else [])
            guide = {"sources": [{"id": "ui", "files": names}]}
            with patch.object(atlas_sources, "readable", wraps=atlas_sources.readable) as reads:
                model = atlas.Atlas(self.root, {"ui": "."}, guide)
                for name in docs:
                    payload = self.original(model, "ui/" + name)
                    view = payload["text"]
                    self.assertEqual("核销限额八万" in view, selected)
                    self.assertEqual("/hidden-order" in view, selected)
                    self.assertEqual("ui/private.md" in payload["links"].values(), selected)
                    self.assertEqual(atlas.OUTSIDE in view, not selected)
                    self.assertIn("公开文字", view)
                    self.assertEqual(view.splitlines().index("末行"), 5)
                    if name.lower().endswith(".html"):
                        self.assertIn("/public-order", view.splitlines()[6])
                        if selected:
                            self.assertIn("/hidden-order", view.splitlines()[2])
            self.assertEqual("private.md" in str(reads.call_args_list), selected)
            shown = model.body.decode() + atlas_facts.brief(model.data)
            if shutil.which("node"):
                shown += json.dumps(self.reader_views(model.data, "overview"), ensure_ascii=False)
            self.assertEqual("/hidden-order" in shown, selected)
            self.assertIn("/public-order", shown)
            for lead in model.data["leads"]:
                self.assertEqual(lead["line"], 3 if lead["value"] == "/hidden-order" else 7)
            if not selected:
                self.assertNotIn("private.md", shown)
                self.assertNotIn("核销限额八万", shown)

    def test_comments_and_quoted_attributes_are_not_link_boundaries(self):
        self.file("plan.md", "本轮范围")
        for name in ("details.html", "notes.md"):
            text = ('# <a href="plan.md"><!-- </a> --><span title="</a>">门店额度</span>\n'
                    'app.get("/order-limit")\n</a>\n公开行')
            self.file(name, text)
            for visible in (False, True, False):
                with self.subTest(name=name, visible=visible):
                    names = [name, "plan.md"] if visible else [name]
                    model = atlas.Atlas(self.root, {"product": "."}, {"sources": [{"id": "product", "files": names}]})
                    key = "product/" + name
                    view = self.original(model, key)["text"]
                    self.assertEqual(view.splitlines().index("公开行"), 3)
                    self.assertEqual("门店额度" in view, visible)
                    self.assertEqual("/order-limit" in view, visible)
                    result = model.body.decode() + atlas_facts.brief(model.data)
                    if name.endswith(".html"):
                        self.assertEqual("/order-limit" in result, visible)
                    else:
                        self.assertEqual("门店额度" in model.selected.files[key]["title"], visible)
                    if not visible:
                        self.assertNotIn("门店额度", result)
                        self.assertNotIn("/order-limit", result)

    def test_comment_separates_shortcut_from_explicit_reference(self):
        self.file("public.md", "# 公开原件")
        self.file("private.md", "# 核销原件")
        key = "product/spec.md"

        for duplicate in (False, True):
            definitions = ["[公开说明]: public.md"]
            if duplicate:
                definitions.append("[核销限额八万]: public.md")
            definitions.append("[限额]: private.md")
            source = (
                "# [公开说明]<!-- 普通注释 -->[核销限额八万][限额]\n\n"
                + "\n".join(definitions) + "\n末行"
            )
            self.file("spec.md", source)

            for selected in (False, True, False):
                with self.subTest(duplicate=duplicate, selected=selected):
                    names = ["spec.md", "public.md"]
                    if selected:
                        names.append("private.md")
                    guide = {"sources": [{"id": "product", "files": names}]}

                    with patch.object(atlas_sources, "readable",
                                      wraps=atlas_sources.readable) as reads:
                        model = atlas.Atlas(self.root, {"product": "."}, guide)
                        payload = self.original(model, key)

                    view = payload["text"]
                    title = model.selected.files[key]["title"]
                    req = next(row for row in model.data["requirements"]
                               if row["source"]["file"] == key)
                    self.assertEqual(req["title"], title)

                    for value in (title, view.splitlines()[0]):
                        self.assertIn("公开说明", value)
                        self.assertEqual("核销限额八万" in value, selected)
                        self.assertEqual(atlas.OUTSIDE in value, not selected)

                    self.assertNotIn("<!--", view)
                    self.assertEqual(view.count("\n"), source.count("\n"))
                    self.assertEqual(view.splitlines().index("末行"),
                                     source.splitlines().index("末行"))
                    self.assertIn("product/public.md", payload["links"].values())
                    self.assertEqual("product/private.md" in payload["links"].values(),
                                     selected)
                    self.assertEqual("private.md" in str(reads.call_args_list),
                                     selected)
                    if not selected:
                        self.assertNotIn("private.md", view)
                        self.assertNotIn(
                            "核销限额八万",
                            model.body.decode() + atlas_facts.brief(model.data),
                        )

    def test_adjacent_references_keep_independent_selection(self):
        docs = {
            "comment.md": "[核销限额八万]<!-- 普通注释 -->[公开说明](public.md)",
            "space.md": "[核销限额八万] [公开说明](public.md)",
            "inline.md": "[核销限额八万][公开说明](public.md)",
            "full.md": "[核销限额八万][限额][公开说明](public.md)",
            "collapsed.md": "[核销限额八万][][公开说明](public.md)",
            "reference.md": "[核销限额八万][公开说明][可查]",
            "shortcut.md": "[核销限额八万] [公开说明]",
        }
        last_lines = {}
        pairs = dict(adjacent_reference_cases())
        docs.update({name: heading for name, (heading, _) in pairs.items()})
        self.file("private.md", "# 核销原件")
        self.file("public.md", "# 公开原件")
        for name, heading in docs.items():
            definitions = "[核销限额八万]: private.md\n[限额]: private.md"
            if name == "reference.md":
                definitions += "\n[可查]: public.md"
            if name == "shortcut.md":
                definitions += "\n[公开说明]: public.md"
            if name in pairs:
                definitions = pairs[name][1]
            text = f"# {heading}\n\n{definitions}\n末行"
            last_lines[name] = text.count("\n")
            self.file(name, text)

        for selected in (False, True, False):
            names = [*docs, "public.md"] + (["private.md"] if selected else [])
            guide = {"sources": [{"id": "product", "files": names}]}
            with patch.object(atlas_sources, "readable",
                              wraps=atlas_sources.readable) as reads:
                model = atlas.Atlas(self.root, {"product": "."}, guide)
                shown = model.body.decode() + atlas_facts.brief(model.data)
                for name in docs:
                    with self.subTest(name=name, selected=selected):
                        key = "product/" + name
                        payload = self.original(model, key)
                        view = payload["text"]
                        if not selected and name in ("reference.md", "shortcut.md"):
                            self.assertEqual(view.splitlines()[2:4], ["", ""])
                        title = model.selected.files[key]["title"]
                        req = next(row for row in model.data["requirements"]
                                   if row["source"]["file"] == key)
                        self.assertEqual(req["title"], title)
                        heading = docs[name]
                        parts = heading.splitlines()
                        visible = "\n".join(view.splitlines()[:len(parts)])
                        for value, original in ((title, parts[0]), (visible, heading)):
                            restricted = "核销限额八万" in original
                            self.assertEqual("核销限额八万" in value, selected and restricted)
                            self.assertEqual(atlas.OUTSIDE in value, not selected and restricted)
                            self.assertEqual("公开说明" in value, "公开说明" in original)
                        links = payload["links"]
                        self.assertEqual("product/private.md" in links.values(),
                                         selected)
                        self.assertIn("product/public.md", links.values())
                        code = next(k for k, v in links.items()
                                    if v == "product/public.md")
                        href = "#file/" + code
                        if name in pairs:
                            label = "可查" if "[公开说明][可查]" in heading else "公开说明"
                            self.assertIn(f"[{label}]: " + href, view)
                        elif name == "reference.md":
                            self.assertIn("[公开说明][可查]", view.splitlines()[0])
                            self.assertIn("[可查]: " + href, view)
                        elif name == "shortcut.md":
                            self.assertIn("[公开说明]", view.splitlines()[0])
                            self.assertIn("[公开说明]: " + href, view)
                        else:
                            self.assertIn("[公开说明](" + href + ")",
                                          view.splitlines()[0])
                        self.assertNotIn("<!--", view)
                        self.assertEqual(view.splitlines().index("末行"),
                                         last_lines[name])
                        if not selected:
                            self.assertNotIn("核销限额八万", view)
                            self.assertNotIn("private.md", view)

            self.assertEqual("private.md" in str(reads.call_args_list), selected)
            if shutil.which("node"):
                views = self.reader_views(model.data, "overview")
                shown += json.dumps(views, ensure_ascii=False)
            self.assertEqual("核销限额八万" in shown, selected)
            self.assertIn("公开说明", shown)
            if not selected:
                self.assertNotIn("private.md", shown)

    def test_markdown_comments_cannot_change_link_selection_or_line_numbers(self):
        docs = {
            "spec.md": "# [核销限额八万<!-- ] -->](private.md)",
            "opening.md": "# [门店额度<!-- [ -->](private.md#L1)",
            "reference.md": (
                "# [核销规则<!-- ] -->][限额]\n"
                "[限额]:\n  <private.md>"
            ),
            "wrapped.md": (
                "# [折行额度<!-- [\n"
                "普通注释 -->第二行]\n"
                "[限额]\n"
                "[限额]: private.md"
            ),
            "definition.md": (
                "# [审批额度][限额]\n"
                "[限<!-- ] -->额]: private.md"
            ),
            "short.md": (
                "# [退款额度<!-- [ -->][]\n"
                "[退款额度]: private.md"
            ),
        }
        captions = {
            "spec.md": "核销限额八万",
            "opening.md": "门店额度",
            "reference.md": "核销规则",
            "wrapped.md": "折行额度",
            "definition.md": "审批额度",
            "short.md": "退款额度",
        }
        self.file("private.md", "# 核销原件")
        self.file("public.md", "# 公开原件")
        for name, heading in docs.items():
            self.file(name, heading + "\n[公开文字](public.md)\n末行")

        for selected in (False, True, False):
            names = list(docs) + ["public.md"] + (["private.md"] if selected else [])
            guide = {"sources": [{"id": "product", "files": names}]}
            with patch.object(atlas_sources, "readable", wraps=atlas_sources.readable) as reads:
                model = atlas.Atlas(self.root, {"product": "."}, guide)
                shown = model.body.decode() + atlas_facts.brief(model.data)
                for name, heading in docs.items():
                    with self.subTest(name=name, selected=selected):
                        key = "product/" + name
                        caption = captions[name]
                        payload = self.original(model, key)
                        view = payload["text"]
                        title = model.selected.files[key]["title"]
                        req = next(row for row in model.data["requirements"]
                                   if row["source"]["file"] == key)
                        self.assertEqual(req["title"], title)
                        self.assertEqual(caption in title, selected)
                        self.assertEqual(caption in view, selected)
                        self.assertEqual(atlas.OUTSIDE in title, not selected)
                        self.assertEqual(atlas.OUTSIDE in view, not selected)
                        self.assertEqual("product/private.md" in payload["links"].values(), selected)
                        self.assertIn("product/public.md", payload["links"].values())
                        self.assertIn("公开文字", view)
                        self.assertNotIn("<!--", view)
                        self.assertNotIn("普通注释", view)
                        self.assertEqual(view.splitlines().index("末行"), heading.count("\n") + 2)
                        if name == "wrapped.md":
                            self.assertEqual("第二行" in view, selected)
                            if selected:
                                self.assertIn("第二行", view.splitlines()[1])
                        if not selected:
                            self.assertNotIn("private.md", view)

            self.assertEqual("private.md" in str(reads.call_args_list), selected)
            if shutil.which("node"):
                views = self.reader_views(model.data, "overview")
                search = json.dumps([views["titles"], views["search"]], ensure_ascii=False)
                for caption in captions.values():
                    self.assertEqual(caption in search, selected, caption)
                shown += json.dumps(views, ensure_ascii=False)
            for caption in captions.values():
                self.assertEqual(caption in shown, selected, caption)
            if not selected:
                self.assertNotIn("private.md", shown)
                self.assertNotIn("第二行", shown)

    def test_json_remap_cannot_substitute_identical_bytes_under_a_matching_alias(self):
        self.file("routes.json", '{"source":"pc/private.ts","path":"/private-order","title":"限额"}')
        for directory in ("pc", "mobile"):
            self.file(directory + "/private.ts", "// 同文")
        prior = atlas.Atlas(self.root, {"index": "routes.json", "pc": "pc"}, {})
        saved = dict(schema="lw-map/1", guide=prior.guide, version=prior.version,
                     files={k: v["sha256"] for k, v in prior.selected.files.items()})
        self.assertEqual(atlas.Atlas(self.root, {"index": "routes.json", "pc": "pc"}, saved).version, prior.version)
        remapped = {"index": "routes.json", "pc": "mobile"}
        changed = atlas.Atlas(self.root, remapped, {})
        self.assertEqual(prior.selected.fingerprint, changed.selected.fingerprint)
        self.assertNotEqual(prior.version, changed.version)
        with self.assertRaisesRegex(ValueError, "已保存版本"):
            atlas.Atlas(self.root, remapped, saved)
        for real in (False, True, False):
            bindings = {**remapped, **({"desktop": "pc"} if real else {})}
            model = atlas.Atlas(self.root, bindings, {})
            original = self.original(model, "index/routes.json")["text"]
            self.assertEqual("pc/private.ts" in original, real)
            self.assertEqual("限额" in original, real)
            self.assertEqual(atlas.OUTSIDE in original, not real)
            self.assertEqual("/private-order" in atlas_facts.brief(model.data), real)
            if shutil.which("node"):
                search = self.reader_views(model.data, "overview")["search"]
                self.assertEqual("/private-order" in json.dumps(search), real)

    def test_map_and_bindings_must_be_conflict_free_before_open_and_reselection(self):
        self.file("rules/spec.md", "# 列表")
        for name in ("map", "bindings"):
            with self.subTest(name=name):
                doc = self.file(name + "/choice.json", '{}' if name == "map" else '{"product":"rules"}')

                def git(*args, data=None):
                    # Text-mode stdin on Windows expands LF inside Git's index
                    # protocol. Keep both the blob and path records byte-exact.
                    output = subprocess.run(["git", "-C", str(doc.parent), "-c", "core.hooksPath=" + os.devnull,
                                             *args], input=data.encode("utf-8") if data is not None else None,
                                            capture_output=True, check=True).stdout
                    return output.decode("utf-8").strip()

                git("init", "-q")
                git("add", "--", doc.name)
                original = git("hash-object", "-w", doc.name)
                other = git("hash-object", "-w", "--stdin", data='{"title":"旧版"}')
                watched = []
                parsed = atlas.document(str(doc), watched, self.root)
                source = {"product": "rules"} if name == "map" else parsed
                guide = parsed if name == "map" else {}
                model = atlas.Atlas(self.root, source, guide, watched)
                self.response(model)
                git("update-index", "-z", "--index-info",
                    data=f"0 {'0' * len(original)}\t{doc.name}\x00"
                         f"100644 {original} 2\t{doc.name}\x00"
                         f"100644 {other} 3\t{doc.name}\x00")
                self.assertEqual(git("ls-files", "-u").splitlines(),
                                 [f"100644 {original} 2\t{doc.name}", f"100644 {other} 3\t{doc.name}"])
                with self.assertRaises(reader.ReaderError):
                    atlas.Atlas(self.root, source, guide, watched)
                for query in ("", "reselect=" + model.version):
                    with self.assertRaises(reader.ReaderError):
                        self.response(model, query=query)
                git("add", "--", doc.name)
                with self.assertRaises(reader.ReaderError):
                    self.response(model)
                self.response(model, query="reselect=" + model.version)
                self.assertFalse(model.selected.invalid)

    def test_unmerged_selected_index_invalidates_loaded_map_even_with_original_bytes(self):
        for directory in ("repo", "container/nested"):
            with self.subTest(directory=directory):
                path = self.file(directory + "/routes.ts", 'app.get("/base")\n')
                self.file(directory + "/other.ts", 'app.get("/other")\n')

                def git(*args, expect=0):
                    result = subprocess.run(["git", "-C", str(path.parent), "-c", "core.hooksPath=" + os.devnull,
                                             "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                                             "-c", "commit.gpgSign=false", *args], capture_output=True)
                    self.assertEqual(result.returncode, expect, result.stderr)
                    return result.stdout

                git("init", "-q")
                git("add", ".")
                git("commit", "-qm", "base")
                git("checkout", "-qb", "theirs")
                path.write_bytes(b'app.get("/theirs")\n')
                git("commit", "-qam", "theirs")
                git("checkout", "-qb", "ours", "HEAD~")
                original = b'app.get("/ours")\n'
                path.write_bytes(original)
                git("commit", "-qam", "ours")
                head = git("rev-parse", "HEAD")
                source, _, subdir = directory.partition("/")
                key = "pc/" + (subdir + "/" if subdir else "") + "routes.ts"
                model = atlas.Atlas(self.root, {"pc": source}, {})
                self.assertIn("/ours", self.original(model, key)["text"])
                unaffected = atlas.Atlas(self.root, {"one": directory + "/other.ts"}, {})
                alternate = directory + "/ROUTES.TS"
                folded = atlas.Atlas(self.root, {"one": alternate}, {}) if (self.root / alternate).exists() else None
                git("merge", "theirs", expect=1)
                path.write_bytes(original)
                self.assertEqual(git("rev-parse", "HEAD"), head)
                self.assertTrue(git("ls-files", "-u", "--", "routes.ts"))
                index = path.parent / ".git/index"
                before = index.read_bytes()
                unaffected.selected.verify()
                fresh = atlas.Atlas(self.root, {"pc": source}, {})
                self.assertNotIn(key, fresh.selected.files)
                self.assertNotIn("/ours", fresh.body.decode())
                if folded:
                    self.assertIn("one/ROUTES.TS", folded.selected.files)
                    self.assertFalse(atlas.Atlas(self.root, {"one": alternate}, {}).selected.files)
                    with self.assertRaises(reader.ReaderError):
                        self.response(folded)
                with patch.object(atlas_sources, "readable", side_effect=AssertionError("conflict read")):
                    with self.assertRaises(reader.ReaderError) as denied:
                        self.original(model, key)
                    self.assertEqual(denied.exception.status, 409)
                    for route, query in (("/api/atlas", ""), ("/api/atlas/check", "snapshot=" + model.version),
                                         ("/api/atlas", "reselect=" + model.version)):
                        with self.assertRaises(reader.ReaderError) as denied:
                            self.response(model, route, query)
                        self.assertEqual(denied.exception.status, 409)
                self.assertEqual(index.read_bytes(), before)
                git("add", "routes.ts")
                self.assertFalse(git("ls-files", "-u", "--", "routes.ts"))
                with self.assertRaises(reader.ReaderError):
                    self.response(model)
                restored = self.response(model, query="reselect=" + model.version)
                self.assertEqual(restored["snapshot"], model.version)
                self.assertIn("/ours", self.original(model, key)["text"])


class AtlasSourceScope07Test(unittest.TestCase):
    """Selected originals, search payloads and derived leads use one boundary."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    file = AtlasTest.file

    def test_html_link_caption_follows_its_target_before_title_and_search(self):
        docs = {
            "ref.md": '# <a href="private.md">核销限额八万</a>',
            "nested.md": "# <A title='1 > 0' HREF=private.md><b>嵌套标题</b> [可查](public.md)</A>",
            "wrapped.md": '# <a\n href="private&#46;md#L1">折行文字\n第二行</a>',
            "mixed.md": '# [公开 <a href="private.md">内嵌标题</a>](public.md)',
            "inner.md": '# <a href="public.md">公开 <a href="private.md">内层链接</a></a>',
            "slash.md": '# <a href=private.md/>未加引号</a>',
        }
        for name, heading in docs.items():
            self.file(name, heading + '\n<a href="public.md#L2">仍可查</a>\n末行')
        self.file("private.md", "# 原件")
        self.file("public.md", "# 公开\n第二条")
        for selected in (False, True, False):
            files = [*docs, "public.md"] + (["private.md"] if selected else [])
            guide = {"sources": [{"id": "product", "files": files}],
                     "summary": '<a href="product/private.md">指南摘要</a>'}
            with patch.object(atlas_sources, "readable", wraps=atlas_sources.readable) as reads:
                model = atlas.Atlas(self.root, {"product": "."}, guide)
            self.assertEqual(selected, "private.md" in str(reads.call_args_list))
            body = model.body.decode() + atlas_facts.brief(model.data) + json.dumps(model.guide, ensure_ascii=False)
            for name, heading in docs.items():
                key = "product/" + name
                view, links = atlas.render_text(key, model.selected.original(key), model.selected)
                title = model.selected.files[key]["title"]
                req = next(row for row in model.data["requirements"] if row["source"]["file"] == key)
                self.assertEqual(title, req["title"])
                self.assertEqual(atlas.OUTSIDE in title, not selected, name)
                self.assertEqual(view.splitlines().index("末行"), heading.count("\n") + 2)
                self.assertIn("仍可查", view)
                self.assertIn("product/public.md", links.values())
                self.assertEqual(selected, "product/private.md" in links.values())
                body += view
            for value in ("指南摘要", "核销限额八万", "嵌套标题", "折行文字", "第二行", "内嵌标题", "内层链接", "未加引号", "private.md"):
                self.assertEqual(value in body, selected, value)

    def test_json_records_only_feed_routes_after_all_bindings_are_known(self):
        self.file("pc/private.ts", "// 可查\n")
        text = ('[\n {"path":"/private-order","source":"pc/private.ts"},\n'
                ' {"source":{"source":"pc/private.ts#L1"},"features":[{"menuCode":"private-menu",'
                '"children":[{"path":"/nested-route"}]}]},\n'
                ' {"records":[{"source":"pc/private.ts","path":"/deep"},{"path":"/public"}]}\n]')
        self.file("list/routes.json", text)
        key = "index/routes.json"
        for selected in (False, True, False):
            bindings = {"index": "list/routes.json"}
            if selected:
                bindings["pc"] = "pc"
            model = atlas.Atlas(self.root, bindings, {})
            original = atlas.render_text(key, model.selected.original(key), model.selected)[0]
            self.assertEqual(json.loads(original)[-1]["records"][-1]["path"], "/public")
            self.assertEqual(original.splitlines()[-2].count("/public"), 1)
            brief = atlas_facts.brief(model.data)
            self.assertEqual("/private-order" in brief, selected)
            visible = model.body.decode() + brief + original
            leads = model.data["leads"]
            self.assertEqual(leads[-1]["ref"], key + "#L4")
            self.assertEqual(leads[-1]["value"], "/public")
            for value in ("private.ts", "private-menu", "/private-order", "/nested-route", "/deep"):
                self.assertEqual(selected, value in visible, value)
            if selected:
                self.assertEqual(json.loads(original), json.loads(text))
                self.assertEqual([lead["kind"] for lead in leads], ["route", "route", "menu", "route", "route"])
            else:
                self.assertTrue(all(lead["kind"] == "outside" for lead in leads[:-1]))
                self.assertIn(atlas.OUTSIDE, original)
                self.assertEqual(len(model.data["features"]), 1)

    def test_only_restricted_json_route_is_a_break_in_the_chat_and_map(self):
        self.file("routes.json", '[{"source":"pc/private.ts","path":"/private-order"}]')
        self.file("pc/private.ts", "// 来源")
        for selected in (False, True, False):
            bindings = {"index": "routes.json"}
            if selected:
                bindings["pc"] = "pc"
            model = atlas.Atlas(self.root, bindings, {})
            brief = atlas_facts.brief(model.data)
            self.assertEqual("/private-order" in brief, selected)
            self.assertEqual(atlas.OUTSIDE in brief, not selected)
            title = model.selected.files["index/routes.json"]["title"]
            self.assertEqual(title, "routes.json" if selected else "routes.json · " + atlas.OUTSIDE)

    def test_nested_repository_rechecks_ignore_before_reading_an_original(self):
        file = self.file("workspace/group/client/private.ts", 'fetch("/private-order")')
        self.file("workspace/group/client/menu.ts", 'fetch("/public")')
        ignore = self.file("workspace/group/client/.gitignore", "private.ts\n")
        subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, "init", "-q", str(file.parent)], check=True)
        guides = [("workspace", {}), ("workspace/group/client", {}),
                  ("workspace", {"sources": [{"id": "pc", "files": [
                      "group/client/private.ts", "group/client/menu.ts"]}]})]
        for path, guide in guides:
            with patch.object(atlas_sources, "readable", wraps=atlas_sources.readable) as reads:
                model = atlas.Atlas(self.root, {"pc": path}, guide)
            self.assertIn("/public", model.body.decode())
            self.assertNotIn("private.ts", model.body.decode() + str(reads.call_args_list))
            self.assertNotIn("/private-order", model.body.decode() + atlas_facts.brief(model.data))
            ignore.write_text("", encoding="utf-8")
            model = atlas.Atlas(self.root, {"pc": path}, guide)
            self.assertIn("/private-order", model.body.decode())
            ref = next(name for name in model.selected.files if name.endswith("/private.ts"))
            key = model.selected.files[ref]["key"]
            ignore.write_text("private.ts\n", encoding="utf-8")
            with patch.object(atlas_sources, "readable", side_effect=AssertionError("revoked read")):
                with self.assertRaises(reader.ReaderError):
                    model.selected.original(ref)
                with self.assertRaises(reader.ReaderError) as denied:
                    model.answer(None, "/api/atlas/file", "snapshot=" + model.version + "&id=" + key)
                self.assertEqual(denied.exception.status, 409)
            ignore.write_text("", encoding="utf-8")
            with self.assertRaises(reader.ReaderError):
                model.selected.verify()
            model.selected.verify(reselect=True)
            self.assertIn("/private-order", model.body.decode())
            ignore.write_text("private.ts\n", encoding="utf-8")


def load_tests(loader, tests, pattern):
    from suite_workers import isolated
    return isolated(tests, __name__, first=(
        AtlasTest.test_filename_source_id_survives_preview_save_and_remap_only_in_source_declarations,
        AtlasSourceScope08Test.test_unmerged_selected_index_invalidates_loaded_map_even_with_original_bytes,
        AtlasTest.test_map_only_commit_rechecks_original_and_uses_live_snapshot,
        AtlasSourceScope07Test.test_nested_repository_rechecks_ignore_before_reading_an_original,
    ))


if __name__ == "__main__":
    unittest.main()
