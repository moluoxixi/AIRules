#!/usr/bin/env python3
"""Prepare private LW skills or explicitly manage the official Ponytail plugin."""
import argparse
from hashlib import sha256
from http.client import HTTPException
import json
import os
from pathlib import Path
from runpy import run_path
import subprocess
import sys

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parent
PROJECT_INSTALL = SCRIPTS.parents[2].name in (".agents", ".claude") and SCRIPTS.parents[1].name == "skills"
console = run_path(str(SCRIPTS / "cli_output.py"))
source = run_path(str(SCRIPTS / "ponytail_source.py"))
rpc = run_path(str(SCRIPTS / "codex_host.py"))["rpc"]

PLUGIN_ID = "ponytail@ponytail"
OFFICIAL_REPOSITORY = "https://github.com/DietrichGebert/ponytail"
NATIVE_EVENTS = ("sessionStart", "userPromptSubmit", "subagentStart")
MODES = ("off", "lite", "full", "ultra")
RETRY = "检查官方插件和宿主设置。若项目资源缺失或损坏，请用完整包重装 LW，再运行 ponytail.py doctor --lw。基础研发和查阅仍可用。"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def native(command, environment, timeout, **options):
    completed = subprocess.run(command, env=environment, capture_output=True, **options,
                               text=True, encoding="utf-8", timeout=timeout, check=False)
    require(completed.returncode == 0,
            "Native command failed: " + " ".join(command) + ": " + completed.stderr.strip())
    return completed.stdout


def official_url(value):
    return isinstance(value, str) and value.rstrip("/").removesuffix(".git").casefold() == OFFICIAL_REPOSITORY.casefold()


def installed_plugin(environment, timeout):
    data = json.loads(native(["codex", "plugin", "list", "--json", "--marketplace", "ponytail", "--available"], environment, timeout))
    require(isinstance(data, dict), "Native plugin list is not an object")
    rows = data.get("installed")
    available = data.get("available")
    require(isinstance(rows, list) and isinstance(available, list), "Invalid native plugin list")
    require(len(rows + available) <= 1, "Conflicting Ponytail marketplace entries require native review")
    for row in rows + available:
        origin, marketplace = row.get("source", {}), row.get("marketplaceSource", {})
        require(row.get("pluginId") == PLUGIN_ID and row.get("name") == "ponytail"
                and row.get("marketplaceName") == "ponytail"
                and origin.get("source") == "git" and official_url(origin.get("url")) and origin.get("ref") == "main"
                and marketplace.get("sourceType") == "git" and official_url(marketplace.get("source")),
                "Ponytail plugin or marketplace is not from the official repository. Preserved without changes.")
    if rows:
        require(rows[0].get("installed") is True, "Native Ponytail entry is not installed")
        return rows[0]
    return None


def checked_config(cwd, environment, timeout):
    settings = rpc(cwd, "config/read", {"cwd": str(cwd)}, timeout, environment)["config"]
    market = (settings.get("marketplaces") or {}).get("ponytail")
    if market is not None:
        require(market.get("source_type") == "git" and official_url(market.get("source")),
                "Ponytail marketplace is not from the official repository. Preserved without changes.")
    return (settings.get("plugins") or {}).get(PLUGIN_ID), market


def default_mode(environment, expected=None, session=None):
    def normalized(value):
        mode = value.strip().lower() if isinstance(value, str) else None
        return mode if mode in MODES else None

    folder = environment.get("XDG_CONFIG_HOME")
    if not folder and os.name == "nt":
        folder = environment.get("APPDATA") or Path.home() / "AppData/Roaming"
    config = Path(folder or Path.home() / ".config") / "ponytail/config.json"
    override = normalized(environment.get("PONYTAIL_DEFAULT_MODE"))
    configured = None
    if not session and not override:
        try:
            data = json.loads(config.read_text(encoding="utf-8-sig"))
        except (FileNotFoundError, ValueError):
            data = {}
        configured = normalized(data.get("defaultMode")) if isinstance(data, dict) else None
    mode = session or override or configured or "full"
    return {"expected": expected, "effective": mode, "config_path": str(config),
            "source": "session" if session else "environment" if override else "config_file" if configured else "builtin_default",
            "environment_override": override, "environment_ignored": "PONYTAIL_DEFAULT_MODE" in environment and not override,
            "matches": expected is None or mode == expected}


