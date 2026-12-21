"""Exercise the official-plugin boundary without installing plugins or calling a model."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parents[1] / "skills/requirement-flow/scripts/ponytail.py"
SPEC = importlib.util.spec_from_file_location("rf_ponytail", SCRIPT)
ponytail = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ponytail)

# The upstream configuration APIs are represented by this local fixture.
# It lets these tests observe real Node config writes without touching user settings.
CONFIG = """const fs=require('fs'), path=require('path');
const p=path.join(process.env.XDG_CONFIG_HOME, 'ponytail/config.json');
function read(){try{return JSON.parse(fs.readFileSync(p,'utf8').replace(/^\\uFEFF/,''))}catch(_){return {}}}
function normalizeMode(value){if(typeof value!=='string')return null;const mode=value.trim().toLowerCase();
return ['full','lite','off','ultra'].includes(mode)?mode:null}
module.exports={getConfigPath:()=>p,normalizeMode,
getDefaultMode:()=>normalizeMode(process.env.PONYTAIL_DEFAULT_MODE) || normalizeMode(read().defaultMode) || 'full',
writeDefaultMode:m=>{let c=read();c.defaultMode=m;fs.mkdirSync(path.dirname(p),{recursive:true});
fs.writeFileSync(p,JSON.stringify(c));return m}};
"""
SERVER = """import json,sys,time
if sys.argv[3]=='hang': time.sleep(60)
for line in sys.stdin:
    request=json.loads(line)
    with open(sys.argv[1],'a',encoding='utf-8') as log: log.write(json.dumps(request)+'\\n')
    if request['method']=='initialize':
        print(json.dumps({'method':'notice'}),flush=True)
        print(json.dumps({'id':request['id'],'result':{}}),flush=True)
    elif request['method']=='hooks/list':
        print(json.dumps({'id':request['id'],'result':json.loads(sys.argv[2])}),flush=True)
    elif request['method']=='config/read':
        print(json.dumps({'id':request['id'],'result':{'config':json.loads(sys.argv[4])}}),flush=True)
    elif request['method']!='initialized': raise RuntimeError('Unexpected/model/trust RPC')
