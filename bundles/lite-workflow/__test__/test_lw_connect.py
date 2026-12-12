"""D5-01..06. Only temporary work roots. Native reads and simulated decisions stay separate."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from runpy import run_path
import shutil
import stat
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/lite-workflow/scripts/connect.py"
MODULE = run_path(str(SCRIPT))
connect = MODULE["connect"]
GLOBALS = connect.__globals__
VERSION = "0.177.3"


class ConnectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.a, self.b, self.c = [self.work / name for name in ("项目 A", "B", "C")]
        self.home = self.work / "home"
        self.user = self.home / ".codex/config.toml"
        self.user.parent.mkdir(parents=True)
        for target in (self.a, self.b, self.c):
            (target / ".git").mkdir(parents=True)
        self.path = self.a / ".codex/config.toml"
        self.trust = {str(self.a): {"trust_level": "trusted"}, str(self.b): {"trust_level": "trusted"}}
        self.user.write_text(f'[projects."{self.a.as_posix()}"]\ntrust_level = "trusted"\n', encoding="utf-8")
        self.approved = set()
        self.depth = None
        self.features = {}
        self.agent_enabled = True
        self.work_version = VERSION
        self.flags = (VERSION, "true", "false")
        self.calls = []
        self.parents = {"reviewer": "pm", "pm": "main"}
        self.results = {}
        self.refusal = None
        self.activities = []
        self.started = 3000
        self.refused = 2000
        self.bound = []
        self.checked = []
        self.time = 9999999999
        patches = [
            patch.dict(os.environ, HOME=str(self.home), CODEX_HOME=str(self.user.parent)),
            patch.dict(GLOBALS, native=lambda _: self.flags),
            patch.dict(GLOBALS["host"], rpc=self.rpc, require_decision=self.decision,
                       main_thread=lambda _: "main", require_receipt=self.receipt, session=self.session,
                       require_child=self.child),
        ]
        for active in patches:
            active.start()
            self.addCleanup(active.stop)

    @contextmanager
    def session(self, project):
        yield lambda method, args: self.rpc(project, method, args)

    def child(self, project, identity, *, parent, role, request, version, probe_peer=None):
        self.assertEqual(probe_peer, self.probe_peer(identity))
        self.bound.append((identity, parent, role, request, version))
        if self.parents[identity] != parent:
            raise ValueError("创建不匹配")
        return {"createdAtMs": self.started if identity == "reviewer" else 1000}

    def rpc(self, project, method, args):
        if method == "thread/read":
            token = args["threadId"]
            return {"thread": {"id": token, "cliVersion": self.work_version, "createdAt": self.time,
                               "parentThreadId": self.parents.get(token)}}
        if method == "thread/turns/list":
            answer = {"type": "agentMessage", "phase": "final_answer", "text": self.results[args["threadId"]],
                      "id": "reply"}
            turns = [{"id": "review", "items": [answer], "status": "completed"}]
            if args["threadId"] == "pm" and self.refusal:
                proposal = {"type": "agentMessage", "phase": "final_answer", "text": json.dumps(self.refusal),
                            "id": "item0", "completedAtMs": self.refused}
                turns.append({"id": "turn0", "items": [proposal], "status": "completed"})
            if args["sortDirection"] == "asc":
                turns.reverse()
            return {"data": turns[:args["limit"]], "nextCursor": None}
        if method == "thread/items/list":
            if args["threadId"] == "reviewer":
                return {"data": [], "nextCursor": None}
            self.assertEqual(args["threadId"], "pm")
            return {"data": [{"turnId": "turn0", "item": i} for i in self.activities], "nextCursor": None}
        self.assertEqual(method, "config/read")
        self.assertEqual(args, {"cwd": str(project), "includeLayers": True})
        root = self.a if self.a in project.parents else project
        config = root / ".codex/config.toml"
        user = {"type": "user", "file": str(self.user)}
        origins = {"projects." + key + ".trust_level": {"name": user} for key in self.trust}
        base = {"enabled": self.agent_enabled}
        if self.depth is not None:
            base["max_depth"] = self.depth
            origins["agents.max_depth"] = {"name": user}
        layers = [{"name": user, "config": {"projects": self.trust, "agents": base}, "version": "u"}]
        agents = dict(base)
        if config.exists():
            source = {"type": "project", "dotCodexFolder": str(config.parent)}
            data = MODULE["parse"](config.read_bytes().decode("utf-8-sig"))
            layers.append({"name": source, "config": data, "version": sha256(config.read_bytes()).hexdigest()})
            agents.update(data.get("agents", {}))
            if "max_depth" in data.get("agents", {}):
                origins["agents.max_depth"] = {"name": source}
        return {"layers": layers, "config": {"projects": self.trust, "agents": agents,
                                              "features": self.features}, "origins": origins}

    def decision(self, project, sentence, *, previous=None):
        self.calls.append((project, sentence))
        if sentence not in self.approved:
            raise ValueError("未能核实决定")
        reference = {"thread": "main", "item": "item1", "turn": "turn1", "sha256": "a" * 64}
        if previous:
            self.assertEqual(previous, reference)
        return reference

    def probe_peer(self, identity):
        if self.parents["reviewer"] == "main":
            return {"pm": "reviewer", "reviewer": "pm"}[identity]

    def receipt(self, project, identity, text, *, parent, role, probe_peer=None):
        self.assertEqual(probe_peer, self.probe_peer(identity))
        self.checked.append((project, identity, parent, role))
        if identity == "pm" and parent == "main" and self.refusal and text == json.dumps(self.refusal):
            return {"turn": "turn0", "item": "item0", "thread": identity, "parent": parent,
                    "sha256": sha256(text.encode()).hexdigest()}
        if self.parents[identity] != parent or json.loads(text) != json.loads(self.results[identity]):
            raise ValueError("回执不匹配")
        return {"thread": identity, "parent": parent, "sha256": sha256(text.encode()).hexdigest()}

    def choose(self, root=None):
        result = connect("inspect", self.a, root or self.a)
        self.assertEqual(result["status"], "preview", result)
        self.approved.add(result["sentence"])
        return result

    def test_existing_config_requires_native_busy_protection_on_darwin(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"# user settings\n")
        before = MODULE["snapshot"](self.a)
        self.choose()
        result = connect("apply", self.a, self.a)
        if sys.platform == "darwin" and int(os.uname().release.split(".")[0]) < 25:
            # macOS 15 cannot provide AT_NODELETEBUSY. The original must stay
            # in place, even if the project and the edit were both approved.
            self.assertEqual(result["status"], "blocked", result)
            self.assertIn("占用", result["error"])
            self.assertEqual(MODULE["snapshot"](self.a), before)
        else:
            self.assertEqual(result["status"], "written", result)
            self.assertTrue(self.path.read_bytes().startswith(before[0]))
            self.assertIn(b"max_depth = 2", self.path.read_bytes())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_first_selected_root_no_other_writes_and_idempotent_reconnect(self):
        before = self.user.read_bytes()
        preview = self.choose()
        self.assertFalse(self.path.parent.exists())
        self.assertEqual(preview["delegation"], "独立审核待验证")
        self.assertIn(str(self.a), preview["sentence"])
        self.assertIn("普通子目录", preview["impact"])
        self.assertEqual(connect("apply", self.a, self.b)["status"], "blocked")
        self.assertEqual(connect("apply", self.a, self.c)["status"], "preserved")
        result = connect("apply", self.a, self.a)
        self.assertEqual(result["status"], "written", result)
        self.assertEqual(result["delegation"], "独立审核待验证")
        self.assertEqual(result["source"]["dotCodexFolder"], str(self.path.parent))
        self.assertEqual(self.path.read_bytes(), b"[agents]\nmax_depth = 2\n")
        self.assertEqual(result["after"], sha256(self.path.read_bytes()).hexdigest())
        check = self.path.stat()
        self.assertEqual(connect("apply", self.a, self.a)["status"], "reused")
        self.assertEqual(check.st_mtime_ns, self.path.stat().st_mtime_ns)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(before, self.user.read_bytes())
        for root in (self.work, self.b, self.c):
            self.assertFalse((root / ".codex").exists())

    def test_minimal_toml_edits_reparse_and_keep_comments_mode_and_formatting(self):
        self.path.parent.mkdir()
        cases = [
            ("# 注释\nmodel = 'x'", "# 注释\nmodel = 'x'\n[agents]\nmax_depth = 2\n"),
            ("[agents] # heading\r\nenabled = true\r\n", "[agents] # heading\r\nmax_depth = 2\r\nenabled = true\r\n"),
            ("[ 'agents' ]\n# 保留", "[ 'agents' ]\nmax_depth = 2\n# 保留"),
            ("agents = { enabled = true }", "agents = {max_depth = 2,  enabled = true }"),
            ("agents.enabled = true\n", "agents.max_depth = 2\nagents.enabled = true\n"),
            ('\ufeffnote = """\n[agents]\n"""\n[agents]\n', '\ufeffnote = """\n[agents]\n"""\n[agents]\nmax_depth = 2\n'),
        ]
        for original, expected in cases:
            with self.subTest(source=original):
                self.path.write_bytes(original.encode())
                self.path.chmod(0o640)
                before = stat.S_IMODE(self.path.stat().st_mode)
                self.choose()
                saved = connect("apply", self.a, self.a)
                self.assertEqual(saved["status"], "written", saved)
                self.assertEqual(self.path.read_bytes(), expected.encode())
                self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), before)
                self.assertEqual(connect("apply", self.a, self.a)["status"], "reused")

    def test_respects_explicit_limits_disablement_v2_and_unknown_host(self):
        for self.depth, status in ((1, "preserved"), (2, "reused"), (5, "reused")):
            self.assertEqual(connect("apply", self.a, self.a)["status"], status)
        self.depth = None
        self.agent_enabled = False
        self.assertIn("关闭", connect("apply", self.a, self.a)["reason"])
        self.agent_enabled = True
        for self.features in ({"multi_agent": False}, {"multi_agent_v2": True},
                              {"multi_agent_v2": {"enabled": True}}):
            self.assertEqual(connect("apply", self.a, self.a)["status"], "preserved")
        self.features = {}
        for self.flags in ((VERSION, "true", "true"), (VERSION, "false", "false"),
                           (VERSION, "true", None), ("unknown", "true", "false")):
            self.assertEqual(connect("apply", self.a, self.a)["status"], "preserved")
        self.assertFalse(self.path.parent.exists())
        self.flags = (VERSION, "true", "false")
        self.path.parent.mkdir()
        for depth, status in ((1, "preserved"), (2, "reused"), (8, "reused")):
            original = f"[agents]\nmax_depth = {depth}\n".encode()
            self.path.write_bytes(original)
            self.assertEqual(connect("apply", self.a, self.a)["status"], status)
            self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.calls, [])

    def test_relative_home_binds_inspection_probes_approval_and_readback_to_the_caller(self):
        actual = run_path(str(SCRIPT))["connect"]
        source, other = (root / "host" for root in (self.a, self.b))
        source.mkdir()
        other.mkdir()
        target = self.b / ".codex/config.toml"
        self.user = source / "config.toml"
        self.user.write_bytes(b"[agents]\nmax_depth = 1\n")
        (other / "config.toml").write_bytes(b"# No local limit\n")
        invocations = []

        def record(cmd, cwd, env):
            effective = cwd / (env or os.environ)["CODEX_HOME"]
            invocations.append((cmd, cwd, effective))
            return effective / "config.toml"

        def native(cmd, *, cwd, env=None, **kwargs):
            record(cmd[1], cwd, env)
            output = ("codex-cli " + VERSION if cmd[1] == "--version" else "multi_agent true\nmulti_agent_v2 false")
            return subprocess.CompletedProcess(cmd, 0, output)

        def desktop(cmd, *, cwd, env=None, **kwargs):
            config = record(cmd[1], cwd, env)
            replies = [{}]  # initialize
            if cwd == self.b:
                self.depth = MODULE["parse"](config.read_text()).get("agents", {}).get("max_depth")
                replies.append(self.rpc(cwd, "config/read", {"cwd": str(cwd), "includeLayers": True}))
            else:
                self.assertEqual(cwd, self.a)
                thread = dict(id="main", cliVersion=VERSION, cwd=str(self.a), originator="Codex Desktop",
                              threadSource="user", source="vscode", sessionId="s", parentThreadId=None,
                              attachedToThreadId=None, forkedFromId=None)
                text = next(iter(self.approved), "无确认")
                item = dict(type="userMessage", id="i", clientId="desktop", content=[dict(type="text", text=text)])
                page = {"data": [{"turnId": "t", "item": item}], "nextCursor": None}
                replies.extend([{"thread": thread}, page, page])  # Decision and final head check.
            data = "".join(json.dumps({"id": i, "result": r}) + "\n" for i, r in enumerate(replies, 1))
            return unittest.mock.Mock(stdin=io.StringIO(), stdout=io.StringIO(data))

        before = Path.cwd()
        try:
            os.chdir(self.a)
            with patch.dict(os.environ, CODEX_HOME="host", CODEX_SESSION_ID="s", CODEX_THREAD_ID="main",
                            CODEX_TOOL_CALL_ID="call", CODEX_INTERNAL_ORIGINATOR_OVERRIDE="Codex Desktop"), \
                    patch.object(subprocess, "Popen", desktop), patch.object(subprocess, "run", native):
                for action in ("inspect", "apply"):
                    restricted = actual(action, self.a, self.b)
                    self.assertEqual((restricted["status"], restricted["depth"]), ("preserved", 1))
                    self.assertFalse(target.parent.exists())
                self.assertEqual(self.user.read_bytes(), b"[agents]\nmax_depth = 1\n")
                self.user.write_bytes(b"# No user limit\n")
                preview = actual("inspect", self.a, self.b)
                self.assertEqual(preview["status"], "preview", preview)
                self.approved.add(preview["sentence"])
                self.assertEqual(actual("apply", self.a, self.b)["status"], "written")
                self.assertEqual(target.read_bytes(), b"[agents]\nmax_depth = 2\n")
                self.assertEqual(os.environ["CODEX_HOME"], "host")
        finally:
            os.chdir(before)
        self.assertEqual({(cmd, cwd) for cmd, cwd, _ in invocations},
                         {("app-server", self.a), ("app-server", self.b), ("--version", self.b), ("features", self.b)})
        self.assertEqual({home for _, _, home in invocations}, {source})
        self.assertEqual((other / "config.toml").read_bytes(), b"# No local limit\n")

    def test_changed_or_empty_host_home_cannot_use_a_previous_preview(self):
        self.choose(self.b)
        alternate = self.work / "unrelated"
        alternate.mkdir()
        for value in ("", str(alternate)):
            with patch.dict(os.environ, CODEX_HOME=value):
                self.assertEqual(connect("apply", self.a, self.b)["status"], "blocked")
                self.assertFalse((self.b / ".codex").exists())

    def test_no_write_for_global_shared_nested_damaged_or_readonly(self):
        self.assertEqual(connect("apply", self.a, self.home)["status"], "blocked")
        self.trust[str(self.work)] = {"trust_level": "trusted"}
        self.assertEqual(connect("apply", self.a, self.work)["status"], "blocked")
        nested = self.a / "other/.git"
        nested.mkdir(parents=True)
        self.assertIn("嵌套", connect("apply", self.a, self.a)["error"])
        nested.rmdir()
        self.path.parent.mkdir()
        invalid = b"[agents\nmax_depth = 1\n"
        self.path.write_bytes(invalid)
        self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
        self.assertEqual(self.path.read_bytes(), invalid)
        self.path.write_bytes(b"")
        self.path.chmod(0o444)
        self.addCleanup(self.path.chmod, 0o600)
        self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
        self.assertEqual(self.calls, [])

    def test_rejects_links_in_root_config_and_file(self):
        target = self.c / "target"
        target.write_bytes(b"# other project")
        linked = self.work / "alias"
        try:
            linked.symlink_to(self.a, target_is_directory=True)
        except OSError as ex:
            self.skipTest(str(ex))
        self.assertEqual(connect("apply", self.a, linked)["status"], "blocked")
        self.path.parent.symlink_to(self.c, target_is_directory=True)
        self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
        self.path.parent.unlink()
        self.path.parent.mkdir()
        self.path.symlink_to(target)
        self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
        self.path.unlink()
        os.link(target, self.path)
        self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
        self.assertEqual(target.read_bytes(), b"# other project")
        self.assertEqual(self.calls, [])

    def test_withdrawal_or_stale_version_keeps_root_unchanged(self):
        self.choose()
        self.work_version = "different"
        self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
        self.assertFalse(self.path.parent.exists())
        self.work_version = VERSION
        with patch.dict(GLOBALS["host"], require_decision=unittest.mock.Mock(
                side_effect=[{"thread": "main"}, ValueError("撤销")])):
            self.assertIn("撤销", connect("apply", self.a, self.a)["error"])
        self.assertFalse(self.path.parent.exists())
        self.path.parent.mkdir()
        self.path.write_bytes(b"# other")
        self.assertIn("核实决定", connect("apply", self.a, self.a)["error"])
        self.assertEqual(self.path.read_bytes(), b"# other")

    def test_withdrawal_between_locked_pages_never_publishes_and_fresh_retry_works(self):
        sentence = self.choose()["sentence"]
        check = run_path(str(MODULE["SCRIPTS"] / "codex_host.py"))["require_decision"]
        publish = GLOBALS["publish"]

        def message(key, text):
            return dict(turnId="t", item=dict(type="userMessage", id=key, clientId="native",
                                              content=[dict(type="text", text=text)]))

        history = [dict(turnId="busy", item=dict(type="reasoning", id=str(i))) for i in range(5363)]
        history.append(message("grant", sentence))
        sessions = []

        @contextmanager
        def session(project):
            sessions.append(project)
            snapshot = []

            def read(method, args):
                if method == "thread/read":
                    return {"thread": dict(id="main", cwd=str(self.a), originator="Codex Desktop", threadSource="user",
                                           source="vscode", sessionId="s", parentThreadId=None,
                                           attachedToThreadId=None, forkedFromId=None)}
                self.assertEqual(method, "thread/items/list")
                if args["cursor"] is None:
                    snapshot[:] = history
                start = int(args["cursor"] or 0)
                end = start + args["limit"]
                if len(sessions) == 2 and start == 100:
                    history.insert(0, message("stop", "撤回接入"))
                return {"data": snapshot[start:end], "nextCursor": str(end) if end < len(snapshot) else None}

            yield read

        with patch.dict(os.environ, CODEX_SESSION_ID="s", CODEX_THREAD_ID="main", CODEX_TOOL_CALL_ID="call",
                        CODEX_INTERNAL_ORIGINATOR_OVERRIDE="Codex Desktop"), \
                patch.dict(check.__globals__, session=session), patch.dict(GLOBALS["host"], require_decision=check), \
                patch.dict(GLOBALS, publish=unittest.mock.Mock(wraps=publish)):
            for _ in range(2):
                self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
                self.assertEqual(history[0]["item"]["id"], "stop")
                GLOBALS["publish"].assert_not_called()
                self.assertFalse(self.path.parent.exists())
            history.insert(0, message("retry", sentence))
            result = connect("apply", self.a, self.a)
            self.assertEqual(result["status"], "written", result)
            self.assertEqual(result["decision"]["item"], "retry")
            GLOBALS["publish"].assert_called_once()

    def test_action_named_work_root_uses_exact_decision_again_under_lock(self):
        root = self.work / "撤销订单"
        root.mkdir()
        self.trust[str(root)] = {"trust_level": "trusted"}
        target = root / ".codex/config.toml"
        first = self.choose(root)["sentence"]
        messages = [first]
        check = run_path(str(MODULE["SCRIPTS"] / "codex_host.py"))["require_decision"]
        lock = GLOBALS["common"]["writer_lock"]

        def call(method, args):
            self.assertEqual(args["threadId"], "main")
            if method == "thread/read":
                return {"thread": dict(id="main", cwd=str(self.a), originator="Codex Desktop", threadSource="user",
                                       source="vscode", sessionId="s", parentThreadId=None,
                                       attachedToThreadId=None, forkedFromId=None)}
            self.assertEqual(method, "thread/items/list")
            rows = [{"turnId": "t", "item": {"type": "userMessage", "id": "m" + str(i), "clientId": "client",
                                             "content": [{"type": "text", "text": text}]}}
                    for i, text in enumerate(messages)]
            return {"data": rows[::-1], "nextCursor": None}

        @contextmanager
        def session(project):
            self.assertEqual(project, self.a)
            yield call

        @contextmanager
        def withdraw(path):
            with lock(path):
                messages.append("撤销上一次接入授权")
                yield

        with patch.dict(os.environ, CODEX_SESSION_ID="s", CODEX_THREAD_ID="main", CODEX_TOOL_CALL_ID="call",
                        CODEX_INTERNAL_ORIGINATOR_OVERRIDE="Codex Desktop"), \
                patch.dict(check.__globals__, session=session), patch.dict(GLOBALS["host"], require_decision=check):
            with patch.dict(GLOBALS["common"], writer_lock=withdraw):
                self.assertEqual(connect("apply", self.a, root)["status"], "blocked")
            self.assertEqual(len(messages), 2)
            self.assertFalse(target.parent.exists())
            messages.append(first)
            root.rename(self.work / "old")
            root.mkdir()
            self.assertEqual(connect("apply", self.a, root)["status"], "blocked")
            self.assertFalse(target.parent.exists())
            second = self.choose(root)["sentence"]
            self.assertNotEqual(first, second)
            messages.append(second + "\n" + self.choose(self.b)["sentence"])
            self.assertEqual(connect("apply", self.a, root)["status"], "written")
            self.assertEqual(target.read_bytes(), b"[agents]\nmax_depth = 2\n")
            self.assertFalse((self.b / ".codex").exists())

    def test_racing_second_root_and_failure_before_replace_are_recoverable(self):
        self.choose(self.a)
        second = self.b / ".codex/config.toml"
        second.parent.mkdir()
        second.write_bytes(b"# B")
        self.choose(self.b)
        self.assertEqual(connect("apply", self.a, self.a)["status"], "written")
        first = self.path.stat().st_mtime_ns

        def compete(fd):
            second.write_bytes(b"# other edit")

        with patch.object(os, "fsync", side_effect=compete):
            conflict = connect("apply", self.a, self.b)
        self.assertIn("并发", conflict["error"])
        self.assertEqual(second.read_bytes(), b"# other edit")
        self.choose(self.b)
        with patch.dict(GLOBALS, exchange=unittest.mock.Mock(side_effect=OSError("failed"))):
            self.assertEqual(connect("apply", self.a, self.b)["status"], "blocked")
        self.assertEqual(list(second.parent.iterdir()), [second])
        self.assertEqual(second.read_bytes(), b"# other edit")
        self.assertEqual(connect("apply", self.a, self.a)["status"], "reused")
        self.assertEqual(self.path.stat().st_mtime_ns, first)
        self.assertEqual(connect("apply", self.a, self.b)["status"], "written")
        self.assertTrue(second.read_bytes().startswith(b"# other edit\n"))

    def test_save_between_last_snapshot_and_atomic_swap_preserves_external_edit(self):
        self.path.parent.mkdir()
        swap = GLOBALS["exchange"]
        for rename in (False, True):
            with self.subTest(editor_replaces_inode=rename):
                self.path.write_bytes(b"# before\n")
                self.choose()
                changes = []

                def compete(source, target, handle):
                    if not changes:
                        external = self.path.with_name("editor") if rename else self.path
                        external.write_bytes(b"# concurrent save\n")
                        if rename:
                            os.replace(external, self.path)
                        changes.append(self.path.stat().st_ino)
                    return swap(source, target, handle)

                with patch.dict(GLOBALS, exchange=compete):
                    conflict = connect("apply", self.a, self.a)
                self.assertEqual(conflict["status"], "blocked", conflict)
                self.assertIn("并发", conflict["error"])
                self.assertEqual(self.path.read_bytes(), b"# concurrent save\n")
                self.assertEqual(changes, [self.path.stat().st_ino])
                self.assertEqual(list(self.path.parent.iterdir()), [self.path])
                self.choose()
                self.assertEqual(connect("apply", self.a, self.a)["status"], "written")
                self.assertTrue(self.path.read_bytes().startswith(b"# concurrent save\n"))

    @unittest.skipUnless(sys.platform == "darwin", "macOS AT_NODELETEBUSY")
    def test_open_editor_can_save_after_displaced_read_or_after_blocked_return(self):
        self.path.parent.mkdir()
        original = b"# before\nmodel = 'x'\n"
        edited = original + b"# independent edit\n"
        matches = GLOBALS["matches"]
        for deferred in (False, True):
            with self.subTest(save_after_return=deferred):
                self.path.write_bytes(original)
                self.path.chmod(0o640)
                expected = MODULE["snapshot"](self.a)
                self.choose()
                with subprocess.Popen([sys.executable, "-B", "-c", """