def set_default(environment, mode, verified_module, timeout):
    config = Path(mode["config_path"])
    if config.exists():
        require(isinstance(json.loads(config.read_text(encoding="utf-8-sig")), dict),
                "Existing Ponytail configuration is not an object. Preserved without changes.")
    # Manual setup only. Execute the exact verified bytes, never require a mutable cache path.
    env = {key: value for key, value in environment.items() if key not in ("NODE_OPTIONS", "NODE_PATH")}
    script = verified_module + "\nconsole.log(module.exports.writeDefaultMode(process.argv[2]));\n"
    expected = mode["expected"]
    require(native(["node", "-", expected], env, timeout, input=script).strip() == expected,
            "Official default-mode setter rejected the requested mode")


def hook_state(metadata, cwd):
    entries = metadata.get("data")
    require(isinstance(entries, list), "Native hooks inspection did not return a data list")
    entries = [entry for entry in entries if Path(entry.get("cwd", "")).resolve() == cwd]
    require(len(entries) == 1 and isinstance(entries[0].get("hooks"), list), "Native hooks inspection did not return the requested directory")
    hooks = [hook for hook in entries[0]["hooks"] if hook.get("pluginId") == PLUGIN_ID]
    missing = [event for event in NATIVE_EVENTS if not any(hook.get("eventName") == event for hook in hooks)]
    errors = entries[0].get("errors", [])
    trusted = bool(hooks) and all(hook.get("trustStatus") in ("trusted", "managed") for hook in hooks)
    active = trusted and not missing and not errors and all(hook.get("enabled") is True for hook in hooks)
    status = "trusted" if active else "disabled" if trusted and not missing and not errors else "review_required"
    return {"status": status, "missing_events": missing,
            "errors": errors, "warnings": entries[0].get("warnings", []),
            "events": [{key: hook.get(key) for key in ("eventName", "enabled", "trustStatus", "currentHash")} for hook in hooks]}


def native_hooks(environment, cwd, timeout):
    return rpc(cwd, "hooks/list", {"cwds": [str(cwd)]}, timeout, environment)


def verified_plugin(report, home, plugin):
    root, commit, skills, config = source["verified_native"](home, plugin["version"])
    report["plugin"] = {"status": "installed", "enabled": plugin.get("enabled") is True, "version": plugin["version"],
                        "source": plugin["source"], "root": str(root), "verified_commit": commit}
    return commit, skills, config


def native_release(environment, timeout):
    # The official marketplace follows main. Never ask Codex to replace a working
    # plugin with an unknown revision or a different marketplace's snapshot.
    head = native(["git", "ls-remote", "--exit-code", OFFICIAL_REPOSITORY + ".git", "refs/heads/main"], environment, timeout)
    require(head.strip() in {commit + "\trefs/heads/main" for commit in source["CURRENT_NATIVE"]},
            "Official Ponytail main has changed. Keep the existing version and update LW's verified release list.")


def scoped_text(skill, text, mode):
    # Upstream's general Skill is session-wide. Only expose this task's level, and
    # drop discovery metadata and the session-wide activation instruction.
    body = text.split("\n---\n", 1)[-1].strip()
    if skill == "ponytail":
        body = "\n".join(line for line in body.splitlines()
                         if not line.startswith("Active for the whole session")
                         and (not line.startswith("| **") or line.startswith(f"| **{mode}**")))
    return f"仅用于当前 LW 研发任务，档位 {mode}。本任务结束或退出 LW 时停止。\n\n{body}"