"""


class ProjectPonytailTest(unittest.TestCase):
    def test_project_texts_match_the_pinned_official_release(self):
        source = ponytail.source
        bundle = source["cached_bundle"](SCRIPT.parents[1] / "assets/ponytail.json")
        self.assertEqual(bundle["commit"], source["CURRENT"])
        self.assertEqual(set(bundle["skills"]), set(source["SKILLS"]))
        for name, text in bundle["skills"].items():
            scoped = ponytail.scoped_text(name, text, "full")
            self.assertNotIn("Active for the whole session", scoped)
            self.assertNotIn("name: " + name + "\n", scoped)
            self.assertIn("当前 LW 研发任务", scoped)

    def test_project_setup_and_opt_out_need_no_native_host(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("AIRULES_TEST_TMPDIR")) as temp:
            root = Path(temp).resolve()
            home = root / "home"
            home.mkdir()
            # No CLI in PATH. Reaching plugin discovery would fail even for an explicit opt-out.
            env = dict(os.environ, PATH=str(home), HOME=str(home), USERPROFILE=str(home),
                       CODEX_HOME=str(home / ".codex"), XDG_CONFIG_HOME=str(home),
                       PYTHONUTF8="1", PONYTAIL_DEFAULT_MODE="full")
            for host in (".agents", ".claude"):
                scripts = root / host / "skills/requirement-flow/scripts"
                scripts.mkdir(parents=True)
                for filename in ("ponytail.py", "ponytail_source.py", "cli_output.py", "codex_host.py"):
                    shutil.copyfile(SCRIPT.with_name(filename), scripts / filename)

                def invoke(*args, **settings):
                    proc = subprocess.run([sys.executable, "-B", str(scripts / "ponytail.py"), *args],
                                          cwd=root, env={**env, **settings}, capture_output=True, check=False)
                    return proc.returncode, json.loads(proc.stdout)

                with self.subTest(host=host, operation="setup"):
                    status, result = invoke("setup")
                    self.assertEqual(status, 1)
                    self.assertIn("项目安装不支持", result["problems"][0])
                with self.subTest(host=host, operation="off"):
                    for status, result in (invoke("use", "--skill", "ponytail", "--session-mode", "off"),
                                           invoke("doctor", "--lw", PONYTAIL_DEFAULT_MODE="off")):
                        self.assertEqual(status, 0, result)
                        self.assertEqual(result["enhancement"], "disabled")
                        self.assertEqual(result["plugin"]["status"], "not_checked")
                        self.assertEqual(result["skill"], {"status": "not_read"})
                        self.assertFalse(result["configuration_ready"])
                self.assertEqual(list(home.iterdir()), [])


class PonytailTest(unittest.TestCase):
    def setUp(self):
        if not shutil.which("node"):
            self.skipTest("Node is required by the official Ponytail configuration API")
        temporary = tempfile.TemporaryDirectory(prefix="rf-ponytail-", dir=os.environ.get("AIRULES_TEST_TMPDIR"))
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.codex_home = self.root / "codex-home"
        self.project = self.root / "project"
        self.project.mkdir()
        self.plugin = {"pluginId": "ponytail@ponytail", "name": "ponytail", "marketplaceName": "ponytail",
                       "version": "5.4.0", "installed": True, "enabled": True,
                       "marketplaceSource": {"sourceType": "git", "source": ponytail.OFFICIAL_REPOSITORY},
                       "source": {"source": "git", "url": "https://github.com/DietrichGebert/ponytail.git", "ref": "main"}}
        self.plugin_installed = True
        self.cache = self.codex_home / "plugins/cache/ponytail/ponytail/5.4.0"
        (self.cache / ".codex-plugin").mkdir(parents=True)
        (self.cache / "hooks").mkdir()
        (self.cache / "package.json").write_text("{}\n", encoding="utf-8")
        self.manifest = self.cache / ".codex-plugin/plugin.json"
        self.manifest.write_text(json.dumps({"name": "ponytail", "version": "5.4.0",
                                            "repository": "https://github.com/DietrichGebert/ponytail",
                                            "hooks": "hooks/native.json"}), encoding="utf-8")
        (self.cache / "hooks/native.json").write_text(json.dumps({"hooks": {name: [{}] for name in ("SessionStart", "UserPromptSubmit", "SubagentStart")}}), encoding="utf-8")
        (self.cache / "hooks/ponytail-config.js").write_text(CONFIG, encoding="utf-8")
        self.settings = {}
        self.resource = self.codex_home / "lite-workflow/ponytail.json"
        self.source = ponytail.source
        self.current = self.source["CURRENT"]
        self.texts = {skill: f"---\nname: {skill}\n---\n{skill} body" for skill in self.source["SKILLS"]}
        self.texts["ponytail"] += "\nActive for the whole session\n| **lite** | small |\n| **full** | default |"
        for name, content in self.texts.items():
            dest = self.cache / "skills" / name / "SKILL.md"
            dest.parent.mkdir(parents=True)
            dest.write_bytes(content.encode("utf-8"))
        files = {}
        for name in self.source["NATIVE_FILES"]:
            dest = self.cache / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                dest.write_text(name, encoding="utf-8")
            files[name] = dest.read_bytes().decode()
        digest = self.source["digest"]
        fixture = patch.dict(self.source["RELEASES"], {self.current: ("5.4.0", digest(files), digest(self.texts))})
        fixture.start()
        self.addCleanup(fixture.stop)
        self.download = Mock(return_value=self.texts)
        offline = patch.dict(self.source["private_resource"].__globals__, {"download": self.download})
        offline.start()
        self.addCleanup(offline.stop)
        self.config = self.root / "xdg/ponytail/config.json"
        self.config.parent.mkdir(parents=True)
        self.config.write_text(json.dumps({"defaultMode": "lite", "quietStartup": True, "other": {"keep": 1}}), encoding="utf-8")
        self.session = self.codex_home / "existing-session-mode.json"
        self.session.write_text('{"mode":"ultra"}', encoding="utf-8")
        self.environment = dict(os.environ, XDG_CONFIG_HOME=str(self.root / "xdg"))
        self.environment.pop("PONYTAIL_DEFAULT_MODE", None)
        self.environment.pop("CODEX_HOME", None)
        self.environment.pop("AIRULES_HOST_HOME", None)
        self.metadata = {"data": [{"cwd": str(self.project), "hooks": [
            {"pluginId": "ponytail@ponytail", "eventName": name, "enabled": True,
             "trustStatus": "trusted", "currentHash": "native-hash-" + name} for name in ("sessionStart", "userPromptSubmit", "subagentStart")], "warnings": [], "errors": []}]}
        self.commands, self.processes = [], []
        self.requests = self.root / "rpc-requests.jsonl"
        self.server_mode = "normal"
        self.list_timeout = False
        self.transport = types.SimpleNamespace(run=self.native, Popen=self.spawn,
                                              PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
                                              TimeoutExpired=subprocess.TimeoutExpired)

    def tearDown(self):
        for process in self.processes:
            self.assertIsNotNone(process.poll(), "The helper left its app-server process running")

    def native(self, command, **kwargs):
        self.commands.append((command, dict(kwargs["env"])))
        self.assertEqual(kwargs["env"].get("HOME"), self.environment.get("HOME"))
        self.assertEqual(kwargs["env"].get("CODEX_HOME"), str(self.codex_home))
        if command[0] == "node":
            return subprocess.run(command, **kwargs)
        if command[0] == "git":
            self.assertEqual(command[1:], ["ls-remote", "--exit-code", ponytail.OFFICIAL_REPOSITORY + ".git", "refs/heads/main"])
            return subprocess.CompletedProcess(command, 0, self.current + "\trefs/heads/main\n", "")
        self.assertEqual(command[0], "codex")
        if command[1:] == ["plugin", "list", "--json", "--marketplace", "ponytail", "--available"]:
            if self.list_timeout:
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
            content = {"installed": [self.plugin] if self.plugin_installed else [], "available": []}
            return subprocess.CompletedProcess(command, 0, json.dumps(content), "")
        if command[1:] == ["plugin", "marketplace", "add", "DietrichGebert/ponytail"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        self.assertEqual(command[1:], ["plugin", "add", "ponytail@ponytail"])
        self.plugin_installed = True
        return subprocess.CompletedProcess(command, 0, "", "")

    def spawn(self, command, **kwargs):
        self.assertEqual(command, ["codex", "app-server", "--stdio"])
        self.assertEqual(kwargs["env"].get("HOME"), self.environment.get("HOME"))
        self.assertEqual(kwargs["env"].get("CODEX_HOME"), str(self.codex_home))
        process = subprocess.Popen([sys.executable, "-u", "-c", SERVER, str(self.requests),
                                    json.dumps(self.metadata), self.server_mode, json.dumps(self.settings)], **kwargs)
        self.processes.append(process)
        return process

    def cli(self, operation="setup", *options, explicit_home=True):
        output = io.StringIO()
        with patch.dict(os.environ, self.environment, clear=True), patch.object(ponytail, "subprocess", self.transport), \
                patch.dict(ponytail.rpc.__globals__, {"subprocess": self.transport}), contextlib.redirect_stdout(output):
            home = ["--codex-home", str(self.codex_home)] if explicit_home else []
            code = ponytail.main([operation, *home, "--cwd", str(self.project), *options])
        return code, json.loads(output.getvalue())

    def test_project_copy_never_installs_or_caches_a_plugin(self):
        before = self.config.read_bytes()
        with patch.object(ponytail, "PROJECT_INSTALL", True), patch.object(ponytail, "SCRIPTS", self.project / "scripts"):
            code, report = self.cli("setup")
            self.assertEqual(code, 1, report)
            self.assertIn("项目安装", report["problems"][0])
            self.assertFalse(self.commands)
            self.plugin_installed = False
            for args in (("auto",), ("doctor", "--lw"), ("use", "--skill", "ponytail")):
                code, report = self.cli(*args)
                self.assertEqual(code, 1, report)
                self.assertEqual(report["enhancement"], "unavailable")
                self.assertNotIn("text", report["skill"])
            self.assertFalse(self.resource.parent.exists())
            self.download.assert_not_called()
            self.assertEqual(self.config.read_bytes(), before)
            self.assertTrue(all(cmd[:3] == ["codex", "plugin", "list"] for cmd, _ in self.commands))

    def test_project_uses_its_verified_texts_only_on_request(self):
        self.plugin_installed = False
        self.config.unlink()
        self.source["store_bundle"](self.project / "assets/ponytail.json", self.current, self.texts)
        with patch.object(ponytail, "PROJECT_INSTALL", True), patch.object(ponytail, "SCRIPTS", self.project / "scripts"):
            for args in (("auto",), ("doctor", "--lw"), ("use", "--skill", "ponytail-review")):
                code, report = self.cli(*args)
                self.assertEqual(code, 0, report)
                self.assertEqual(report["resource"]["kind"], "bundled")
                self.assertEqual(report["hooks"]["status"], "not_registered")
                self.assertEqual(report["plugin"]["status"], "missing")
                self.assertEqual(report["default_mode"]["effective"], "full")
                if args[0] == "use":
                    self.assertIn("ponytail-review body", report["skill"]["text"])
                else:
                    self.assertEqual(report["skill"]["status"], "not_read")
            for enabled in (False, True):
                self.settings = {"plugins": {ponytail.PLUGIN_ID: {"enabled": enabled}}}
                code, report = self.cli("use", "--skill", "ponytail")
                self.assertEqual(code, int(enabled), report)
                self.assertNotIn("text", report["skill"])
        self.assertFalse(self.resource.parent.exists())
        self.assertFalse(self.config.exists())
        self.download.assert_not_called()
        self.assertTrue(all(cmd[:3] == ["codex", "plugin", "list"] for cmd, _ in self.commands))

    def test_invalid_project_texts_are_not_used_or_fetched(self):
        self.plugin_installed = False
        target = self.project / "assets/ponytail.json"
        self.source["store_bundle"](target, self.current, self.texts)
        target.write_text(target.read_text(encoding="utf-8").replace("body", "edited"), encoding="utf-8")
        with patch.object(ponytail, "PROJECT_INSTALL", True), patch.object(ponytail, "SCRIPTS", self.project / "scripts"):
            code, report = self.cli("use", "--skill", "ponytail")
            self.assertEqual(code, 1, report)
            self.assertIn("Unverified", report["problems"][0])
            self.assertEqual(report["enhancement"], "unavailable")
            self.assertNotIn("text", report["skill"])
            self.assertIn("重装", report["next_step"])
        self.download.assert_not_called()
        self.assertFalse(self.resource.parent.exists())

    def test_explicit_off_precedes_an_unreadable_settings_path(self):
        self.environment["XDG_CONFIG_HOME"] = str(self.config)  # A file, not a directory.
        with patch.object(ponytail, "PROJECT_INSTALL", True):
            for origin in ("session", "environment"):
                if origin == "environment":
                    self.environment["PONYTAIL_DEFAULT_MODE"] = "off"
                args = ["--session-mode", "off"] if origin == "session" else []
                code, report = self.cli("doctor", *args)
                self.assertEqual(code, 0, report)
                self.assertEqual(report["default_mode"]["source"], origin)
                self.assertEqual(report["enhancement"], "disabled")
            self.assertFalse(self.commands)

    def test_disabled_project_plugin_requires_no_host_rpc(self):
        self.plugin["enabled"] = False
        with patch.object(ponytail, "PROJECT_INSTALL", True), patch.object(ponytail, "checked_config") as config:
            config.side_effect = ValueError("Codex session verification unavailable")
            code, report = self.cli("doctor")
            self.assertEqual(code, 0, report)
            self.assertEqual(report["enhancement"], "disabled")
            self.assertEqual(report["skill"], {"status": "not_read"})
            config.assert_not_called()

    def test_project_copy_only_reads_existing_plugin_and_respects_disablement(self):
        with patch.object(ponytail, "PROJECT_INSTALL", True):
            self.resource.parent.mkdir()
            backup = self.resource.with_name("ponytail-previous.json")
            backup.write_text("do not touch", encoding="utf-8")
            for args in (("auto",), ("use", "--skill", "ponytail")):
                code, report = self.cli(*args)
                self.assertEqual(code, 0, report)
                self.assertEqual(report["resource"]["kind"], "native")
            self.plugin["enabled"] = False
            code, report = self.cli("use", "--skill", "ponytail")
            self.assertEqual(code, 0, report)
            self.assertEqual(report["enhancement"], "disabled")
            self.assertNotIn("text", report["skill"])
            self.assertEqual(backup.read_text(encoding="utf-8"), "do not touch")
            self.assertTrue(all(cmd[:3] == ["codex", "plugin", "list"] for cmd, _ in self.commands))

    def test_unavailable_native_command_keeps_a_json_diagnostic_on_limited_console(self):
        cwd = self.root / "Café"
        cwd.mkdir()
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "doctor", "--cwd", str(cwd),
                                 "--codex-home", str(self.codex_home)], cwd=cwd, capture_output=True,
                                env={**os.environ, "PATH": str(self.root / "empty-path"), "PYTHONIOENCODING": "cp1252:strict"})
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout.decode("utf-8"))
        self.assertEqual(Path(report["cwd"]), cwd)
        self.assertFalse(report["configuration_ready"])
        self.assertTrue(report["problems"])

    def test_inherited_relative_codex_home_keeps_same_cache_for_rpc_in_another_cwd(self):
        invocation = self.root / "invocation"
        invocation.mkdir()
        previous = Path.cwd()
        try:
            os.chdir(invocation)
            self.environment["CODEX_HOME"] = os.path.relpath(self.codex_home, invocation)
            code, report = self.cli("doctor", "--default", "lite", explicit_home=False)
        finally:
            os.chdir(previous)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["codex_home"], str(self.codex_home))

    def test_relative_install_doctor_and_use_share_only_the_calling_projects_cache(self):
        self.plugin_installed = False
        user, project, other = self.root / "user", self.project, self.root / "ordinary"
        for root, mode in ((user, "off"), (project, "lite"), (other, "ultra")):
            (root / ".codex").mkdir(parents=True)
            (root / ".codex/config.toml").write_bytes(b'model = "keep"\n')
            config = root / ".config/ponytail/config.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"defaultMode": mode, "quietStartup": True}), encoding="utf-8")

        def snapshot():
            return {p: p.read_bytes() for root in (user, project, other) for p in root.rglob("*") if p.is_file()}

        before = snapshot()
        self.environment.update(HOME=str(user), USERPROFILE=str(user), CODEX_HOME=".codex",
                                XDG_CONFIG_HOME=".config", PYTHONDONTWRITEBYTECODE="1")
        self.codex_home = self.project / ".codex"
        target = self.codex_home / "lite-workflow/ponytail.json"
        previous = Path.cwd()
        try:
            os.chdir(self.project)
            for args in (("auto",), ("auto",), ("doctor", "--lw"), ("use", "--skill", "ponytail")):
                code, report = self.cli(*args, explicit_home=False)
                self.assertEqual(code, 0, report)
                self.assertEqual(report["codex_home"], str(self.codex_home))
                self.assertEqual(report["resource"]["path"], str(target))
                self.assertEqual(report["default_mode"]["effective"], "lite")
            self.assertEqual(report["skill"]["status"], "read")
            self.project = other
            self.codex_home = other / ".codex"
            os.chdir(other)
            for args in (("doctor", "--lw"), ("use", "--skill", "ponytail")):
                code, report = self.cli(*args, explicit_home=False)
                self.assertEqual(code, 1, report)
                self.assertEqual(report["default_mode"]["effective"], "ultra")
                self.assertNotIn("text", report["skill"])
        finally:
            os.chdir(previous)
        self.download.assert_called_once()
        self.assertEqual(snapshot(), {**before, target: target.read_bytes()})

    def test_setup_reuses_official_plugin_preserves_settings_and_explicit_session_mode(self):
        for _ in range(2):
            code, report = self.cli()
            self.assertEqual(code, 0, report)
            self.assertTrue(report["configuration_ready"])
            self.assertFalse(report["fresh_session_verified"])
            self.assertNotIn("business_pass", report)
        self.assertEqual(json.loads(self.config.read_text()), {"defaultMode": "full", "quietStartup": True, "other": {"keep": 1}})
        self.assertEqual(self.session.read_text(), '{"mode":"ultra"}')
        self.assertFalse(any(command[0:3] == ["codex", "plugin", "add"] for command, _ in self.commands))
        self.assertFalse(any("marketplace" in command and "add" in command for command, _ in self.commands))

    def test_missing_plugin_uses_only_official_native_install_commands(self):
        self.plugin_installed = False
        code, report = self.cli()
        self.assertEqual(code, 0, report)
        actions = [command for command, _ in self.commands if command[:2] == ["codex", "plugin"]]
        self.assertEqual(actions, [
            ["codex", "plugin", "list", "--json", "--marketplace", "ponytail", "--available"],
            ["codex", "plugin", "marketplace", "add", "DietrichGebert/ponytail"],
            ["codex", "plugin", "add", "ponytail@ponytail"],
            ["codex", "plugin", "list", "--json", "--marketplace", "ponytail", "--available"]])

    def test_doctor_reports_missing_plugin_without_installing(self):
        self.plugin_installed = False
        before = self.config.read_bytes()
        code, report = self.cli("doctor")
        self.assertEqual(code, 1)
        self.assertEqual(report["plugin"]["status"], "missing")
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(len(self.commands), 1)
        self.assertFalse(self.processes)

    def test_nonofficial_source_is_rejected_before_loading_code_or_changing_settings(self):
        self.plugin["source"]["url"] = "https://github.com/someone/ponytail.git"
        before = self.config.read_bytes()
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertIn("official", " ".join(report["problems"]))
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(len(self.commands), 1)

    def test_cached_native_manifest_must_match_the_official_plugin(self):
        data = json.loads(self.manifest.read_text())
        data["repository"] = "https://github.com/someone/fork"
        self.manifest.write_text(json.dumps(data), encoding="utf-8")
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertIn("manifest", " ".join(report["problems"]))
        self.assertEqual(len(self.commands), 1)

    def test_disabled_official_plugin_is_preserved_and_reported(self):
        self.plugin["enabled"] = False
        before = self.config.read_bytes()
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertEqual(report["plugin"]["status"], "installed")
        self.assertFalse(report["plugin"]["enabled"])
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(len(self.commands), 1)

    def test_environment_override_is_not_removed_or_mistaken_for_full(self):
        self.environment["PONYTAIL_DEFAULT_MODE"] = " LiTe "
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertEqual(report["default_mode"]["effective"], "lite")
        self.assertFalse(report["default_mode"]["matches"])
        self.assertEqual(json.loads(self.config.read_text())["defaultMode"], "full")
        self.assertEqual(self.environment["PONYTAIL_DEFAULT_MODE"], " LiTe ")
        self.assertEqual(report["default_mode"]["environment_override"], "lite")
        self.assertEqual(report["default_mode"]["source"], "environment")
        self.assertFalse(report["default_mode"]["environment_ignored"])
        self.assertIn("resolved lite from PONYTAIL_DEFAULT_MODE", " ".join(report["problems"]))
        self.assertIn("Set PONYTAIL_DEFAULT_MODE to full", report["next_step"])

    def test_doctor_does_not_rewrite_the_shared_default(self):
        before = self.config.read_bytes()
        code, report = self.cli("doctor")
        self.assertEqual(code, 1)
        self.assertEqual(report["default_mode"]["effective"], "lite")
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(report["hooks"]["status"], "trusted")
        self.assertIsNone(report["default_mode"]["environment_override"])
        self.assertEqual(report["default_mode"]["source"], "config_file")
        self.assertFalse(report["default_mode"]["environment_ignored"])
        self.assertIn(str(self.config), " ".join(report["problems"]))
        self.assertIn("setup --default full", report["next_step"])
        self.assertIn("doctor --default lite", report["next_step"])

    def test_ignored_environment_value_does_not_hide_shared_configuration(self):
        for value in ("review", "invalid", ""):
            with self.subTest(environment=value):
                self.environment["PONYTAIL_DEFAULT_MODE"] = value
                code, report = self.cli("doctor")
                self.assertEqual(code, 1)
                self.assertIsNone(report["default_mode"]["environment_override"])
                self.assertEqual(report["default_mode"]["source"], "config_file")
                self.assertTrue(report["default_mode"]["environment_ignored"])
                self.assertEqual(report["default_mode"]["effective"], "lite")
                self.assertIn(str(self.config), " ".join(report["problems"]))
                self.assertNotIn("PONYTAIL_DEFAULT_MODE", report["next_step"])

    def test_missing_or_invalid_file_resolves_to_builtin_default_without_writing(self):
        for content in (None, b'{"defaultMode":"review"}', b'{"defaultMode": unfinished'):
            with self.subTest(content=content):
                if content is None:
                    self.config.unlink()
                else:
                    self.config.write_bytes(content)
                code, report = self.cli("doctor")
                self.assertEqual(code, 0, report)
                self.assertEqual(report["default_mode"]["effective"], "full")
                self.assertEqual(report["default_mode"]["source"], "builtin_default")
                self.assertFalse(report["default_mode"]["environment_ignored"])
                self.assertEqual(self.config.read_bytes() if self.config.exists() else None, content)

    def test_bom_file_uses_the_same_normalization_as_the_upstream_resolver(self):
        content = b'\xef\xbb\xbf{"defaultMode":" LiTe "}'
        self.config.write_bytes(content)
        code, report = self.cli("doctor")
        self.assertEqual(code, 1)
        self.assertEqual(report["default_mode"]["effective"], "lite")
        self.assertEqual(report["default_mode"]["source"], "config_file")
        self.assertEqual(self.config.read_bytes(), content)

    def test_invalid_existing_config_is_preserved(self):
        self.config.write_bytes(b'{"keep": unfinished')
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertFalse(report["configuration_ready"])
        self.assertEqual(self.config.read_bytes(), b'{"keep": unfinished')

    def test_untrusted_or_modified_hooks_require_native_review(self):
        for status in ("untrusted", "modified"):
            with self.subTest(status=status):
                self.metadata["data"][0]["hooks"][0].update(trustStatus=status)
                code, report = self.cli()
                self.assertEqual(code, 1)
                self.assertEqual(report["hooks"]["status"], "review_required")
                self.assertIn("startup hook review", " ".join(report["problems"]))
                self.assertIn("/hooks", report["next_step"])
                self.assertIn("Review hooks", report["next_step"])
                self.assertIn("startup", report["next_step"])

    def test_trusted_but_disabled_hooks_need_enablement_not_first_trust(self):
        for status in ("trusted", "managed"):
            with self.subTest(status=status):
                self.metadata["data"][0]["hooks"][0].update(trustStatus=status, enabled=False)
                code, report = self.cli()
                self.assertEqual(code, 1)
                self.assertEqual(report["hooks"]["status"], "disabled")
                self.assertFalse(report["configuration_ready"])
                self.assertIn("are disabled: sessionStart", " ".join(report["problems"]))
                self.assertNotIn("startup hook review", " ".join(report["problems"]))
                self.assertIn("/hooks", report["next_step"])
                self.assertIn("enable", report["next_step"])
                self.assertNotIn("Review hooks", report["next_step"])
                self.assertNotIn("startup", report["next_step"])

    def test_untrusted_and_disabled_hooks_report_both_required_actions(self):
        self.metadata["data"][0]["hooks"][0].update(trustStatus="modified")
        self.metadata["data"][0]["hooks"][1].update(enabled=False)
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertEqual(report["hooks"]["status"], "review_required")
        self.assertIn("startup hook review: sessionStart", " ".join(report["problems"]))
        self.assertIn("are disabled: userPromptSubmit", " ".join(report["problems"]))
        self.assertIn("Review hooks", report["next_step"])
        self.assertIn("native /hooks controls", report["next_step"])

    def test_fresh_default_and_untrusted_hooks_require_only_native_review(self):
        self.config.unlink()
        for hook in self.metadata["data"][0]["hooks"]:
            hook["trustStatus"] = "untrusted"
        code, report = self.cli("doctor")
        self.assertEqual(code, 1)
        self.assertEqual(report["default_mode"]["effective"], "full")
        self.assertTrue(report["default_mode"]["matches"])
        self.assertEqual(report["default_mode"]["source"], "builtin_default")
        self.assertFalse(report["configuration_ready"])
        self.assertFalse(report["fresh_session_verified"])
        self.assertIn("/hooks", report["next_step"])
        self.assertIn("Review hooks", report["next_step"])
        self.assertNotIn("setup", report["next_step"])
        self.assertFalse(self.config.exists())

    def test_missing_lifecycle_hook_cannot_pass(self):
        self.metadata["data"][0]["hooks"].pop()
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertEqual(report["hooks"]["missing_events"], ["subagentStart"])
        self.assertIn("subagentStart", " ".join(report["problems"]))
        self.assertIn("/hooks", report["next_step"])

    def test_native_loading_errors_block_ready_even_with_three_trusted_hooks(self):
        error = {"path": str(self.cache / "hooks/native.json"), "message": "Hook command could not be loaded"}
        self.metadata["data"][0].update(errors=[error], warnings=["Unrelated hook deprecation"])
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertFalse(report["configuration_ready"])
        self.assertEqual(report["hooks"]["errors"], [error])
        self.assertEqual(len(report["hooks"]["events"]), 3)
        self.assertIn(error["message"], " ".join(report["problems"]))
        self.metadata["data"][0]["errors"] = []
        code, report = self.cli()
        self.assertEqual(code, 0, report)
        self.assertEqual(report["hooks"]["warnings"], ["Unrelated hook deprecation"])

    def test_metadata_inspection_never_calls_a_model_or_a_trust_write(self):
        code, report = self.cli()
        self.assertEqual(code, 0, report)
        requests = [json.loads(line) for line in self.requests.read_text().splitlines()]
        self.assertEqual([item["method"] for item in requests], ["initialize", "initialized", "hooks/list"])
        self.assertEqual(requests[-1]["params"], {"cwds": [str(self.project)]})
        self.assertEqual(requests[0]["params"]["capabilities"], {"experimentalApi": True, "requestAttestation": False})
        self.assertFalse(report["fresh_session_verified"])

    def test_hanging_app_server_is_stopped_and_reported(self):
        self.server_mode = "hang"
        # Test the RPC deadline independently of Node process startup time.
        with patch.object(ponytail, "default_mode", return_value={"matches": True}):
            code, report = self.cli("doctor", "--timeout", "0.1")
        self.assertEqual(code, 1)
        self.assertIn("timed out", " ".join(report["problems"]))
        self.assertFalse(report["fresh_session_verified"])
        self.assertTrue(self.processes)
        self.assertTrue(all(process.poll() is not None for process in self.processes))

    def test_native_command_timeout_does_not_start_app_server(self):
        self.list_timeout = True
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertIn("timed out", " ".join(report["problems"]))
        self.assertFalse(self.processes)

    def test_auto_installs_once_outside_discovery_and_only_use_returns_scoped_text(self):
        self.plugin_installed = False
        self.config.unlink()
        for operation in (("auto",), ("auto",), ("doctor", "--lw")):
            code, report = self.cli(*operation)
            self.assertEqual(code, 0, report)
            self.assertEqual(report["resource"]["kind"], "private")
            self.assertEqual(report["default_mode"]["effective"], "full")
            self.assertEqual(report["hooks"]["status"], "not_registered")
            self.assertEqual(report["skill"], {"status": "not_read"})
        self.download.assert_called_once()
        self.assertTrue(self.resource.is_file())
        self.assertFalse(self.config.exists())
        self.assertFalse(list(self.resource.parent.rglob("SKILL.md")))
        self.assertFalse(any("add" in cmd or cmd[0] == "node" for cmd, _ in self.commands))
        for name in self.texts:
            code, report = self.cli("use", "--skill", name, "--session-mode", "lite")
            self.assertEqual(code, 0, report)
            skill = report["skill"]
            self.assertEqual(skill["name"], name)
            self.assertIn(name + " body", skill["text"])
            self.assertNotIn("Active for the whole session", skill["text"])
            self.assertNotIn("**full**", skill["text"])
            self.assertNotIn("name:", skill["text"])
            self.assertEqual(report["hook_injection"], "not_observed")

    def test_verified_same_version_snapshot_does_not_upgrade_or_grant_hook_trust(self):
        alternate = "5cc61361772831d090f2f4c37129580d3be692ff"
        release = self.source["RELEASES"][alternate]
        pinned = self.source["RELEASES"][self.current]
        self.assertEqual(release[0], pinned[0])
        self.assertNotEqual(release[1], pinned[1])
        target = self.cache / "hooks/ponytail-band-import.js"
        target.write_bytes(b"alternate official snapshot\n")
        files = {name: (self.cache / name).read_bytes().decode() for name in self.source["NATIVE_FILES"]}
        self.source["RELEASES"][alternate] = (release[0], self.source["digest"](files), pinned[2])
        self.metadata["data"][0]["hooks"][0].update(trustStatus="modified")
        for args in (("doctor", "--lw"), ("auto",), ("use", "--skill", "ponytail")):
            code, report = self.cli(*args)
            self.assertEqual(code, 0, report)
            self.assertEqual(report["plugin"]["verified_commit"], alternate)
            self.assertEqual(report["hooks"]["status"], "review_required")
            self.assertTrue(report["warnings"])
            self.assertEqual(report["hook_injection"], "not_observed")
        self.assertFalse(any("upgrade" in command for command, _ in self.commands))
        self.download.assert_not_called()
        target.write_bytes(b"unrecognized change\n")
        code, report = self.cli("use", "--skill", "ponytail")
        self.assertEqual(code, 1)
        self.assertNotIn("text", report["skill"])

    def test_private_download_integrity_interruption_and_recovery(self):
        self.plugin_installed = False
        self.download.side_effect = OSError("offline")
        for args in (("auto",), ("doctor", "--lw"), ("use", "--skill", "ponytail")):
            code, report = self.cli(*args)
            self.assertEqual(code, 1)
            self.assertIn("ponytail.py doctor --lw", report["next_step"])
            self.assertNotIn("text", report["skill"])
        self.assertFalse(self.resource.exists())
        self.download.side_effect = None
        self.download.return_value = {**self.texts, "ponytail": "tampered"}
        self.assertEqual(self.cli("auto")[0], 1)
        self.assertFalse(self.resource.exists())
        self.download.return_value = self.texts
        old = "0" * 40
        old_skills = {**self.texts, "ponytail": "older verified text"}
        self.source["RELEASES"][old] = ("5.3.3", "unused", self.source["digest"](old_skills))
        self.resource.parent.mkdir()
        before = json.dumps({"commit": old, "skills": old_skills})
        self.resource.write_text(before)
        with patch.object(os, "replace", side_effect=OSError("interrupted")):
            self.assertEqual(self.cli("auto")[0], 1)
        self.assertEqual(self.resource.read_text(), before)
        self.assertEqual(list(self.resource.parent.iterdir()), [self.resource])
        self.assertEqual(self.cli("doctor", "--lw")[0], 1)
        code, report = self.cli("use", "--skill", "ponytail")
        self.assertEqual(code, 0, report)
        self.assertIn("older verified text", report["skill"]["text"])
        self.assertTrue(report["warnings"])
        self.assertEqual(self.cli("auto")[0], 0)
        self.assertEqual(json.loads(self.resource.read_text())["commit"], self.current)
        self.assertEqual(self.cli("doctor", "--lw")[0], 0)

    def native_upgrade(self, failure):
        self.settings["marketplaces"] = {"ponytail": {"source_type": "git", "source": ponytail.OFFICIAL_REPOSITORY}}
        self.plugin["version"] = "5.3.3"
        previous = self.cache.with_name("5.3.3")
        shutil.copytree(self.cache, previous)
        old = {**self.texts, "ponytail": "previous official text"}
        (previous / "skills/ponytail/SKILL.md").write_bytes(old["ponytail"].encode())
        self.source["RELEASES"]["0" * 40] = ("5.3.3", self.source["RELEASES"][self.current][1], self.source["digest"](old))

        def replace(command, **kwargs):
            if command != ["codex", "plugin", "marketplace", "upgrade", "ponytail", "--json"]:
                return self.native(command, **kwargs)
            shutil.rmtree(previous)
            self.plugin["version"] = "5.4.0"
            if failure == "timeout":
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
            if failure == "invalid":
                self.manifest.write_text("invalid")
            if failure == "missing":
                self.plugin_installed = False
            if failure == "hooks":
                self.metadata["data"][0]["errors"] = ["incomplete"]
            errors = ["incomplete"] if failure == "errors" else []
            return subprocess.CompletedProcess(command, int(failure == "exit"), json.dumps({"errors": errors}), "interrupted")

        with patch.object(self.transport, "run", new=replace):
            code, report = self.cli("auto")
        self.assertEqual(previous.exists(), failure == "snapshot")
        return code, report

    def test_project_copy_will_not_upgrade_a_verified_previous_version(self):
        with patch.object(ponytail, "PROJECT_INSTALL", True):
            code, report = self.native_upgrade("snapshot")
            self.assertEqual(code, 1)
            self.assertEqual(report["resource"]["kind"], "native")
            self.assertFalse(self.resource.parent.exists())
            self.assertEqual(self.plugin["version"], "5.3.3")
            self.assertTrue(all(cmd[:3] == ["codex", "plugin", "list"] for cmd, _ in self.commands))

    def test_native_upgrade_stops_before_replacement_if_snapshot_cannot_be_saved(self):
        with patch.object(os, "replace", side_effect=OSError("snapshot interrupted")):
            code, report = self.native_upgrade("snapshot")
        self.assertEqual(code, 1, report)
        self.assertIn("snapshot interrupted", report["problems"])
        code, report = self.cli("use", "--skill", "ponytail")
        self.assertEqual(code, 0, report)
        self.assertEqual(report["resource"]["kind"], "native")
        self.assertIn("previous official text", report["skill"]["text"])

    def test_failed_native_upgrade_retains_verified_text_until_confirmed_recovery(self):
        # Keep this failure matrix in-process. The other recovery test uses the stdio fixture.
        def reply(method, params):
            return {"config/read": {"config": self.settings}, "hooks/list": self.metadata}[method]

        fixture = patch.dict(ponytail.rpc.__globals__, {"session": lambda *_: contextlib.nullcontext(reply)})
        fixture.start()
        self.addCleanup(fixture.stop)
        manifest = self.manifest.read_bytes()
        config = self.config.read_bytes()
        self.resource.parent.mkdir()
        private = json.dumps({"commit": self.current, "skills": self.texts})
        self.resource.write_text(private)
        for failure in ("exit", "errors", "timeout", "invalid", "missing", "hooks"):
            with self.subTest(failure=failure):
                code, report = self.native_upgrade(failure)
                self.assertEqual(code, 1, report)
                self.assertTrue(report["problems"])
                self.assertFalse(report["configuration_ready"])
                backup = Path(report["fallback"]["path"])
                self.assertTrue(backup.is_file())
                self.assertEqual(self.cli("doctor", "--lw")[0], 1)
                code, report = self.cli("use", "--skill", "ponytail")
                self.assertEqual(code, 0, report)
                self.assertEqual(report["resource"]["kind"], "native_backup")
                self.assertEqual(report["resource"]["version"], "5.3.3")
                self.assertIn("previous official text", report["skill"]["text"])
                self.assertTrue(report["warnings"])
                self.assertFalse(report["fresh_session_verified"])
                self.plugin_installed = True
                self.manifest.write_bytes(manifest)
                self.metadata["data"][0]["errors"] = []
                self.assertEqual(self.native_upgrade(None)[0], 0)
                self.assertFalse(backup.exists())
                self.assertEqual(self.cli("doctor", "--lw")[0], 0)
                code, report = self.cli("use", "--skill", "ponytail")
                self.assertEqual(code, 0, report)
                self.assertEqual(report["resource"]["version"], "5.4.0")
                self.assertIn("ponytail body", report["skill"]["text"])
        self.assertEqual(self.config.read_bytes(), config)
        self.assertEqual(self.resource.read_text(), private)
        self.download.assert_not_called()

    def test_native_recovery_rechecks_source_preference_hooks_and_old_text(self):
        self.assertEqual(self.native_upgrade("exit")[0], 1)
        use = ("use", "--skill", "ponytail")
        code, report = self.cli(*use)
        self.assertEqual(code, 0, report)
        backup = Path(report["resource"]["path"])
        self.assertEqual(self.cli(*use, "--session-mode", "off")[1]["enhancement"], "disabled")
        self.plugin["enabled"] = False
        self.assertEqual(self.cli(*use)[1]["enhancement"], "disabled")
        self.plugin["enabled"] = True
        hooks = self.metadata["data"][0]["hooks"]
        hooks[0]["enabled"] = False
        self.assertEqual(self.cli(*use)[1]["enhancement"], "disabled")
        hooks[0]["enabled"] = True
        self.plugin["source"]["url"] = "https://example.invalid/fork"
        self.assertEqual(self.cli(*use)[0], 1)
        self.plugin["source"]["url"] = ponytail.OFFICIAL_REPOSITORY
        backup.write_text(backup.read_text().replace("previous official text", "UNTRUSTED"))
        code, report = self.cli(*use)
        self.assertEqual(code, 1)
        self.assertNotIn("text", report["skill"])

    def test_untrusted_private_cache_or_link_never_exposes_or_overwrites_text(self):
        self.plugin_installed = False
        self.resource.parent.mkdir()
        tampered = json.dumps({"commit": self.current, "skills": {**self.texts, "ponytail": "UNTRUSTED"}})
        self.resource.write_text(tampered)
        for args in (("auto",), ("doctor", "--lw"), ("use", "--skill", "ponytail")):
            code, report = self.cli(*args)
            self.assertEqual(code, 1)
            self.assertNotIn("UNTRUSTED", json.dumps(report))
        self.assertEqual(self.resource.read_text(), tampered)
        self.resource.unlink()
        before = self.config.read_bytes()
        try:
            self.resource.symlink_to(self.config)
        except OSError as error:
            if getattr(error, "winerror", None) == 1314:
                self.skipTest("Windows symlink privilege unavailable")
            raise
        self.assertEqual(self.cli("auto")[0], 1)
        self.assertEqual(self.config.read_bytes(), before)
        self.download.assert_not_called()

    def test_tampered_plugin_never_runs_javascript_or_touches_config(self):
        marker = self.root / "executed"
        (self.cache / "hooks/ponytail-config.js").write_text(f"require('fs').writeFileSync({json.dumps(str(marker))}, 'bad')")
        before = self.config.read_bytes()
        for args in (("auto",), ("setup",), ("doctor",), ("use", "--skill", "ponytail")):
            code, report = self.cli(*args)
            self.assertEqual(code, 1)
            self.assertNotIn("text", report["skill"])
        self.assertFalse(marker.exists())
        self.assertFalse(any(cmd[0] == "node" or "upgrade" in cmd for cmd, _ in self.commands))
        self.assertEqual(self.config.read_bytes(), before)
        self.download.assert_not_called()

    def test_marketplace_conflict_prevents_native_and_private_installation(self):
        self.plugin["marketplaceSource"]["source"] = "https://example.invalid/ponytail.git"
        self.assertEqual(self.cli("auto")[0], 1)
        self.plugin_installed = False
        self.settings["marketplaces"] = {"ponytail": {"source_type": "local", "source": "/untrusted"}}
        for args in (("auto",), ("setup",), ("doctor", "--lw"), ("use", "--skill", "ponytail-review")):
            code, report = self.cli(*args)
            self.assertEqual(code, 1)
            self.assertIn("official", " ".join(report["problems"]))
        self.download.assert_not_called()
        self.assertFalse(any("add" in cmd or "upgrade" in cmd or cmd[0] == "node" for cmd, _ in self.commands))

    def test_native_pending_uses_text_and_honors_runtime_precedence_and_disable(self):
        self.metadata["data"][0]["hooks"][0]["trustStatus"] = "untrusted"
        before = self.config.read_bytes()
        for override, session, effective, origin in [
                ("review", [], "lite", "config_file"), (" ULTRA ", [], "ultra", "environment"),
                ("ultra", ["--session-mode", "lite"], "lite", "session"),
                ("full", ["--session-mode", "off"], "off", "session"), ("off", [], "off", "environment")]:
            self.environment["PONYTAIL_DEFAULT_MODE"] = override
            code, report = self.cli("use", "--skill", "ponytail", *session)
            self.assertEqual(code, 0, report)
            self.assertEqual(report["default_mode"]["effective"], effective)
            self.assertEqual(report["default_mode"]["source"], origin)
            if effective == "off":
                self.assertEqual(report["enhancement"], "disabled")
                self.assertNotIn("text", report["skill"])
            else:
                self.assertEqual(report["hooks"]["status"], "review_required")
                self.assertTrue(report["warnings"])
                self.assertIn("ponytail body", report["skill"]["text"])
                self.assertEqual(report["hook_injection"], "not_observed")
        self.environment.pop("PONYTAIL_DEFAULT_MODE")
        self.plugin["enabled"] = False
        self.assertEqual(self.cli("auto")[1]["enhancement"], "disabled")
        self.plugin["enabled"] = True
        self.metadata["data"][0]["hooks"][0]["enabled"] = False
        self.assertEqual(self.cli("use", "--skill", "ponytail")[1]["enhancement"], "disabled")
        self.plugin_installed = False
        self.settings["plugins"] = {ponytail.PLUGIN_ID: {"enabled": False}}
        self.assertEqual(self.cli("auto")[1]["enhancement"], "disabled")
        self.assertEqual(self.config.read_bytes(), before)
        self.download.assert_not_called()
        self.assertFalse(any(cmd[0] == "node" for cmd, _ in self.commands))


if __name__ == "__main__":
    unittest.main()