import os, sys
with open(sys.argv[1], "r+b") as editor:
    print("open", flush=True)
    if sys.stdin.readline().strip() == "save":
        editor.seek(0, 2)
        editor.write(b"# independent edit\\n")
        editor.flush()
        os.fsync(editor.fileno())
""", str(self.path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as writer:
                    self.assertEqual(writer.stdout.readline().strip(), "open")
                    checked = []

                    def save():
                        writer.communicate("save\n", timeout=5)
                        self.assertEqual(writer.returncode, 0)

                    def after_read(path, handle, before):
                        same = matches(path, handle, before)
                        if same and before == expected and not checked:
                            checked.append(path)
                            self.assertNotEqual(self.path.stat().st_ino, expected[1][1])
                            if not deferred:
                                save()
                        return same

                    with patch.dict(GLOBALS, matches=after_read):
                        for _ in range(2 if deferred else 1):
                            conflict = connect("apply", self.a, self.a)
                            self.assertEqual(conflict["status"], "blocked", conflict)
                            self.assertIn("并发", conflict["error"])
                            self.assertIn("重新预览", conflict["error"])
                            self.assertEqual(list(self.path.parent.iterdir()), [self.path])
                            self.assertEqual(self.path.stat().st_ino, expected[1][1])
                            self.assertEqual(self.path.stat().st_nlink, 1)
                    self.assertTrue(checked)
                    if deferred:
                        self.assertEqual(self.path.read_bytes(), original)
                        save()
                self.assertEqual(self.path.read_bytes(), edited)
                self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
                self.choose()
                self.assertEqual(connect("apply", self.a, self.a)["status"], "written")
                self.assertEqual(self.path.read_bytes(), edited + b"[agents]\nmax_depth = 2\n")
                self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)
                self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    @unittest.skipUnless(sys.platform == "darwin", "macOS AT_NODELETEBUSY")
    def test_busy_check_requires_kernel_support_and_never_adopts_an_existing_probe(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"# existing\n")
        original = MODULE["snapshot"](self.a)
        self.choose()
        with patch("ctypes.CDLL", return_value=object()), patch.dict(GLOBALS, exchange=unittest.mock.Mock()):
            failed = connect("apply", self.a, self.a)
            self.assertEqual(failed["status"], "blocked")
            self.assertIn("AT_NODELETEBUSY", failed["error"])
            GLOBALS["exchange"].assert_not_called()
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        unknown = self.path.with_name(".lw-connect-" + "a" * 24 + ".probe")
        unknown.write_bytes(b"# unrelated")
        before = MODULE["file_snapshot"](unknown)
        with patch.object(GLOBALS["secrets"], "token_hex", return_value="a" * 24):
            conflict = connect("apply", self.a, self.a)
        self.assertEqual(conflict["status"], "blocked")
        self.assertIn(unknown.name, conflict["error"])
        self.assertEqual(MODULE["snapshot"](self.a), original)
        self.assertEqual(connect("apply", self.a, self.a)["status"], "written")
        self.assertCountEqual(self.path.parent.iterdir(), [self.path, unknown])
        self.assertEqual(MODULE["file_snapshot"](unknown), before)

    @unittest.skipUnless(sys.platform == "darwin", "macOS AT_NODELETEBUSY")
    def test_interrupt_during_either_private_probe_keeps_official_name_single_linked(self):
        for root, swapped in ((self.a, False), (self.b, True)):
            with self.subTest(swapped=swapped):
                path = root / ".codex/config.toml"
                path.parent.mkdir()
                original = b"# existing\n"
                path.write_bytes(original)
                child = subprocess.run([sys.executable, "-B", "-c", """