def disabled_enhancement(report):
    report.update(enhancement="disabled", next_step="已按用户选择关闭，本次不加载 LW 增强。")
    return report


def lw(report, args, cwd, home, environment, plugin):
    if plugin and plugin.get("enabled") is not True:
        return disabled_enhancement(report)
    setting, market = checked_config(cwd, environment, args.timeout)
    if setting is not None and setting.get("enabled") is False:
        return disabled_enhancement(report)
    mode = report["default_mode"]
    report["enhancement"] = "unavailable"
    report["next_step"] = RETRY
    # A pending snapshot survives a killed upgrade and is separate from private installs.
    backup = home / "lite-workflow" / "ponytail-previous.json"
    retained = None if PROJECT_INSTALL else source["cached_bundle"](backup)
    use_backup = retained is not None and args.operation != "auto"
    if plugin or use_backup:
        if use_backup:
            commit, skills = retained["commit"], retained["skills"]
            require(commit not in source["CURRENT_NATIVE"], "Invalid previous Ponytail release")
        else:
            commit, skills, _ = verified_plugin(report, home, plugin)
        for attempt in range(2):
            hooks = report["hooks"] = hook_state(native_hooks(environment, cwd, args.timeout), cwd)
            if any(event["enabled"] is False for event in hooks["events"]):
                report.update(enhancement="disabled", next_step="保留用户禁用的原生钩子，不附加 LW 增强。")
                return report
            if use_backup:
                break
            require(not hooks["errors"] and not hooks["missing_events"], "Native Ponytail lifecycle events are missing or invalid")
            if PROJECT_INSTALL or commit in source["CURRENT_NATIVE"] or args.operation != "auto" or attempt:
                break
            require(market is not None, "Cannot verify the configured Ponytail marketplace for upgrade")
            native_release(environment, args.timeout)
            retained = source["store_bundle"](backup, commit, skills)
            report["fallback"] = {"path": str(backup), "commit": commit, "version": plugin["version"]}
            report["plugin"] = report["hooks"] = {"status": "not_checked"}
            result = json.loads(native(["codex", "plugin", "marketplace", "upgrade", "ponytail", "--json"], environment, args.timeout))
            require(result.get("errors") == [], "Official Ponytail upgrade failed. Check the existing version.")
            updated = installed_plugin(environment, args.timeout)
            require(updated and updated.get("enabled") is True, "Updated plugin is missing or disabled")
            commit, skills, _ = verified_plugin(report, home, updated)
        report["resource"] = ({"kind": "native_backup", "path": str(backup)} if use_backup
                              else {"kind": "native", "path": report["plugin"]["root"]})
    else:
        require(setting is None, "Codex lists Ponytail settings but no verifiable plugin. Check the native installation.")
        if PROJECT_INSTALL:
            path = SCRIPTS.parent / "assets/ponytail.json"
            bundle = source["cached_bundle"](path)
            require(bundle and bundle["commit"] == source["CURRENT"], "项目缺少当前版本的官方 Ponytail 文本。")
            commit, skills = bundle["commit"], bundle["skills"]
        else:
            path, commit, skills = source["private_resource"](home, args.operation == "auto", args.timeout)
        report["resource"] = {"kind": "bundled" if PROJECT_INSTALL else "private", "path": str(path)}
        report["hooks"] = {"status": "not_registered"}
    report["resource"].update(version=source["RELEASES"][commit][0], commit=commit)
    if commit not in source["CURRENT_NATIVE"]:
        require(args.operation == "use", "Verified previous Ponytail version retained. Upgrade pending.")
        report["warnings"].append("正在使用已核验的上一版，保留现有插件。")
    elif retained and args.operation == "auto":
        backup.unlink()
        report.pop("fallback", None)
    if report["hooks"]["status"] == "review_required":
        report["warnings"].append("原生钩子待本人在 Codex 启动时审核。仅按需读取已核验的官方 Skill 文本。")
    if args.operation == "use":
        skill = "ponytail-review" if args.skill == "ponytail" and mode["effective"] == "review" else args.skill
        report["skill"] = {"status": "read", "name": skill, "sha256": sha256(skills[skill].encode()).hexdigest(),
                           "text": scoped_text(skill, skills[skill], mode["effective"])}
    report.update(configuration_ready=True, enhancement="ready",
                  next_step="仅在 LW 研发中按需使用。已观察到同项原生注入时跳过重复加载。")
    return report


