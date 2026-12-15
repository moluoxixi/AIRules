from pathlib import Path
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/requirement-flow/scripts/feature_scan.py"


class FeatureScanTest(unittest.TestCase):
    def setUp(self):
        # Runners often enable Git LFS globally. The scanner correctly avoids
        # status in that case. Each fixture must opt into its own filters.
        config = patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        config.start()
        self.addCleanup(config.stop)
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def run_scan(self, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "--project", str(self.root), *args],
                              capture_output=True, text=True)

    def scan(self, *args):
        result = self.run_scan(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def git(self, *args, expect=0):
        p = subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Test",
                            "-c", "user.email=test@example.org", "-c", "commit.gpgSign=false", *args],
                           capture_output=True)
        self.assertEqual(p.returncode, expect, p.stderr)
        return p.stdout

    def traced_scan(self, *scopes):
        """Inspect every Git pathspec before Git can emit a name, and every Python walk."""
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            scan = runpy.run_path(str(SCRIPT))["scan"]
        allowed = [self.root.resolve() / scope for scope in scopes]
        calls = []
        popen = subprocess.Popen
        scandir = os.scandir
        listdir = os.listdir

        def check_directory(directory):
            self.assertTrue(any(Path(directory).is_relative_to(start) for start in allowed), directory)

        def invoke(command, *args, **kwargs):
            self.assertIn("--no-optional-locks", command)
            self.assertIn("core.fsmonitor=false", command)
            self.assertIn("core.hooksPath=" + os.devnull, command)
            directory = Path(command[command.index("-C") + 1])
            for action in ("ls-files", "status", "ls-tree", "check-ignore"):
                if action not in command:
                    continue
                self.assertIn("--", command)
                queries = command[command.index("--") + 1:]
                self.assertTrue(queries)
                for query in queries:
                    if action != "check-ignore" and "--literal-pathspecs" not in command:
                        self.assertTrue(query.startswith(":(icase,literal)"), command)
                        query = query[len(":(icase,literal)"):]
                    check_directory(directory / query)
                    if action == "ls-files" and "--others" in command:
                        self.assertTrue(query.endswith("/") or query == ".", command)
                        self.assertTrue((directory / query).is_dir(), command)
                calls.append(command)
            return popen(command, *args, **kwargs)

        def guarded(walk):
            def call(directory):
                check_directory(directory)
                return walk(directory)
            return call

        with patch.object(subprocess, "Popen", invoke), patch.object(os, "scandir", guarded(scandir)), \
                patch.object(os, "listdir", guarded(listdir)):
            report = scan(self.root, scopes, "", 100, 4000)
        self.assertTrue(any("ls-files" in call for call in calls))
        return report, calls

    def test_git_inventory_and_dirty_state_are_limited_to_each_grant(self):
        self.git("init", "-q")
        source = self.write("client/src/router.ts", 'const path = "/selected";')
        other = self.write("client/private/router.ts", 'const path = "/outside";')
        self.write("client/docs/router.ts", 'const path = "/another";')
        self.write(".codegraph/codegraph.db", "index outside grant")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        other.write_text('const path = "/outside-change";', encoding="utf-8")
        self.write("client/private/untracked-secret.ts", 'router.get("/private");')
        index = self.root / ".git/index"
        before = (index.read_bytes(), index.stat().st_mtime_ns)
        for scopes in (("client/src",), ("client/src", "client/docs/router.ts")):
            report, calls = self.traced_scan(*scopes)
            self.assertTrue(any("status" in call for call in calls))
            self.assertFalse(report["incomplete"])
            self.assertIs(report["repositories"]["."]["dirty"], False)
            self.assertEqual(report["repositories"]["."]["codegraph"]["indexHint"], "uninspected")
            self.assertEqual(report["scannedFiles"], len(scopes))
            self.assertNotIn("client/private", json.dumps(report))
            self.assertNotIn("/outside", json.dumps(report))
            for call in calls:
                output = subprocess.check_output(call)
                self.assertNotIn(b"private/", output)
                self.assertNotIn(b"untracked-secret", output)
        self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)
        with patch.dict(os.environ, {"GIT_DIR": str(self.root / "client/private"),
                                     "GIT_TRACE": str(self.root / "client/private/trace")}):
            self.assertFalse(self.scan("--scope", "client/src")["repositories"]["."]["dirty"])
        self.assertFalse((self.root / "client/private/trace").exists())
        source.write_text('const path = "/current";', encoding="utf-8")
        report = self.scan("--scope", "client/src", "--summary")
        self.assertTrue(report["repositories"]["."]["dirty"])
        self.assertEqual(report["candidates"][0]["entry"], "/current")
        self.git("add", "client/src/router.ts")
        self.assertTrue(self.scan("--scope", "client/src")["repositories"]["."]["dirty"])
        source.unlink()
        self.assertTrue(self.scan("--scope", "client/src")["repositories"]["."]["dirty"])

    def test_single_literal_file_does_not_visit_siblings_or_run_project_filters(self):
        self.git("init", "-q")
        filename = "client/src/routes[x].ts"
        selected = self.write(filename, 'router.get("/selected");')
        sibling = self.write("client/src/routesx.ts", 'router.get("/sibling");')
        self.write(".gitattributes", "*.ts filter=probe\n")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        sibling.write_text('router.get("/sibling-dirty");', encoding="utf-8")
        self.write("client/src/secret.ts", 'router.get("/outside");')
        report, calls = self.traced_scan(filename)
        self.assertIs(report["repositories"]["."]["dirty"], False)
        self.assertEqual([item["entry"] for item in report["candidates"]], ["/selected"])
        self.assertFalse(any("--others" in call for call in calls))
        for call in calls:
            self.assertNotIn(b"routesx.ts", subprocess.check_output(call))
        external = self.write(".git/test-global", '[filter "lfs"]\n\tprocess = git-lfs filter-process\n')
        with patch.dict(os.environ, GIT_CONFIG_GLOBAL=str(external)):
            unknown, calls = self.traced_scan(filename)
            self.assertIsNone(unknown["repositories"]["."]["dirty"])
            self.assertTrue(unknown["incomplete"])
            self.assertFalse(any("status" in call for call in calls))
        self.git("config", "filter.probe.clean", "touch filter-ran; cat")
        self.git("config", "core.fsmonitor", "touch fsmonitor-ran")
        selected.write_text('router.get("/updated!");', encoding="utf-8")
        report, calls = self.traced_scan(filename)
        self.assertIsNone(report["repositories"]["."]["dirty"])
        self.assertTrue(report["incomplete"])
        self.assertFalse(any("status" in call for call in calls))
        self.assertFalse((self.root / "filter-ran").exists())
        self.assertFalse((self.root / "fsmonitor-ran").exists())
        untracked, calls = self.traced_scan("client/src/secret.ts")
        self.assertTrue(any("check-ignore" in call for call in calls))
        self.assertTrue(untracked["repositories"]["."]["dirty"])
        self.assertEqual(untracked["candidates"][0]["sourceState"], "untracked")
        try:
            os.link(sibling, self.root / "client/src/linked.ts")
        except (OSError, NotImplementedError):
            return
        linked, _ = self.traced_scan("client/src/linked.ts")
        self.assertTrue(linked["incomplete"])
        self.assertEqual(linked["scannedFiles"], 0)
        self.assertNotIn("/sibling-dirty", json.dumps(linked))

    def test_file_leads_follow_exact_grants_in_details_summary_and_map(self):
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import atlas
            import atlas_sources
            from feature_scan import scan
        route = "client/routes.ts"
        target = "other/avoid-me.md"
        self.write(route, 'fetch("../other/avoid-me.md")\npath: "./save.ts"\n'
                          'fetch("/orders/submit")\nfetch("https://api.example.invalid/orders")\n')
        self.write(target, "selected document")
        self.write("client/save.ts", "export const save = true")
        for git in (False, True):
            if git:
                self.git("init", "-q")
                self.git("add", route, target)
            for selected in ([route], [route, target, "client/save.ts"], [route]):
                scopes = [*selected, route]
                data = scan(self.root, scopes, "", 200, 4000)
                summary = scan(self.root, scopes, "", 12, 4000, summary=True)
                guide = {"sources": [{"id": "pc", "files": selected}]}
                model = atlas.Atlas(self.root, {"pc": "."}, guide)
                expected = "../other/avoid-me.md" if target in selected else atlas_sources.OUTSIDE
                entries = [c["entry"] for c in data["candidates"]]
                self.assertEqual(entries[0], expected)
                self.assertEqual(summary["candidates"][0]["entry"], expected)
                self.assertEqual(entries[1], "./save.ts" if target in selected else atlas_sources.OUTSIDE)
                self.assertEqual(entries[2:], ["/orders/submit", "https://api.example.invalid/orders"])
                self.assertEqual([lead["value"] for lead in model.data["leads"]], entries)
                self.assertEqual(data["matchedCandidates"], 4)
                self.assertEqual(summary["countsByKind"], data["countsByKind"])
                filtered = scan(self.root, scopes, "avoid-me", 200, 4000)
                self.assertEqual(filtered["matchedCandidates"], int(target in selected))
                if target not in selected:
                    self.assertNotIn("avoid-me", json.dumps([data, summary, model.data]))

    def test_nested_json_sources_follow_each_selected_checkout_in_inventory_and_map(self):
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import atlas
            import atlas_sources
            import feature_scan
        route = "list/routes.json"
        code = "pc/private.ts"
        self.write(route, '[{"source":"pc/private.ts","path":"/private-order",'
                          '"records":[{"menuCode":"private-menu"}]},\n{"path":"/public"}]')
        raw = (self.root / route).read_text(encoding="utf-8")
        self.assertEqual(next(feature_scan.matches(Path(route), raw)), ("outside", 1, atlas_sources.OUTSIDE))
        target = self.write(code, "// 可查")
        ignore = self.write("pc/.gitignore", "")
        subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, "init", "-q", str(target.parent)], check=True)
        for scopes, excluded in (([route], False), (["."], False), ([route, code], True),
                                 (["."], True), ([route, "pc"], False), ([route], False)):
            ignore.write_text("private.ts\n" if excluded else "", encoding="utf-8")
            selected = scopes != [route] and not excluded
            with patch.object(feature_scan, "read_candidate", wraps=feature_scan.read_candidate) as reads:
                report = feature_scan.scan(self.root, scopes, "", 40, 30)
                summary = feature_scan.scan(self.root, scopes, "", 40, 30, summary=True)
                filtered = feature_scan.scan(self.root, scopes, "private-order", 40, 30)
            self.assertEqual(selected, code in str(reads.call_args_list))
            guide = {} if scopes == ["."] else {"sources": [{"id": "all", "files": [route, *([code] if selected else [])]}]}
            model = atlas.Atlas(self.root, {"all": "."}, guide)
            values = [lead["value"] for lead in model.data["leads"]]
            self.assertEqual([c["entry"] for c in report["candidates"]], values)
            self.assertEqual(values[-1], "/public")
            self.assertEqual(report["candidates"][-1]["line"], 2)
            self.assertEqual(filtered["matchedCandidates"], int(selected))
            shown = json.dumps([report, summary, model.data])
            if selected:
                self.assertEqual(values[:2], ["/private-order", "private-menu"])
            else:
                self.assertEqual(values[:2], [atlas_sources.OUTSIDE] * 2)
                for token in ("private.ts", "/private-order", "private-menu"):
                    self.assertNotIn(token, shown)

    def test_json_project_paths_do_not_use_a_same_named_source_alias(self):
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import atlas
            import feature_scan
        self.write("routes.json", '[{"source":"pc/private.ts","path":"/private-order"},\n'
                   '{"source":{"source":"pc/private.ts#L1"},"menuCode":"restricted"},\n'
                   '{"source":"./pc/private.ts:1","path":"/pinned"},\n{"path":"/public"}]')
        for directory in ("pc", "mobile"):
            self.write(directory + "/private.ts", "// 同名")
        for bindings in ({"pc": "mobile"}, {"pc": "mobile", "desktop": "pc"},
                         {"desktop": "pc"}, {"pc": "mobile"}):
            scopes = ["routes.json", *bindings.values()]
            allowed = "pc" in scopes
            model = atlas.Atlas(self.root, {"index": "routes.json", **bindings}, {})
            expected = ["/private-order", "restricted", "/pinned"] if allowed else [atlas.OUTSIDE] * 3
            expected.append("/public")
            self.assertEqual([lead["value"] for lead in model.data["leads"]], expected)
            for summary in (False, True):
                report = feature_scan.scan(self.root, scopes, "", 20, 30, summary=summary)
                filtered = feature_scan.scan(self.root, scopes, "private-order", 20, 30, summary=summary)
                self.assertEqual(filtered["matchedCandidates"], int(allowed))
                entries = [item["entry"] for item in report["candidates"]]
                self.assertEqual(entries, expected[:2] if summary and allowed else
                                 [atlas.OUTSIDE, "/public"] if summary else expected)
                if not allowed:
                    for token in ("/private-order", "restricted", "/pinned"):
                        self.assertNotIn(token, json.dumps([report, model.data]))

    def test_shared_git_ignore_rules_for_direct_files_and_directories(self):
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import atlas
            import atlas_sources
            import workflow_conflicts
        self.git("init", "-q")
        route = "client/routes.ts"
        self.write(route, 'fetch("/before")')
        self.write(".gitattributes", "*.ts filter=probe\n")
        self.write("client/.gitignore", "local.ts\n")
        self.git("add", route, ".gitattributes", "client/.gitignore")
        # The fixture commit must not leave a background maintenance.lock
        # that can disappear between the two full read-only snapshots.
        self.git("-c", "maintenance.auto=false", "commit", "-qm", "base")
        self.write(route, 'fetch("/public")\nfetch("private.ts")')
        self.write(".git/info/exclude", "info.ts\n")
        hidden = ["private.ts", "local.ts", "info.ts"]
        for name in hidden:
            self.write("client/" + name, 'fetch("/unselected")')
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        cfg = Path(home.name) / ".gitconfig"
        omit = Path(home.name) / "excluded"
        omit.write_text("private.ts\nroutes.ts\n", encoding="utf-8")
        cfg.write_text('[core]\n excludesFile = ~/excluded\n fsmonitor = touch monitor-ran\n'
                       '[filter "probe"]\n clean = touch filter-ran && cat\n', encoding="utf-8")
        def snapshot():
            return {p: (p.read_bytes(), p.stat().st_mtime_ns) for root in (self.root, Path(home.name))
                    for p in root.rglob("*") if p.is_file()}
        with patch.dict(os.environ, {"HOME": home.name, "XDG_CONFIG_HOME": home.name, "GIT_CONFIG_NOSYSTEM": "1"}):
            os.environ.pop("GIT_CONFIG_GLOBAL", None)
            before = snapshot()
            with patch.object(workflow_conflicts, "read_candidate", wraps=workflow_conflicts.read_candidate) as scanned, \
                    patch.object(atlas_sources, "readable", wraps=atlas_sources.readable) as opened:
                report, calls = self.traced_scan("client")
                self.assertEqual(report["scannedFiles"], 1)
                self.assertEqual([c["entry"] for c in report["candidates"]], ["/public", atlas_sources.OUTSIDE])
                self.assertFalse(any("status" in c for c in calls))
                self.assertIsNone(report["repositories"]["."]["dirty"])
                for name in hidden:
                    direct, _ = self.traced_scan("client/" + name)
                    self.assertEqual(direct["scannedFiles"], 0)
                    self.assertNotIn(name, json.dumps(direct))
                    self.assertFalse(atlas.Atlas(self.root, {"pc": "client/" + name}, {}).selected.files)
                for guide in ({}, {"sources": [{"id": "pc", "files": ["routes.ts", *hidden, "routes.ts"]}]}):
                    model = atlas.Atlas(self.root, {"pc": "client"}, guide)
                    self.assertEqual(list(model.selected.files), ["pc/routes.ts"])
                    self.assertNotIn("unselected", model.body.decode())
                    for name in hidden:
                        self.assertNotIn(name, model.body.decode() + json.dumps(report))
                        self.assertNotIn(name, str(scanned.call_args_list) + str(opened.call_args_list))
            self.assertEqual(before, snapshot())
            omit.write_text("", encoding="utf-8")
            model = atlas.Atlas(self.root, {"pc": "client/private.ts"}, {})
            self.assertEqual(self.scan("--scope", "client/private.ts")["scannedFiles"], 1)
            self.assertIn("/unselected", model.body.decode())
            omit.write_text("private.ts\n", encoding="utf-8")
            with patch.object(atlas_sources, "readable", wraps=atlas_sources.readable) as opened:
                with self.assertRaises(atlas_sources.ReaderError):
                    model.selected.verify()
                opened.assert_not_called()

    def test_conflict_tree_queries_stay_inside_the_selected_subdirectory(self):
        self.git("init", "-q")
        self.write("client/private/secret.ts", 'router.get("/outside");')
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.git("checkout", "-qb", "file")
        self.write("client/src/catalog", "old file")
        self.git("add", ".")
        self.git("commit", "-qm", "file")
        self.git("checkout", "-qb", "directory", "HEAD~")
        self.write("client/src/catalog/routes.ts", 'router.get("/inside");')
        self.git("add", ".")
        self.git("commit", "-qm", "directory")
        self.git("merge", "file", expect=1)
        for scope in ("client/src", "client/src/catalog", "client/src/catalog/routes.ts"):
            report, calls = self.traced_scan(scope)
            self.assertTrue(any("ls-tree" in call for call in calls))
            self.assertTrue(report["incomplete"])
            self.assertEqual(report["candidates"][0]["entry"], "/inside")
            self.assertNotIn("secret.ts", json.dumps(report))
            for call in calls:
                output = subprocess.check_output(call)
                self.assertNotIn(b"private/", output)
                if scope != "client/src":
                    self.assertNotIn(b"catalog~", output)
            if scope == "client/src":
                self.assertTrue(report["warnings"][0]["fileDirectoryConflicts"])
            else:
                self.assertNotIn("catalog~", json.dumps(report))
                self.assertEqual(report["warnings"][0]["uncertainAttributions"],
                                 [{"scope": scope, "reason": "scope-boundary"}])

    def test_worktree_evidence_across_repos_and_scopes(self):
        ui = self.write("ui/src/router.ts", 'const path = "old";\n')
        self.write("api/Handler.java", '@PostMapping("/submit")\npublic class SubmitJobHandler {}\n')
        for repo in ("ui", "api"):
            cwd = self.root / repo
            subprocess.run(["git", "init", "-q"], cwd=cwd, check=True)
            subprocess.run(["git", "add", "."], cwd=cwd, check=True)
            subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.org",
                            "-c", "commit.gpgSign=false", "commit", "-qm", "fixture"], cwd=cwd, check=True)
        ui.write_text('const route = {path: "/orders", resCode: "store"};\n'
                      'const reply = await request(\n  "/submit", {token: "do-not-print"});\n', encoding="utf-8")
        self.write("ui/node_modules/pkg/router.ts", 'const path = "/unrelated";')
        self.write("ui/src/router.test.ts", 'const path = "/example";')
        self.write("ui/.codegraph/codegraph.db", "fixture for existence only")
        (self.root / "api/.codegraph").mkdir()
        result = self.scan("--scope", "ui", "--scope", "ui/src", "--scope", "api")
        self.assertEqual(result["scannedFiles"], 2)
        self.assertEqual(result["countsByKind"], {"api-call": 1, "background": 1, "http": 1, "menu": 1, "route": 1})
        self.assertTrue(result["repositories"]["ui"]["dirty"])
        self.assertFalse(result["repositories"]["api"]["dirty"])
        for repo in ("ui", "api"):
            self.assertEqual(len(result["repositories"][repo]["head"]), 40)
        client = next(item for item in result["candidates"] if item["kind"] == "api-call")
        self.assertEqual((client["path"], client["line"], client["repository"]), ("ui/src/router.ts", 3, "ui"))
        self.assertEqual(len(client["utf8TextSha256"]), 64)
        self.assertNotIn("do-not-print", json.dumps(result))
        index = result["repositories"]["ui"]["codegraph"]
        self.assertEqual(index["indexHint"], "database-present")
        self.assertEqual(index["projectPath"], str((self.root / "ui").resolve()))
        self.assertEqual(index["queries"], ["src/router.ts"])
        self.assertEqual(result["repositories"]["api"]["codegraph"]["indexHint"], "directory-only")
        summary = self.scan("--scope", "ui", "--scope", "api", "--summary", "--limit", "2")
        self.assertEqual({c["repository"] for c in summary["candidates"]}, {"ui", "api"})
        self.assertEqual(summary["repositories"]["ui"]["countsByKind"], {"api-call": 1, "menu": 1, "route": 1})
        self.assertEqual(summary["omittedCandidates"], 3)
        self.assertEqual(summary["repositories"]["ui"]["codegraph"], index)
        self.assertNotIn("utf8TextSha256", summary["candidates"][0])

    def test_filters_and_budget_show_omissions(self):
        for i in range(3):
            self.write(f"routes/{i}.ts", 'const a = { path: "/withdraw" }, b = { path: "/other" };')
        report = self.scan("--match", "WITHDRAW", "--limit", "1", "--max-files", "2")
        self.assertEqual(len(report["candidates"]), 1)
        self.assertEqual(report["omittedCandidates"], 1)
        self.assertEqual(report["matchedCandidates"], 2)
        self.assertTrue(report["fileBudgetReached"])
        self.assertIsNone(report["repositories"]["."]["dirty"])
        self.assertEqual(report["repositories"]["."]["codegraph"]["indexHint"], "absent")
        self.assertFalse(self.scan("--scope", "routes/0.ts")["incomplete"])

    def test_clean_worktrees_at_same_head_skip_ignored_local_routes(self):
        self.write("original/src/router.ts", 'const path = "/real";')
        self.write("original/.gitignore", "local-routes/\n")
        original = self.root / "original"
        def git(*args):
            subprocess.run(["git", "-C", str(original), "-c", "user.name=Test", "-c",
                            "user.email=test@example.org", "-c", "commit.gpgSign=false", *args],
                           check=True, capture_output=True)
        git("init", "-q")
        git("add", ".")
        # A tracked file stays in scope even inside an ignored directory.
        self.write("original/local-routes/tracked.ts", 'const path = "/tracked";')
        git("add", "-f", "local-routes/tracked.ts")
        git("commit", "-qm", "fixture")
        git("worktree", "add", "--detach", str(self.root / "second"), "HEAD")
        self.write("original/local-routes/local-only.ts", 'const path = "/local-only";')
        for flags in ((), ("--summary",)):
            data = self.scan("--scope", "original", "--scope", "second", *flags)
            a, b = (data["repositories"][key] for key in ("original", "second"))
            self.assertEqual(a["head"], b["head"])
            self.assertIs(a["dirty"], False)
            self.assertIs(b["dirty"], False)
            self.assertEqual(a["countsByKind"], b["countsByKind"])
            self.assertEqual(a["scannedBySource"], {"tracked": 2})
            self.assertEqual((a["excludedByGit"], b["excludedByGit"]), (1, 0))
            self.assertNotIn("/local-only", [c["entry"] for c in data["candidates"]])
        direct = self.scan("--scope", "original/local-routes/local-only.ts")
        self.assertEqual((direct["scannedFiles"], direct["matchedCandidates"]), (0, 0))
        limited = self.scan("--scope", "original/local-routes", "--max-files", "1")
        self.assertTrue(limited["fileBudgetReached"])
        self.assertTrue(limited["incomplete"])
        self.write("original/src/new-router.ts", 'const path = "/in-progress";')
        local = self.scan("--scope", "original/src/new-router.ts", "--summary")
        self.assertEqual(local["candidates"][0]["sourceState"], "untracked")
        self.assertTrue(local["repositories"]["original"]["dirty"])

    def test_project_boundary_and_input_errors(self):
        self.assertNotEqual(self.run_scan("--scope", "../escape").returncode, 0)
        self.assertNotEqual(self.run_scan("--scope", "missing").returncode, 0)
        self.assertNotEqual(self.run_scan("--max-files", "0").returncode, 0)
        self.write("real/router.ts", 'const path = "/actual";')
        link = self.root / "redirect"
        try:
            os.symlink(self.root / "real", link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlinks unavailable")
        self.assertNotEqual(self.run_scan("--scope", "redirect/router.ts").returncode, 0)
        self.assertEqual(self.scan()["scannedFiles"], 1)

    def test_disk_spelling_and_canonical_git_name(self):
        tracked = self.write("routes/Order.ts", 'const route = {path: "/orders"};')
        accented = self.write("routes/café.ts", 'const route = {path: "/cafe"};')
        def git(*args):
            return subprocess.check_output(["git", "-C", str(self.root), "-c", "user.name=Test",
                                            "-c", "user.email=test@example.org", "-c", "commit.gpgSign=false",
                                            *args], stderr=subprocess.DEVNULL)
        git("init", "-q")
        git("add", ".")
        git("commit", "-qm", "original files")
        lower = tracked.with_name("order.ts")
        decomposed = accented.with_name(unicodedata.normalize("NFD", accented.name))
        tracked_before = {os.fsdecode(name) for name in git("ls-files", "-z").split(b"\0") if name}
        if lower.exists():
            tracked.rename(lower)
            self.assertEqual(git("status", "--porcelain"), b"")
        else:
            lower.write_text('const route = {path: "/another"};', encoding="utf-8")
        if not decomposed.exists():
            decomposed.write_text('const route = {path: "/other-cafe"};', encoding="utf-8")
        for path, flags in [(lower, []), (decomposed, ["--summary"])]:
            relative = path.relative_to(self.root).as_posix()
            data = self.scan("--scope", relative, *flags)
            self.assertFalse(data["incomplete"])
            self.assertEqual(len(data["candidates"]), 1)
            entry = data["candidates"][0]
            self.assertEqual(entry["path"], relative)
            if path.samefile(tracked if path == lower else accented):
                self.assertEqual(entry["sourceState"], "tracked")
                self.assertIn(entry.get("gitPath", relative), tracked_before)
            else:
                self.assertEqual(entry["sourceState"], "untracked")
                self.assertNotIn("gitPath", entry)

    def test_chinese_summary_with_legacy_output_encoding(self):
        self.write("routes/陈列.ts", 'const path = "/审核";')
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--project", str(self.root), "--summary"],
                                env={**os.environ, "PYTHONIOENCODING": "cp1252:strict"}, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["candidates"][0]["entry"], "/审核")

    def test_two_different_git_blobs_cannot_share_one_worktree_source(self):
        def git(*args, data=None):
            return subprocess.check_output(["git", "-C", str(self.root), "-c", "user.name=Test",
                                            "-c", "user.email=test@example.org", "-c", "commit.gpgSign=false",
                                            *args], input=data, stderr=subprocess.DEVNULL).strip()
        git("init", "-q")
        git("config", "core.precomposeunicode", "false")
        pairs = [("Order.ts", "order.ts"), ("café.ts", "cafe\u0301.ts")]
        rows = []
        for pair in pairs:
            for name, endpoint in zip(pair, ("/first", "/second")):
                content = f'router.get("{endpoint}");'.encode()
                blob = git("hash-object", "-w", "--stdin", data=content)
                rows.append(b"100644 blob " + blob + b"\t" + name.encode())
                # A folding filesystem can materialize only the first file of each pair.
                if not (self.root / name).exists():
                    (self.root / name).write_bytes(content)
        tree = git("mktree", "-z", data=b"\0".join(rows) + b"\0").decode()
        commit = git("commit-tree", tree, "-m", "two distinct spellings").decode()
        git("update-ref", "HEAD", commit)
        git("read-tree", "HEAD")
        self.assertEqual({os.fsdecode(p) for p in git("ls-files", "-z").split(b"\0") if p},
                         {name for pair in pairs for name in pair})
        for first, second in pairs:
            self.assertNotEqual(git("show", "HEAD:" + first), git("show", "HEAD:" + second))
            folding = (self.root / first).samefile(self.root / second)
            for name, expected in ((first, "/first"), (second, "/second")):
                for flags in ((), ("--summary",)):
                    data = self.scan("--scope", name, *flags)
                    if folding:
                        self.assertTrue(data["incomplete"])
                        self.assertEqual(data["candidates"], [])
                        self.assertEqual(set(data["warnings"][0]["gitPaths"]), {first, second})
                        self.assertEqual(data["repositories"]["."]["excludedByGit"], 0)
                    else:
                        self.assertFalse(data["incomplete"])
                        self.assertEqual(data["candidates"][0]["entry"], expected)
                        self.assertNotIn("gitPath", data["candidates"][0])

    def test_unmerged_batches_preserve_exact_paths_and_fail_closed(self):
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            check = runpy.run_path(str(SCRIPT))["unmerged_paths"]
        module = check.__globals__
        top = self.root / "中文 仓库"
        names = [
            "业务 目录/" + "审批流程" * 20 + f"/入口[草稿]😀-{i:03}.ts"
            for i in range(500)
        ]

        for folding in (False, True):
            with self.subTest(folding=folding):
                calls = []
                fail_last = False
                prefix = ":(icase,literal)" if folding else ""

                def rows(directory, *args):
                    self.assertEqual(directory, top)
                    command = module["git_command"](directory, *args)
                    line = subprocess.list2cmdline(command)
                    self.assertLessEqual(len(line.encode("utf-16-le")) // 2 + 1, 32767)
                    split = args.index("--")
                    self.assertEqual(args[split - 2:split], ("ls-files", "-zu"))
                    self.assertEqual("--literal-pathspecs" in args, not folding)
                    batch = list(args[split + 1:])
                    self.assertTrue(batch)
                    calls.append(batch)
                    for name in (names[0], names[-1]):
                        if prefix + name in batch:
                            yield b"100644 " + b"1" * 40 + b" 2\t" + os.fsencode(name)
                    if prefix + names[-1] in batch:
                        if fail_last:
                            raise OSError("Git 文件清单读取不完整")
                        yield b"100644 " + b"2" * 40 + b" 3\t" + os.fsencode(
                            names[-1].replace(".ts", ".TS")
                        )

                with patch.object(sys, "platform", "win32"), patch.dict(
                    module, {
                        "folding_index": lambda directory: folding,
                        "index_rows": rows,
                        "same_entry": lambda actual, indexed: False,
                    }
                ):
                    self.assertEqual(check(top, names), {names[0], names[-1]})
                    self.assertGreater(len(calls), 1)
                    self.assertLess(len(calls), 10)
                    self.assertEqual(
                        [spec for batch in calls for spec in batch],
                        [prefix + name for name in names],
                    )
                    self.assertIn(prefix + names[-1], calls[-1])

                    calls.clear()
                    fail_last = True
                    with self.assertRaisesRegex(OSError, "读取不完整"):
                        check(top, names)
                    self.assertGreater(len(calls), 1)
                    self.assertIn(prefix + names[-1], calls[-1])

    def test_unmerged_short_special_and_oversized_paths(self):
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            check = runpy.run_path(str(SCRIPT))["unmerged_paths"]
        module = check.__globals__
        names = [f"src/{i:03}.ts" for i in range(496)]
        names.extend(["中文 空格.ts", "[draft].ts", "-入口.ts", "😀.ts"])
        calls = []

        def rows(directory, *args):
            calls.append(list(args[args.index("--") + 1:]))
            return iter(())

        with patch.object(sys, "platform", "win32"), patch.dict(
            module, {
                "folding_index": lambda directory: False,
                "index_rows": rows,
            }
        ):
            self.assertEqual(check(self.root, []), set())
            self.assertEqual(calls, [])
            self.assertEqual(check(self.root, names), set())
            self.assertEqual(calls, [names])
            calls.clear()
            with self.assertRaisesRegex(OSError, "单个路径"):
                check(self.root, ["😀" * 17000 + ".ts"])
            self.assertEqual(calls, [])

    def test_unmerged_files_are_gaps_only_in_the_requested_scope(self):
        def git(*args, expect=0):
            p = subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Test",
                                "-c", "user.email=test@example.org", "-c", "commit.gpgSign=false",
                                "-c", "merge.renames=true", *args], capture_output=True)
            self.assertEqual(p.returncode, expect, p.stderr)
            return p.stdout
        git("init", "-q")
        conflicted = self.write("src/routes.ts", 'router.get("/base");\n')
        healthy = self.write("other/routes.ts", 'router.get("/healthy");\n')
        self.write("src/old.ts", 'const old = () => fetch("/original-endpoint");\n')
        git("add", ".")
        git("commit", "-qm", "base")
        git("checkout", "-qb", "theirs")
        conflicted.write_text('router.get("/theirs");\n', encoding="utf-8")
        moved = self.root / "renamed/routes.ts"
        moved.parent.mkdir()
        git("mv", "src/old.ts", "renamed/routes.ts")
        git("commit", "-qam", "rename on theirs")
        git("checkout", "-qb", "ours", "HEAD~")
        git("rm", "-q", "src/old.ts")
        conflicted.write_text('router.get("/ours");\n', encoding="utf-8")
        git("commit", "-qam", "delete on ours")
        git("merge", "theirs", expect=1)
        self.assertIn(b"M src/routes.ts\0", git("ls-files", "-tz", "--cached"))
        self.assertIn(b"M renamed/routes.ts\0", git("ls-files", "-tz", "--cached"))
        moved.unlink()
        moved.parent.rmdir()
        for flags in ((), ("--summary",)):
            report = self.scan(*flags)
            self.assertTrue(report["incomplete"])
            self.assertEqual(report["repositories"]["."]["unmergedGitPaths"], 2)
            self.assertEqual(set(report["warnings"][0]["gitPaths"]), {"src/routes.ts", "renamed/routes.ts"})
            self.assertEqual([c["entry"] for c in report["candidates"]], ["/healthy"])
            for missing in ("renamed/routes.ts", "renamed"):
                gap = self.scan("--scope", missing, *flags)
                self.assertTrue(gap["incomplete"])
                self.assertEqual(gap["warnings"][0]["gitPaths"], ["renamed/routes.ts"])
                self.assertEqual(gap["scannedFiles"], 0)
            self.assertFalse(self.scan("--scope", healthy.relative_to(self.root).as_posix(), *flags)["incomplete"])
        conflicted.write_text('router.get("/chosen");\n', encoding="utf-8")
        self.assertEqual(self.scan("--scope", "src")["candidates"], [])
        git("add", "src/routes.ts")
        resolved = self.scan("--scope", "src")
        self.assertFalse(resolved["incomplete"])
        self.assertEqual(resolved["candidates"][0]["entry"], "/chosen")
        git("add", "-u", "--", "renamed/routes.ts")
        self.assertFalse(self.scan()["incomplete"])

    def test_file_directory_merge_tracks_the_relocated_index_source_in_both_directions(self):
        def git(*args, expect=0):
            p = subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Test",
                                "-c", "user.email=test@example.org", "-c", "commit.gpgSign=false",
                                *args], capture_output=True)
            self.assertEqual(p.returncode, expect, p.stderr)
            return p.stdout
        git("init", "-q")
        self.write("other/routes.ts", 'router.get("/unaffected");\n')
        ordinary = self.write("src/legacy.ts~label", "base\n")
        self.write("src/legacy.ts/entry.ts", 'router.get("/legacy");\n')
        git("add", ".")
        git("commit", "-qm", "base")
        git("checkout", "-qb", "side-file")
        self.write("src/routes~draft.ts", 'router.get("/file-side");\n')
        ordinary.write_text("file branch\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "file")
        git("checkout", "-qb", "side-dir", "HEAD~")
        self.write("src/routes~draft.ts/entry.ts", 'router.get("/directory-side");\n')
        ordinary.write_text("directory branch\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "directory")
        for head, other in (("side-file", "side-dir"), ("side-dir", "side-file")):
            git("checkout", "-q", head)
            git("merge", other, expect=1)
            raw = next(os.fsdecode(row[2:]) for row in git("ls-files", "-tz").split(b"\0")
                       if row.startswith(b"M src/routes~draft.ts~"))
            for scope in (".", "src", "src/routes~draft.ts", "src/routes~draft.ts/entry.ts", raw):
                report = self.scan("--scope", scope, "--summary")
                self.assertTrue(report["incomplete"], scope)
                warning = report["warnings"][0]
                if scope in (".", "src"):
                    self.assertEqual(warning["fileDirectoryConflicts"],
                                     [{"gitPath": raw, "possibleDirectory": "src/routes~draft.ts"}])
                elif scope == raw:
                    self.assertEqual(warning["gitPaths"], [raw])
                    self.assertEqual(warning["uncertainAttributions"][0]["reason"], "scope-boundary")
                    self.assertNotIn("fileDirectoryConflicts", warning)
                else:
                    self.assertNotIn(raw, json.dumps(report))
                    self.assertEqual(warning["uncertainAttributions"], [{"scope": scope, "reason": "scope-boundary"}])
                self.assertNotIn("/file-side", [row["entry"] for row in report["candidates"]])
                if scope == "src/routes~draft.ts":
                    self.assertEqual(report["candidates"][0]["entry"], "/directory-side")
            for scope in ("other", "src/legacy.ts"):
                self.assertFalse(self.scan("--scope", scope)["incomplete"])
            if head == "side-file":
                git("merge", "--abort")
        (self.root / "src/routes~draft.ts/entry.ts").unlink()
        (self.root / "src/routes~draft.ts").rmdir()
        self.assertTrue(self.scan("--scope", "src/routes~draft.ts")["incomplete"])

    def test_rebase_uses_the_file_blob_and_tree_even_with_a_tilde_in_the_commit_title(self):
        def git(*args, expect=0):
            p = subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Test",
                                "-c", "user.email=test@example.org", "-c", "commit.gpgSign=false", *args],
                               capture_output=True)
            self.assertEqual(p.returncode, expect, p.stderr)
            return p.stdout
        git("init", "-q")
        ordinary = self.write("src/routes.ts~draft", "original\n")
        self.write("src/routes.ts/healthy.ts", 'router.get("/healthy");\n')
        git("add", ".")
        git("commit", "-qm", "base")
        git("checkout", "-qb", "file-side")
        self.write("src/catalog", "extensionless file\n")
        ordinary.write_text("modified\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "update~business~case")
        git("checkout", "-qb", "directory-side", "HEAD~")
        entry = self.write("src/catalog/routes.ts", 'router.get("/catalog");\n')
        git("rm", "src/routes.ts~draft")
        git("add", ".")
        git("commit", "-qm", "directory")
        git("checkout", "-q", "file-side")
        git("rebase", "directory-side", expect=1)
        raw = next(os.fsdecode(row[2:]) for row in git("ls-files", "-tz").split(b"\0")
                   if row.startswith(b"M src/catalog"))
        self.assertIn("~business~case", raw)
        self.assertFalse(self.scan("--scope", "src/routes.ts", "--summary")["incomplete"])
        self.assertNotIn("fileDirectoryConflicts", self.scan("--scope", "src/routes.ts~draft")["warnings"][0])
        for missing in (False, True):
            if missing:
                entry.unlink()
                entry.parent.rmdir()
            for scope in ("src", "src/catalog", "src/catalog/routes.ts", raw):
                data = self.scan("--scope", scope, "--summary")
                self.assertTrue(data["incomplete"])
                warning = data["warnings"][0]
                if scope == "src":
                    self.assertEqual(warning["fileDirectoryConflicts"],
                                     [{"gitPath": raw, "possibleDirectory": "src/catalog"}])
                elif scope == raw:
                    self.assertEqual(warning["gitPaths"], [raw])
                    self.assertEqual(warning["uncertainAttributions"][0]["reason"], "scope-boundary")
                else:
                    self.assertNotIn(raw, json.dumps(data))
                    detail = warning["uncertainAttributions"][0]
                    self.assertEqual((detail["scope"], detail["reason"]), (scope, "scope-boundary"))
                    if missing:
                        self.assertEqual(detail["unverifiedMissingScopes"], [scope])

    def test_stash_without_a_side_ref_reports_local_uncertainty_and_the_index_path(self):
        self.git("init", "-q")
        self.write("src/base.ts", 'router.get("/base");')
        self.write("other/entry.ts", 'router.get("/other");')
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.write("src/catalog", "stashed file\n")
        self.git("add", "src/catalog")
        self.git("stash", "push", "-qm", "save file")
        self.write("src/catalog/routes.ts", 'router.get("/current");')
        self.git("add", ".")
        self.git("commit", "-qm", "directory")
        self.git("stash", "apply", expect=1)
        raw = next(os.fsdecode(row[2:]) for row in self.git("ls-files", "-tz").split(b"\0")
                   if row.startswith(b"M src/catalog"))
        for scope in ("src", "src/catalog/routes.ts", "src/base.ts", "other", raw):
            report = self.scan("--scope", scope, "--summary")
            self.assertTrue(report["incomplete"])
            warning = report["warnings"][0]
            self.assertNotIn("fileDirectoryConflicts", warning)
            if scope == "src":
                self.assertEqual(warning["gitPaths"], [raw])
                self.assertEqual(warning["uncertainAttributions"],
                                 [{"gitPath": raw, "scope": "src", "reason": "unavailable-side",
                                   "possibleDirectories": ["src/catalog"], "possibleDirectoryCount": 1}])
            elif scope == raw:
                self.assertEqual(warning["gitPaths"], [raw])
                self.assertEqual(warning["uncertainAttributions"][0]["possibleDirectories"], [])
            else:
                self.assertNotIn(raw, json.dumps(report))
                self.assertEqual(warning["uncertainAttributions"], [{"scope": scope, "reason": "unavailable-side"}])
                self.assertEqual(report["repositories"]["."]["unmergedGitPaths"], 0)
        missing_scope = self.scan("--scope", "src/absent", "--summary")
        self.assertTrue(missing_scope["incomplete"])
        self.assertEqual(missing_scope["warnings"][0]["uncertainAttributions"][0]["unverifiedMissingScopes"],
                         ["src/absent"])

    def test_same_blob_conflicts_use_complete_preserved_names_and_report_remaining_ambiguity(self):
        names = ("cart", "cartItems", "cart~rev")
        self.git("init", "-q")
        self.git("commit", "--allow-empty", "-qm", "base")
        self.git("checkout", "-qb", "files")
        for name in names:
            self.write("src/" + name, "same blob\n")
        self.git("add", ".")
        self.git("commit", "-qm", "files")
        self.git("checkout", "-qb", "dirs", "HEAD~")
        for name in names:
            self.write("src/" + name + "/routes.ts", 'router.get("/current");')
        self.git("add", ".")
        self.git("commit", "-qm", "directories")
        self.git("checkout", "-q", "files")
        self.git("merge", "dirs", expect=1)
        whole = self.scan("--scope", "src")["warnings"][0]
        self.assertEqual(set(whole["gitPaths"]), {"src/" + name + "~HEAD" for name in names})
        self.assertIn({"gitPath": "src/cartItems~HEAD", "possibleDirectory": "src/cartItems"},
                      whole["fileDirectoryConflicts"])
        self.assertEqual(whole["uncertainAttributions"],
                         [{"gitPath": "src/cart~rev~HEAD", "scope": "src", "reason": "duplicate-blob",
                           "possibleDirectories": ["src/cart", "src/cart~rev"], "possibleDirectoryCount": 2}])
        for name in names:
            scope = "src/" + name
            narrow = self.scan("--scope", scope, "--summary")
            self.assertTrue(narrow["incomplete"])
            self.assertNotIn("~HEAD", json.dumps(narrow))
            self.assertEqual(narrow["warnings"][0]["uncertainAttributions"],
                             [{"scope": scope, "reason": "scope-boundary"}])


def load_tests(loader, tests, pattern):
    from suite_workers import isolated
    return isolated(tests, __name__, first=(
        FeatureScanTest.test_file_directory_merge_tracks_the_relocated_index_source_in_both_directions,
        FeatureScanTest.test_rebase_uses_the_file_blob_and_tree_even_with_a_tilde_in_the_commit_title,
        FeatureScanTest.test_unmerged_files_are_gaps_only_in_the_requested_scope,
    ))


if __name__ == "__main__":
    unittest.main()