import os, runpy, sys
from pathlib import Path
module = runpy.run_path(sys.argv[1])
root = Path(sys.argv[2])
raw, identity = module["snapshot"](root)
link = os.link
def stop(source, target, **kwargs):
    link(source, target, **kwargs)
    swapped = (root / ".codex/config.toml").stat().st_ino != identity[1]
    if str(swapped) == sys.argv[3]:
        os._exit(79)
os.link = stop
place = [module["directory_id"](p) for p in (root, root / ".codex")]
module["publish"](root, raw, identity, place, module["merge"](raw))
""", str(SCRIPT), str(root), str(swapped)], timeout=15)
                self.assertEqual(child.returncode, 79)
                self.assertEqual(path.stat().st_nlink, 1)
                self.assertEqual(path.read_bytes(), MODULE["merge"](original) if swapped else original)
                private = [p for p in path.parent.iterdir() if p != path]
                self.assertEqual(len(private), 2)
                self.assertTrue(private[0].samefile(private[1]))
                self.assertEqual(private[0].read_bytes(), original if swapped else b"")
                result = connect("inspect", self.a, root)
                self.assertEqual(result["status"], "reused" if swapped else "preview", result)
                self.assertCountEqual(result["recovery"], [str(p) for p in private])
                self.assertEqual(connect("verify", root, root)["status"], "blocked")
                if not swapped:
                    self.choose(root)
                    self.assertEqual(connect("apply", self.a, root)["status"], "written")
                self.assertEqual(path.stat().st_nlink, 1)
                self.assertCountEqual(path.parent.iterdir(), [path, *private])

    def test_no_overwrite_on_first_write_race_and_failure_cleanup(self):
        self.choose()
        with patch.dict(GLOBALS, publish_new=unittest.mock.Mock(side_effect=OSError("fail"))):
            failed = connect("apply", self.a, self.a)
        self.assertEqual(failed["status"], "blocked")
        self.assertIn("独占", failed["error"])
        self.assertFalse(self.path.parent.exists())
        publish_new = GLOBALS["publish_new"]

        def compete(source, destination, handle):
            self.path.write_bytes(b"# first")
            publish_new(source, destination, handle)

        with patch.dict(GLOBALS, publish_new=compete):
            conflict = connect("apply", self.a, self.a)
        self.assertEqual(conflict["status"], "blocked")
        self.assertIn("并发", conflict["error"])
        self.assertEqual(self.path.read_bytes(), b"# first")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    @unittest.skipUnless(os.name == "posix", "POSIX 独占重命名接口")
    def test_first_write_stops_if_exclusive_rename_is_unavailable(self):
        self.choose()
        with patch("ctypes.CDLL", return_value=object()):
            failed = connect("apply", self.a, self.a)
        self.assertEqual(failed["status"], "blocked")
        self.assertIn("独占", failed["error"])
        self.assertFalse(self.path.parent.exists())
        self.assertEqual(connect("apply", self.a, self.a)["status"], "written")

    def test_two_first_writers_past_the_final_snapshot_install_only_one_file(self):
        self.path.parent.mkdir()
        place = MODULE["directory_id"](self.a), MODULE["directory_id"](self.path.parent)
        ready = Barrier(2, timeout=10)
        publish_new = GLOBALS["publish_new"]

        def compete(source, target, handle):
            ready.wait()
            publish_new(source, target, handle)

        def attempt(content):
            try:
                MODULE["publish"](self.a, None, None, place, content)
            except ValueError as error:
                self.assertIn("并发", str(error))
                return None
            return content

        with patch.dict(GLOBALS, publish_new=compete), ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, (b"# first", b"# second")))
        self.assertCountEqual(results, [None, self.path.read_bytes()])
        self.assertEqual(self.path.stat().st_nlink, 1)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_first_write_exit_at_publication_is_reusable_without_cleanup(self):
        # Terminate before any finally block. Also catch a regression to
        # link-then-unlink at the exact instant the second name appears.
        child = subprocess.run([sys.executable, "-B", "-c", """