def inspect(args):
    if PROJECT_INSTALL:
        require(args.operation != "setup", "LW 项目安装不支持修改用户级 Ponytail 插件或共享设置")
        args.lw = True
    environment = dict(os.environ)
    host = environment.get("AIRULES_HOST_HOME") if args.operation == "auto" else None
    codex_home = Path(args.codex_home or host or environment.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
    environment["CODEX_HOME"] = str(codex_home)
    cwd = Path(args.cwd).expanduser().resolve(strict=True)
    require(cwd.is_dir(), "Hook inspection cwd must be a directory")
    report = {"operation": args.operation, "codex_home": str(codex_home), "cwd": str(cwd),
              "plugin": {"status": "not_checked"}, "default_mode": {"status": "not_checked"},
              "hooks": {"status": "not_checked"}, "configuration_ready": False,
              "fresh_session_verified": False, "hook_injection": "not_observed",
              "skill": {"status": "not_read"}, "warnings": [], "problems": []}
    next_steps = []
    try:
        if args.lw:
            report["default_mode"] = default_mode(environment, session=args.session_mode)
            if report["default_mode"]["effective"] == "off":
                return disabled_enhancement(report)
        plugin = installed_plugin(environment, args.timeout)
        report["plugin"] = ({"status": "installed", "enabled": plugin.get("enabled") is True, "version": plugin["version"]}
                            if plugin else {"status": "missing"})
        if args.lw:
            return lw(report, args, cwd, codex_home, environment, plugin)
        if plugin is None and args.operation == "setup":
            setting, market = checked_config(cwd, environment, args.timeout)
            require(setting is None, "Existing Ponytail settings require native review before installation.")
            native_release(environment, args.timeout)
            if market is None:
                native(["codex", "plugin", "marketplace", "add", "DietrichGebert/ponytail"], environment, args.timeout)
            native(["codex", "plugin", "add", PLUGIN_ID], environment, args.timeout)
            plugin = installed_plugin(environment, args.timeout)
        if plugin is None:
            report["problems"].append("Official Ponytail is not installed")
            report["next_step"] = f"Run setup --default {args.default} to install the official plugin."
            return report
        if plugin.get("enabled") is not True:
            report["problems"].append("Official Ponytail is disabled")
            report["next_step"] = "Review and enable Ponytail in Codex's native plugin controls, then rerun doctor."
            return report
        _, _, module = verified_plugin(report, codex_home, plugin)
        mode = default_mode(environment, args.default)
        if args.operation == "setup":
            set_default(environment, mode, module, args.timeout)
            mode = default_mode(environment, args.default)
        report["default_mode"] = mode
        if not mode["matches"]:
            difference = f"Expected {args.default}, but Ponytail resolved {mode['effective']}"
            if mode["environment_override"] is not None:
                report["problems"].append(f"{difference} from PONYTAIL_DEFAULT_MODE")
                next_steps.append(f"Set PONYTAIL_DEFAULT_MODE to {args.default} in the environment that launches Codex, "
                                  f"or unset it and run setup --default {args.default} to use the shared configuration.")
            else:
                source = f"configuration file {mode['config_path']}" if mode["source"] == "config_file" else "Ponytail's built-in default"
                report["problems"].append(f"{difference} from {source}")
                next_steps.append(f"Run setup --default {args.default} to set the shared default, "
                                  f"or doctor --default {mode['effective']} if that mode is intentional.")
        report["hooks"] = hook_state(native_hooks(environment, cwd, args.timeout), cwd)
        if report["hooks"]["errors"]:
            report["problems"].append("Native hook loading failed: " + json.dumps(report["hooks"]["errors"], ensure_ascii=False))
            next_steps.append("Resolve the reported hook loading errors, then rerun doctor with your intended --default.")
        elif report["hooks"]["missing_events"]:
            report["problems"].append("Codex did not list the required Ponytail events: " + ", ".join(report["hooks"]["missing_events"]))
            next_steps.append("Check that native hooks are enabled for this project and the official plugin is loaded. "
                              "Inspect the listed events in /hooks, then rerun doctor with your intended --default.")
        elif report["hooks"]["status"] != "trusted":
            untrusted = [event["eventName"] for event in report["hooks"]["events"]
                         if event["trustStatus"] not in ("trusted", "managed")]
            disabled = [event["eventName"] for event in report["hooks"]["events"] if event["enabled"] is not True]
            if untrusted:
                report["problems"].append("Ponytail lifecycle hooks need Codex's native startup hook review: " + ", ".join(untrusted))
                next_steps.append("Start Codex for this project and choose Review hooks on its startup prompt. "
                                  "Review, trust and enable the Ponytail commands you approve, then rerun doctor with your intended --default. "
                                  "If /hooks in an existing session disagrees with doctor, use the startup review.")
            if disabled:
                report["problems"].append("Ponytail lifecycle hooks are disabled: " + ", ".join(disabled))
                next_steps.append("Use Codex's native /hooks controls for this project to enable the listed Ponytail event commands "
                                  "you approve, then rerun doctor with your intended --default.")
        report["configuration_ready"] = not report["problems"]
    except (OSError, ValueError, AttributeError, TypeError, KeyError, RuntimeError, HTTPException, subprocess.TimeoutExpired) as error:
        report["problems"].append(str(error))
        next_steps.append(RETRY if args.lw else f"Resolve the reported failure, then rerun {args.operation} in the same environment.")
    report["next_step"] = " ".join(next_steps) or "Open a fresh Codex thread to check actual hook activation."
    return report


def main(argv=None):
    scope = ("Only explicit setup changes the shared Ponytail default. "
             "LW uses a session choice, PONYTAIL_DEFAULT_MODE, shared config, then full.")
    parser = argparse.ArgumentParser(description=__doc__, epilog=scope)
    commands = parser.add_subparsers(dest="operation", required=True)
    for operation in ("setup", "doctor", "auto", "use"):
        command = commands.add_parser(operation, epilog=scope)
        command.set_defaults(lw=operation in ("auto", "use"), session_mode=None)
        command.add_argument("--codex-home", help="Codex home passed only through the child process CODEX_HOME")
        command.add_argument("--cwd", default=str(Path.cwd()), help="Directory whose native hook settings should be inspected")
        command.add_argument("--timeout", type=float, default=15 if operation == "auto" else 30, help="Timeout per request in seconds")
        if operation in ("setup", "doctor"):
            command.add_argument("--default", choices=MODES, default="full", help="Expected native default")
        if operation == "doctor":
            command.add_argument("--lw", action="store_true", help="Inspect LW readiness without installing or changing settings")
        if operation in ("doctor", "use"):
            command.add_argument("--session-mode", choices=(*MODES, "review"), help="Explicit choice in the current LW task")
        if operation == "use":
            command.add_argument("--skill", required=True, choices=source["SKILLS"])
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")
    try:
        report = inspect(args)
    except (OSError, ValueError, RuntimeError) as error:
        report = {"configuration_ready": False, "fresh_session_verified": False, "problems": [str(error)]}
    console["print_json"](report)
    return 0 if report["configuration_ready"] or report.get("enhancement") == "disabled" else 1


if __name__ == "__main__":
    sys.exit(main())
