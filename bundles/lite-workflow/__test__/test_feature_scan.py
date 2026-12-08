from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unicodedata
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/requirement-flow/scripts/feature_scan.py"


class FeatureScanTest(unittest.TestCase):
    def setUp(self):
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
            for scope in (".", "src/routes~draft.ts", "src/routes~draft.ts/entry.ts", raw):
                report = self.scan("--scope", scope, "--summary")
                self.assertTrue(report["incomplete"], scope)
                self.assertEqual(report["warnings"][0]["fileDirectoryConflicts"],
                                 [{"gitPath": raw, "possibleDirectory": "src/routes~draft.ts"}])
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
            for scope in ("src/catalog", "src/catalog/routes.ts", raw):
                data = self.scan("--scope", scope, "--summary")
                self.assertTrue(data["incomplete"])
                self.assertEqual(data["warnings"][0]["fileDirectoryConflicts"],
                                 [{"gitPath": raw, "possibleDirectory": "src/catalog"}])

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
        for scope in ("src", "src/catalog/routes.ts", "src/base.ts", raw):
            report = self.scan("--scope", scope, "--summary")
            self.assertTrue(report["incomplete"])
            warning = report["warnings"][0]
            self.assertEqual(warning["gitPaths"], [raw])
            self.assertNotIn("fileDirectoryConflicts", warning)
            self.assertEqual(warning["uncertainAttributions"],
                             [{"gitPath": raw, "scope": "src", "reason": "unavailable-side",
                               "possibleDirectories": ["src/catalog"], "possibleDirectoryCount": 1}])
        self.assertFalse(self.scan("--scope", "other")["incomplete"])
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
        clean_name = self.scan("--scope", "src/cartItems")["warnings"][0]
        self.assertEqual(clean_name["gitPaths"], ["src/cartItems~HEAD"])
        self.assertEqual(clean_name["fileDirectoryConflicts"],
                         [{"gitPath": "src/cartItems~HEAD", "possibleDirectory": "src/cartItems"}])
        self.assertNotIn("uncertainAttributions", clean_name)
        ambiguous = self.scan("--scope", "src/cart~rev", "--summary")["warnings"][0]
        self.assertEqual(ambiguous["uncertainAttributions"],
                         [{"gitPath": "src/cart~rev~HEAD", "scope": "src", "reason": "duplicate-blob",
                           "possibleDirectories": ["src/cart", "src/cart~rev"], "possibleDirectoryCount": 2}])


if __name__ == "__main__":
    unittest.main()
