# /// script
# requires-python = ">=3.12"
# dependencies = ["basic-memory==1.0.0", "pyyaml==6.0.3"]
# ///
"""Run Basic Memory locally. Registration and indexing happen on first use."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import yaml


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--project", required=True, action="append")
    opts, args = parser.parse_known_args()
    if len(opts.project) != 1 or not args or args[0] not in ("tool", "mcp", "init"):
        parser.error("select one project and a tool, mcp or init operation")
    if any(a.split("=")[0] in ("--cloud", "-p", "--project") for a in args):
        parser.error("the memory project is bound locally")
    root = Path(opts.project[0]).resolve(strict=True)
    if root in (Path.home().resolve(), Path(root.anchor)) or not root.is_dir():
        parser.error("choose a project directory")
    legacy = root / ".airules/memory-superpowers"
    state = legacy if (legacy / "registration.json").is_file() else root / ".airules/local/basic-memory"
    registration = state / "registration.json"
    config = root / ".airules/config.yaml"
    if state == legacy and (root / ".moluoxixi/config.yaml").exists():
        config = root / ".moluoxixi/config.yaml"
    for target in (state, registration, state / "basic-memory", state / "unused-default", config):
        if target.resolve() != target:
            raise ValueError(f"Redirected Basic Memory path: {target}")
    settings = (yaml.safe_load(config.read_text(encoding="utf-8")) or {}) if config.exists() else {}
    settings = settings.get("basic_memory", settings.get("memory_superpowers", {}) if state == legacy else {})
    saved = json.loads(registration.read_text(encoding="utf-8")) if registration.exists() else {}
    memory = (root / settings.get("memory_path", saved.get("memory", state / "notes"))).resolve()
    if not memory.is_relative_to(root) or memory == root or memory.is_relative_to(state / "basic-memory"):
        raise ValueError("Choose a persistent Markdown directory within this project")
    top = memory.relative_to(root).parts[0]
    if top in (".git", ".agents", ".claude", ".codex") or (top == ".airules" and not memory.is_relative_to(state / "notes")):
        raise ValueError("Do not use a managed installation directory as a notebook")
    # Basic Memory writes canonical permalinks during indexing. Do not implicitly
    # enroll an existing Markdown tree just because a host started the server.
    if not saved and args != ["init"] and memory.exists() and any(memory.rglob("*.md")):
        raise ValueError("Existing notes preserved. Review Basic Memory indexing and run init explicitly.")
    identity = "airules-" + hashlib.sha256(str(root).encode()).hexdigest()[:16]
    binding = {"identity": identity, "memory": str(memory)}
    env = {key: value for key, value in os.environ.items() if not key.startswith("BASIC_MEMORY_")}
    env.update(BASIC_MEMORY_CONFIG_DIR=str(state / "basic-memory"), BASIC_MEMORY_AUTO_UPDATE="false",
               BASIC_MEMORY_HOME=str(state / "unused-default"), BASIC_MEMORY_CLOUD_MODE="false",
               BASIC_MEMORY_SEMANTIC_EMBEDDING_PROVIDER="fastembed", BASIC_MEMORY_LOGFIRE_ENABLED="false")
    command = [sys.executable, "-c", "from basic_memory.cli.main import app; app()"]
    if registration.exists():
        if saved != binding:
            raise ValueError("Existing memory binding changed. Preserve and reconcile it before reinitializing.")
    else:
        state.mkdir(parents=True, exist_ok=True)
        memory.mkdir(parents=True, exist_ok=True)
        # stdout belongs to the MCP transport.
        subprocess.run([*command, "project", "add", identity, str(memory), "--local"],
                       cwd=root, env=env, check=True, stdout=sys.stderr)
        with registration.open("x", encoding="utf-8") as stream:
            json.dump(binding, stream)
    if args == ["init"]:
        args = ["project", "index", identity]
    else:
        args += ["--project", identity]
    # subprocess quotes the Python -c argument on Windows and waits for the server.
    subprocess.run([*command, *args], cwd=root, env=env, check=True)


if __name__ == "__main__":
    main()