import os, runpy, sys
from pathlib import Path
publish = runpy.run_path(sys.argv[1])["publish"]
root = Path(sys.argv[2])
module = publish.__globals__
def exit_after(call):
    def stop(*args, **kwargs):
        call(*args, **kwargs)
        os._exit(79)
    return stop
os.link = exit_after(os.link)
module["publish_new"] = exit_after(module["publish_new"])
publish(root, None, None, (module["directory_id"](root), None), module["merge"](b""))
""", str(SCRIPT), str(self.a)], timeout=15)
        self.assertEqual(child.returncode, 79)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.path.stat().st_nlink, 1)
        before = MODULE["snapshot"](self.a)
        self.assertEqual(before[0], b"[agents]\nmax_depth = 2\n")
        for action in ("inspect", "apply"):
            self.assertEqual(connect(action, self.a, self.a)["status"], "reused")
        self.assertEqual(MODULE["snapshot"](self.a), before)
        self.assertEqual(self.calls, [])

    def test_retries_never_adopt_or_remove_unknown_staging_names_and_links(self):
        unknown = self.a / "other"
        unknown.write_bytes(b"[agents]\nmax_depth = 2\n")
        identity = MODULE["file_snapshot"](unknown)

        def replace_stage(source, target, handle):
            unknown.replace(self.path.parent / source)
            raise OSError("publication failed")

        self.choose()
        with patch.dict(GLOBALS, publish_new=replace_stage):
            self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
        unknown, = self.path.parent.iterdir()
        self.assertTrue(unknown.name.startswith(".lw-connect-"))
        self.assertEqual(MODULE["file_snapshot"](unknown), identity)
        self.choose()
        self.assertEqual(connect("apply", self.a, self.a)["status"], "written")
        self.assertEqual(MODULE["file_snapshot"](unknown), identity)
        self.assertFalse(unknown.samefile(self.path))
        link = self.path.with_name(".lw-connect-" + "b" * 24)
        os.link(self.path, link)
        for action in ("inspect", "apply"):
            result = connect(action, self.a, self.a)
            self.assertEqual(result["status"], "blocked")
            self.assertIn("硬链接", result["error"])
            self.assertTrue(link.samefile(self.path))
            self.assertEqual(link.read_bytes(), identity[0])
            self.assertEqual(MODULE["file_snapshot"](unknown), identity)

    def test_interrupt_after_exchange_reports_possible_displaced_save_until_manual_review(self):
        original = b"# original\n"
        user = MODULE["file_snapshot"](self.user)
        for saved in ("# editor comment only\n", "[agents]\nmax_depth = 1\n", None):
            for mode in (("inplace", "replace") if saved else ("unchanged",)):
                with self.subTest(saved=saved, mode=mode), tempfile.TemporaryDirectory(dir=self.work) as temp:
                    root = Path(temp)
                    self.trust[str(root)] = {"trust_level": "trusted"}
                    path = root / ".codex/config.toml"
                    path.parent.mkdir()
                    path.write_bytes(original)
                    self.choose(root)
                    child = subprocess.run([sys.executable, "-B", "-c", """
import os, runpy, sys
from pathlib import Path
module = runpy.run_path(sys.argv[1])
root = Path(sys.argv[2])
path = root / ".codex/config.toml"
raw, identity = module["snapshot"](root)
def stop(source, target, handle):
    if sys.argv[3] == "replace":
        editor = path.with_name("editor")
        editor.write_bytes(sys.argv[4].encode())
        os.replace(editor, path)
    elif sys.argv[3] == "inplace":
        path.write_bytes(sys.argv[4].encode())
    module["exchange"](source, target, handle)
    os._exit(79)
module["publish"].__globals__["exchange"] = stop
place = [module["directory_id"](p) for p in (root, path.parent)]
module["publish"](root, raw, identity, place, module["merge"](raw))
""", str(SCRIPT), str(root), mode, saved or ""], timeout=15)
                    self.assertEqual(child.returncode, 79)
                    hidden, = [p for p in path.parent.iterdir() if p != path]
                    before = {p: MODULE["file_snapshot"](p) for p in (path, hidden)}
                    self.assertEqual(before[path][0], MODULE["merge"](original))
                    self.assertEqual(before[hidden][0], saved.encode() if saved else original)
                    for action in ("inspect", "apply", "verify"):
                        info = connect(action, root, root)
                        self.assertEqual(info["depth"], 2)
                        self.assertEqual(info["delegation"], "独立审核待验证")
                        self.assertEqual(info.get("recovery"), [str(hidden)], info)
                        self.assertIn("可能", info["reason"])
                        self.assertIn(str(path), info["next"])
                        self.assertIn(str(hidden), info["next"])
                        self.assertIn("保留", info["next"])
                        self.assertIn("核对", info["next"])
                        self.assertNotIn("editor comment", str(info))
                        self.assertNotIn("request", info)
                        if action == "verify":
                            self.assertEqual(info["status"], "blocked")
                        self.assertCountEqual(path.parent.iterdir(), before)
                        self.assertEqual({p: MODULE["file_snapshot"](p) for p in before}, before)
                    # Simulate an informed user keeping the displaced version outside .codex.
                    kept = self.work / ("kept-" + mode + "-" + hidden.name)
                    hidden.rename(kept)
                    path.write_bytes(kept.read_bytes())
                    after = connect("inspect", root, root)
                    self.assertNotIn("recovery", after)
                    if saved and "max_depth" in saved:
                        self.assertEqual((after["status"], after["depth"]), ("preserved", 1))
                        self.assertEqual(path.read_bytes(), kept.read_bytes())
                    else:
                        self.choose(root)
                        self.assertEqual(connect("apply", root, root)["status"], "written")
                        self.assertEqual(path.read_bytes(), MODULE["merge"](kept.read_bytes()))
                    self.assertEqual(MODULE["file_snapshot"](self.user), user)

    def test_pending_backups_block_even_matching_receipts_only_in_selected_root(self):
        self.choose()
        self.assertEqual(connect("apply", self.a, self.a)["status"], "written")
        request = connect("verify", self.a, self.a)["request"]
        review = dict(request=request, candidate="P0-1a", findings=["归属", "提示"])
        self.results["reviewer"] = json.dumps(review)
        self.results["pm"] = json.dumps({"reviewer": "reviewer", "result": review})
        child = self.a / "src"
        child.mkdir()
        base = ".lw-connect-" + "a" * 24
        for other in (".lw-connect-notes", base + ".bak", base + ".probe", base[:-1], base + "a"):
            self.path.with_name(other).write_bytes(b"unrelated")
        self.assertNotIn("recovery", connect("inspect", self.a, self.a))
        for suffix in ("", ".old", ".old.old"):
            with self.subTest(suffix=suffix):
                candidate = self.path.with_name(base + suffix)
                candidate.write_bytes(b"private unrelated bytes")
                before = MODULE["file_snapshot"](candidate)
                for project in (self.a, child):
                    blocked = connect("verify", project, self.a, "pm", "reviewer")
                    self.assertEqual(blocked["delegation"], "独立审核待验证")
                    self.assertEqual(blocked["status"], "blocked")
                    self.assertIn(str(candidate), blocked["recovery"])
                    self.assertNotIn("request", blocked)
                    self.assertNotIn("private unrelated bytes", str(blocked))
                self.assertEqual(self.bound, [])
                self.assertEqual(self.checked, [])
                self.assertNotIn("recovery", connect("inspect", self.a, self.b))
                self.assertEqual(MODULE["file_snapshot"](candidate), before)
                candidate.rename(self.work / candidate.name)
        self.assertEqual(connect("verify", self.a, self.a, "pm", "reviewer")["delegation"], "已验证可直派")

    def test_recovery_never_opens_or_follows_unknown_entries_even_with_broken_official_config(self):
        self.path.parent.mkdir()
        target = self.c / "unrelated"
        target.write_bytes(b"# private user edit\n")
        link = self.path.with_name(".lw-connect-" + "e" * 24)
        try:
            link.symlink_to(target)
        except OSError as ex:
            self.skipTest(str(ex))
        original = MODULE["file_snapshot"](target)

        def guard(call):
            def checked(path, *args, **kwargs):
                if not isinstance(path, int):
                    self.assertNotIn(os.path.basename(os.fsdecode(path)), (target.name, link.name))
                return call(path, *args, **kwargs)
            return checked

        for raw in (b"[agents]\nmax_depth = 2\n", b"[damaged\n"):
            self.path.write_bytes(raw)
            with patch.object(os, "open", guard(os.open)), patch.object(io, "open", guard(io.open)), \
                    patch.object(os, "stat", guard(os.stat)):
                for action in ("inspect", "apply", "verify"):
                    info = connect(action, self.a, self.a)
                    self.assertEqual(info.get("recovery"), [str(link)], info)
                    self.assertNotIn("private user edit", str(info))
                    self.assertEqual(info["delegation"], "独立审核待验证")
            self.assertTrue(link.is_symlink())
            self.assertEqual(self.path.read_bytes(), raw)
            self.assertEqual(MODULE["file_snapshot"](target), original)
        self.assertEqual(self.calls, [])

    def test_new_recovery_name_invalidates_confirmation_and_inflight_verification(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"# existing\n")
        self.choose()
        candidate = self.path.with_name(".lw-connect-" + "f" * 24)

        def notify(*args, **kwargs):
            candidate.write_bytes(b"# untrusted\n")
            return self.decision(*args, **kwargs)

        with patch.dict(GLOBALS["host"], require_decision=notify):
            blocked = connect("apply", self.a, self.a)
        self.assertEqual(blocked["status"], "blocked")
        self.assertIn(str(candidate), blocked["next"])
        self.assertEqual(self.path.read_bytes(), b"# existing\n")
        self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
        candidate.rename(self.work / "preserved")
        self.choose()
        self.assertEqual(connect("apply", self.a, self.a)["status"], "written")

        def late_session(project):
            candidate.write_bytes(b"# new during probe\n")
            return "main"

        with patch.dict(GLOBALS["host"], main_thread=late_session):
            result = connect("verify", self.a, self.a)
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("request", result)
        self.assertEqual(result.get("recovery"), [str(candidate)])
        candidate.rename(self.work / "during-probe")
        with patch.object(os, "scandir", side_effect=PermissionError("cannot list")):
            failure = connect("verify", self.a, self.a)
        self.assertEqual(failure["status"], "blocked")
        self.assertEqual(failure["delegation"], "独立审核待验证")
        self.assertNotIn("request", failure)

        request = connect("verify", self.a, self.a)["request"]
        review = dict(request=request, candidate="P0-1a", findings=["归属", "提示"])
        self.results["reviewer"] = json.dumps(review)
        self.results["pm"] = json.dumps({"reviewer": "reviewer", "result": review})

        def late_receipt(*args, **kwargs):
            ref = self.receipt(*args, **kwargs)
            if ref["thread"] == "pm":
                candidate.write_bytes(b"# late change\n")
            return ref

        with patch.dict(GLOBALS["host"], require_receipt=late_receipt):
            result = connect("verify", self.a, self.a, "pm", "reviewer")
        self.assertEqual(len(self.checked), 2)
        self.assertEqual(result["delegation"], "独立审核待验证")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result.get("recovery"), [str(candidate)])
        self.assertNotIn("request", result)
        self.assertEqual(candidate.read_bytes(), b"# late change\n")

    def matching_probe(self, proxy=False):
        self.parents["reviewer"] = "main" if proxy else "pm"
        request = connect("verify", self.a, self.a)["request"]
        review = dict(request=request, candidate="P0-1a", findings=["归属", "提示"])
        self.results["reviewer"] = json.dumps(review)
        self.results["pm"] = json.dumps(dict(reviewer="reviewer", result=review))
        self.refusal = dict(request=request, candidate="P0-1a", reviewerRole="lw-pm-review",
                            delegation="unavailable", reason="depth-limit") if proxy else None
        return request

    def verify_during(self, phase, edit):
        def identify(project):
            if phase == "issue":
                edit()
            return "main"

        def receive(project, identity, text, **kwargs):
            if identity == "pm" and text != json.dumps(self.refusal):
                edit()
            return self.receipt(project, identity, text, **kwargs)

        with patch.dict(GLOBALS["host"], main_thread=identify, require_receipt=receive):
            args = () if phase == "issue" else ("pm", "reviewer")
            return connect("verify", self.a, self.a, *args)

    def assert_probe_blocked(self, result):
        self.assertEqual(result["status"], "blocked", result)
        self.assertEqual(result["delegation"], "独立审核待验证", result)
        for key in ("request", "owner", "reviewer", "restriction", "findings"):
            self.assertNotIn(key, result)
        self.assertIn("新", result["next"])

    def test_verify_rechecks_saves_replacements_and_failed_final_reads_before_returning_a_request(self):
        self.path.parent.mkdir()
        scan, read = os.scandir, GLOBALS["file_snapshot"]
        original = b"[agents]\nmax_depth = 2\n"
        limit = b"[agents]\nmax_depth = 1\n"
        for phase in ("issue", "receipt"):
            for event in ("save", "replace", "same-bytes", "remove", "scan-error", "read-error"):
                with self.subTest(phase=phase, event=event):
                    self.path.write_bytes(original)
                    self.matching_probe()
                    changed = []

                    def edit():
                        changed.append(event)
                        if event == "save":
                            self.path.write_bytes(limit)
                        elif event in ("replace", "same-bytes"):
                            incoming = self.path.with_name("editor")
                            incoming.write_bytes(limit if event == "replace" else original)
                            stamp = self.path.stat().st_mtime_ns
                            os.utime(incoming, ns=(stamp, stamp))
                            os.replace(incoming, self.path)
                        elif event == "remove":
                            self.path.unlink()

                    def guard(operation, failure):
                        def guarded(*args, **kwargs):
                            if changed and event == failure:
                                raise PermissionError("late denial")
                            return operation(*args, **kwargs)
                        return guarded

                    with patch.object(os, "scandir", guard(scan, "scan-error")), \
                            patch.dict(GLOBALS, file_snapshot=guard(read, "read-error")):
                        result = self.verify_during(phase, edit)
                    self.assertEqual(changed, [event])
                    self.assert_probe_blocked(result)
                    if event == "remove":
                        self.assertFalse(self.path.exists())
                    else:
                        self.assertEqual(self.path.read_bytes(), limit if event in ("save", "replace") else original)

    def test_verify_rechecks_effective_controls_and_origins_for_direct_and_proxy_receipts(self):
        for phase in ("issue", "receipt", "proxy"):
            self.depth = 1 if phase == "proxy" else 2
            self.matching_probe(phase == "proxy")
            for event in ("disabled", "v2", "limit", "layer", "source", "trust", "feature-source", "unavailable"):
                with self.subTest(phase=phase, event=event):
                    changed = []

                    def rpc(project, method, args):
                        answer = self.rpc(project, method, args)
                        if method == "config/read" and changed:
                            if event == "disabled":
                                answer["config"]["agents"]["enabled"] = False
                            elif event == "limit":
                                answer["config"]["agents"]["max_depth"] = 3
                            elif event == "layer":
                                answer["layers"][0]["version"] = "new"
                            elif event in ("source", "trust", "feature-source"):
                                key = {"source": "agents.max_depth", "feature-source": "features.multi_agent",
                                       "trust": "projects." + str(self.a) + ".trust_level"}[event]
                                answer["origins"][key] = {"name": {"type": "system"}}
                            elif event == "unavailable":
                                raise ValueError("no effective layer")
                        return answer

                    def flags(cwd):
                        return (VERSION, "true", "true") if changed and event == "v2" else self.flags

                    with patch.dict(GLOBALS["host"], rpc=rpc), patch.dict(GLOBALS, native=flags):
                        result = self.verify_during(phase, lambda: changed.append(event))
                    self.assertEqual(changed, [event])
                    self.assert_probe_blocked(result)
                    self.assertFalse(self.path.parent.exists())

    def test_verify_checks_file_and_recovery_even_when_save_overlaps_host_lookup(self):
        self.path.parent.mkdir()
        marker = self.path.with_name(".lw-connect-" + "b" * 24)
        fdopen = os.fdopen
        for lookup in (1, 2):
            for event in ("host", "host-interrupted", "file", "file-interrupted"):
                with self.subTest(lookup=lookup, event=event):
                    self.path.write_bytes(b"[agents]\nmax_depth = 2\n")
                    reads = []
                    interrupted = event.endswith("interrupted")
                    saved = b"[unclosed" if interrupted else b"[agents]\nmax_depth = 1\n"

                    def save():
                        stamp = self.path.stat().st_mtime_ns + 2_000_000_000
                        self.path.write_bytes(saved)
                        os.utime(self.path, ns=(stamp, stamp))
                        if interrupted:
                            marker.write_bytes(b"private saved version")

                    def rpc(project, method, args):
                        answer = self.rpc(project, method, args)
                        if method == "config/read":
                            reads.append(method)
                            if len(reads) == lookup and event.startswith("host"):
                                save()
                        return answer

                    @contextmanager
                    def stream(*args, **kwargs):
                        with fdopen(*args, **kwargs) as opened:
                            yield opened
                        if len(reads) == lookup and event.startswith("file"):
                            save()

                    with patch.dict(GLOBALS["host"], rpc=rpc), patch.object(os, "fdopen", stream):
                        result = connect("verify", self.a, self.a)
                    self.assertGreaterEqual(len(reads), lookup)
                    self.assert_probe_blocked(result)
                    self.assertEqual(self.path.read_bytes(), saved)
                    if interrupted:
                        self.assertEqual(result.get("recovery"), [str(marker)])
                        self.assertIn(str(marker), result["next"])
                        self.assertNotIn("private saved version", str(result))
                        self.assertEqual(marker.read_bytes(), b"private saved version")
                        marker.rename(self.work / f"saved-{lookup}-{event}")

    def test_verify_only_keeps_a_recoverable_request_when_its_evidence_alone_is_wrong(self):
        self.depth = 2
        request = self.matching_probe()
        with patch.dict(self.results, pm="{}"):
            mismatch = connect("verify", self.a, self.a, "pm", "reviewer")
            self.assertEqual(mismatch["status"], "blocked")
            self.assertEqual(mismatch["request"], request)
            self.assertIn("回执", mismatch["error"])
            changed = self.verify_during("receipt", lambda: setattr(self, "depth", 3))
            self.assert_probe_blocked(changed)
        # The user layer in this fixture deliberately keeps the same version.
        stale = connect("verify", self.a, self.a, "pm", "reviewer")
        self.assertEqual(stale["delegation"], "独立审核待验证")
        self.assertNotEqual(stale.get("request"), request)
        self.assertNotEqual(self.matching_probe(), request)
        self.assertEqual(connect("verify", self.a, self.a, "pm", "reviewer")["delegation"], "已验证可直派")

    def test_another_save_during_conflict_recovery_keeps_both_external_versions(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"# initial")
        self.choose()
        swap = GLOBALS["exchange"]

        def compete(source, target, handle):
            self.path.write_bytes(b"# first editor")
            saved = swap(source, target, handle)
            self.path.write_bytes(b"# second editor")
            return saved

        with patch.dict(GLOBALS, exchange=compete):
            conflict = connect("apply", self.a, self.a)
        self.assertEqual(conflict["status"], "blocked", conflict)
        self.assertIn("并发", conflict["error"])
        self.assertEqual(self.path.read_bytes(), b"# second editor")
        saved, = [p for p in self.path.parent.iterdir() if p != self.path]
        self.assertEqual(saved.read_bytes(), b"# first editor")
        self.assertIn(str(saved), conflict["error"])

    @unittest.skipUnless(os.name == "posix", "目录句柄为 POSIX 专有")
    def test_directory_swap_cannot_redirect_writes_or_cleanup_into_another_root(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"# original")
        self.choose()
        previous = self.a / "saved"
        victim = self.c / "config.toml"
        victim.write_bytes(b"# unrelated")

        def swap(fd):
            self.path.parent.rename(previous)
            self.path.parent.symlink_to(self.c, target_is_directory=True)

        with patch.object(os, "fsync", side_effect=swap):
            self.assertEqual(connect("apply", self.a, self.a)["status"], "blocked")
        self.assertEqual(victim.read_bytes(), b"# unrelated")
        self.assertEqual(list(previous.iterdir()), [previous / "config.toml"])
        self.assertEqual((previous / "config.toml").read_bytes(), b"# original")
        self.assertEqual(set(p.name for p in self.c.iterdir()), {".git", "config.toml"})

    def test_replacing_selected_directory_or_failing_readback_is_visible(self):
        self.choose()
        self.a.rename(self.work / "moved")
        self.a.mkdir()
        self.assertIn("核实决定", connect("apply", self.a, self.a)["error"])
        self.assertFalse(self.path.parent.exists())
        self.choose()

        def rpc(project, method, args):
            if method == "config/read" and self.path.exists():
                raise ValueError("未能回读")
            return self.rpc(project, method, args)

        with patch.dict(GLOBALS["host"], rpc=rpc):
            self.assertEqual(connect("apply", self.a, self.a)["status"], "written-unverified")
        self.assertEqual(connect("apply", self.a, self.a)["status"], "reused")

    def test_new_session_direct_and_proxy_require_matching_originals(self):
        self.choose()
        connect("apply", self.a, self.a)
        child = self.a / "src"
        child.mkdir()
        self.time = 1
        self.assertIn("新开", connect("verify", self.a, self.a)["error"])
        self.time = 9999999999
        self.assertIn("工作根", connect("verify", self.b, self.a)["error"])
        for project, parent, expected in ((self.a, "pm", "已验证可直派"), (child, "pm", "已验证可直派"),
                                          (self.b, "main", "主会话代派"), (self.a, "pm", "已验证可直派")):
            with self.subTest(project=project):
                self.parents["reviewer"] = parent
                self.depth = 1 if parent == "main" else None
                root = self.a if project == child else project
                probe = connect("verify", project, root)
                self.assertEqual(probe["delegation"], "独立审核待验证")
                review = {"request": probe["request"], "candidate": "P0-1a", "findings": ["归属", "提示"]}
                self.results["reviewer"] = json.dumps(review)
                self.results["pm"] = json.dumps({"reviewer": "reviewer", "result": review})
                self.refusal = {"request": probe["request"], "candidate": "P0-1a", "reviewerRole": "lw-pm-review",
                                "delegation": "unavailable", "reason": "depth-limit"} if parent == "main" else None
                answer = connect("verify", project, root, "pm", "reviewer")
                self.assertEqual(answer["delegation"], expected, answer)
                self.assertEqual(self.bound[-2:], [("pm", "main", "lw-pm", probe["request"], "P0-1a"),
                                                   ("reviewer", parent, "lw-pm-review", probe["request"], "P0-1a")])
                self.assertEqual(self.checked[-2:], [(project, "reviewer", parent, "lw-pm-review"),
                                                    (project, "pm", "main", "lw-pm")])
        self.results["pm"] = "{}"
        self.assertEqual(connect("verify", self.a, self.a, "pm", "reviewer")["delegation"], "独立审核待验证")
        self.assertIn("版本", connect("verify", self.b, self.b, "pm", "reviewer")["error"])
        self.assertIn("独立", connect("verify", self.a, self.a, "pm", "pm")["error"])
        (child / ".git").mkdir()
        self.assertIn("嵌套", connect("verify", child, self.a)["error"])

    def test_proxy_requires_author_request_and_verified_refusal_before_reviewer_creation(self):
        self.parents["reviewer"] = "main"
        request = connect("verify", self.a, self.a)["request"]
        review = {"request": request, "candidate": "P0-1a", "findings": ["归属", "提示"]}
        self.results["reviewer"] = json.dumps(review)
        self.results["pm"] = json.dumps({"reviewer": "reviewer", "result": review})

        def verify(expected="独立审核待验证"):
            result = connect("verify", self.a, self.a, "pm", "reviewer")
            self.assertEqual(result["delegation"], expected, result)
            return result

        verify()  # Two siblings and a copied acknowledgement are insufficient.
        self.refusal = {"request": request, "candidate": "P0-1a", "reviewerRole": "lw-pm-review",
                        "delegation": "unavailable", "reason": "depth-limit"}
        verify()  # No such limit in the effective configuration.
        self.refusal["reason"] = "spawn-refused"
        verify()
        failure = {"type": "collabAgentToolCall", "tool": "spawnAgent", "senderThreadId": "pm",
                   "status": "failed", "receiverThreadIds": [], "agentsStates": {}, "id": "failure",
                   "prompt": f"LW-REQUEST {request} P0-1a", "completedAtMs": self.refused - 1}
        self.activities = [failure]
        self.assertEqual(verify("主会话代派")["restriction"]["failed"], "failure")
        for changed in ({"status": "inProgress"}, {"receiverThreadIds": ["already-created"]},
                        {"completedAtMs": -1}, {"prompt": failure["prompt"] + "\nLW-REQUEST other P0-1a"},
                        {"completedAtMs": self.refused + 1}, {"prompt": "LW-REQUEST other P0-1a"}):
            with self.subTest(changed=changed), patch.dict(failure, changed):
                verify()
        for changed in ({"reason": ""}, {"request": "old"}, {"reviewerRole": "lw-tester"},
                        {"delegation": "unknown"}, {"candidate": "P0-1b"}):
            with self.subTest(changed=changed), patch.dict(self.refusal, changed):
                verify()
        self.activities.append({"type": "subAgentActivity", "kind": "started", "id": "launched"})
        verify()
        self.activities.pop()
        self.started = self.refused
        verify()

    def test_proxy_reconciles_first_terminal_original_across_both_paginated_views(self):
        self.depth = 1
        self.parents["reviewer"] = "main"
        request = connect("verify", self.a, self.a)["request"]
        review = dict(request=request, candidate="P0-1a", findings=["归属", "提示"])
        self.results["reviewer"] = json.dumps(review)
        self.results["pm"] = json.dumps({"reviewer": "reviewer", "result": review})
        self.refusal = dict(request=request, candidate="P0-1a", reviewerRole="lw-pm-review",
                            delegation="unavailable", reason="depth-limit")
        original = dict(type="agentMessage", phase="final_answer", id="item0", text=json.dumps(self.refusal),
                        completedAtMs=self.refused)
        first = dict(id="turn0", items=[], status="completed")
        latest = dict(id="turn1", items=[{**original, "id": "ack", "text": self.results["pm"]}], status="completed")
        summary = [latest, first]
        details = [dict(turnId="turn1", item=latest["items"][0]), dict(turnId="turn0", item=original)]
        fallback = self.rpc

        def rpc(project, method, args):
            if method not in ("thread/turns/list", "thread/items/list") or args["threadId"] != "pm":
                return fallback(project, method, args)
            rows = summary if method == "thread/turns/list" else details
            if args["sortDirection"] == "asc":
                rows = rows[::-1]
            index = int(args.get("cursor") or 0)
            return {"data": rows[index:index+1], "nextCursor": str(index+1) if index+1 < len(rows) else None}

        def verify(valid):
            result = connect("verify", self.a, self.a, "pm", "reviewer")
            if valid:
                self.assertEqual(result["delegation"], "主会话代派", result)
                self.assertEqual(result["restriction"]["request"]["item"], "item0")
            else:
                self.assertEqual(result["delegation"], "独立审核待验证", result)

        with patch.object(self, "rpc", rpc), patch.dict(GLOBALS["host"], rpc=rpc):
            for status in ("completed", "cancelled", "failed", "interrupted", "inProgress", "unknown"):
                for brief, detail in ((False, True), (True, False), (True, True), (False, False)):
                    with self.subTest(status=status, brief=brief, detail=detail), \
                            patch.dict(first, status=status, items=[original.copy()] if brief else []):
                        details[:] = details[:1] + ([dict(turnId="turn0", item=original)] if detail else [])
                        verify((brief or detail) and status in ("completed", "cancelled", "failed"))
            details.append(dict(turnId="turn0", item=original))
            for change in (dict(id="other"), dict(text="{}"), dict(phase="commentary"),
                           dict(completedAtMs=self.started)):
                with self.subTest(change=change), patch.dict(first, items=[{**original, **change}]):
                    verify(False)
            for end in (self.started, self.started + 1, "1", None):
                with self.subTest(end=end), patch.dict(original, completedAtMs=end):
                    verify(False)
            with patch.dict(original, completedAtMs=None), patch.dict(first, completedAt=2):
                verify(True)
                with patch.object(self, "started", 2999):
                    verify(False)
            with patch.dict(first, items=[{**original, "completedAtMs": None}]):
                verify(True)
            started = dict(type="subAgentActivity", kind="started", id="already-created")
            with patch.dict(first, items=[started]):
                verify(False)
            self.refusal["reason"] = "spawn-refused"
            original["text"] = json.dumps(self.refusal)
            failure = dict(type="collabAgentToolCall", tool="spawnAgent", senderThreadId="pm", id="attempt",
                           prompt=f"LW-REQUEST {request} P0-1a", status="failed", completedAtMs=self.refused - 1,
                           receiverThreadIds=[], agentsStates={})
            with patch.dict(first, items=[failure]):
                verify(True)
                details.append(dict(turnId="turn0", item=failure.copy()))
                verify(True)
                with patch.dict(details[-1]["item"], receiverThreadIds=["created"]):
                    verify(False)
                details.pop()
            verify(False)
            self.refusal["reason"] = "depth-limit"
            original["text"] = json.dumps(self.refusal)
            summary.append(dict(id="earlier", status="completed", items=[]))
            verify(False)

    def test_verify_finds_the_probe_after_paginated_discussion_and_acknowledgements(self):
        request = connect("verify", self.a, self.a)["request"]
        review = dict(request=request, candidate="P0-1a", findings=["归属", "提示"])
        self.results["reviewer"] = json.dumps(review)
        self.results["pm"] = json.dumps({"reviewer": "reviewer", "result": review})
        replies = ["只讨论后续条件。", json.dumps({"request": request, "received": "a" * 64}),
                   json.dumps({**review, "request": "other"}), self.results["reviewer"]]
        fallback = self.rpc

        def rpc(project, method, args):
            if method != "thread/turns/list":
                return fallback(project, method, args)
            self.assertEqual(args["threadId"], "reviewer")
            i = int(args.get("cursor") or 0)
            item = dict(id=f"i{i}", type="agentMessage", text=replies[i], phase="final_answer")
            return {"data": [dict(id=f"t{i}", status="completed", items=[item])],
                    "nextCursor": str(i + 1) if i + 1 < len(replies) else None}

        with patch.object(self, "rpc", rpc):
            result = connect("verify", self.a, self.a, "pm", "reviewer")
            self.assertEqual(result["delegation"], "已验证可直派", result)
            self.assertEqual(result["findings"], review["findings"])
            replies.insert(0, '{"request":"other",')
            self.assertEqual(connect("verify", self.a, self.a, "pm", "reviewer")["findings"], review["findings"])
            replies[0] = '{"request":"' + request + '","request":"other"}'
            ambiguous = connect("verify", self.a, self.a, "pm", "reviewer")
            self.assertEqual(ambiguous["delegation"], "独立审核待验证")
            self.assertIn("重复字段", ambiguous["reason"])
            replies[0] = '{"request":"' + request + '",'
            replies.pop()
            missing = connect("verify", self.a, self.a, "pm", "reviewer")
            self.assertEqual(missing["delegation"], "独立审核待验证")

    @unittest.skipUnless(shutil.which("codex"), "Codex CLI 未安装，保留原生层待核验")
    def test_native_project_layer_in_isolated_home_only_decision_and_thread_are_simulated(self):
        # Exercise real config/read and native feature flags without a model call.
        actual = run_path(str(SCRIPT))["connect"]
        system = actual.__globals__
        session = system["host"]["rpc"]

        def read(root, method, params):
            if method == "thread/read":
                return self.rpc(root, method, params)
            return session(root, method, params)

        with patch.dict(system["host"], rpc=read, require_decision=self.decision):
            config = self.user.read_bytes()
            if system["native"](self.a)[0] != VERSION:
                self.skipTest("此实测以 Codex CLI " + VERSION + " 为基线")
            for flags, expected in ((b"[features]\nmulti_agent_v2 = true\n", "preserved"),
                                    (b"[agents]\nmax_depth = 1\n", "preserved"),
                                    (b"[agents]\nmax_depth = 4\n", "reused"),
                                    (b"[agents]\nenabled = false\n", "preserved")):
                self.user.write_bytes(flags + config)
                info = actual("apply", self.a, self.a)
                self.assertEqual(info["status"], expected, info)
                self.assertEqual(self.user.read_bytes(), flags + config)
                self.assertFalse(self.path.parent.exists())
            self.user.write_bytes(config)
            before = actual("inspect", self.a, self.a)
            self.assertEqual(before["status"], "preview", before)
            self.approved.add(before["sentence"])
            written = actual("apply", self.a, self.a)
            self.assertEqual(written["status"], "written", written)
            self.assertEqual(written["depth"], 2)
            self.assertEqual(written["source"]["dotCodexFolder"], str(self.path.parent))
            second = actual("inspect", self.a, self.a)
            self.assertEqual(second["status"], "reused")
            self.assertEqual(actual("inspect", self.b, self.b)["status"], "preserved")
            self.assertEqual(config, self.user.read_bytes())
            self.assertFalse((self.b / ".codex").exists())


if __name__ == "__main__":
    unittest.main()
