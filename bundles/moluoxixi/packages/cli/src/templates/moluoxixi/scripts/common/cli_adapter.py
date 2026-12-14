"""Project-local command and agent paths for supported hosts."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Platform = Literal["claude", "codex"]


@dataclass
class CLIAdapter:
    platform: Platform

    def __post_init__(self) -> None:
        if self.platform not in ("claude", "codex"):
            raise ValueError(f"Unsupported platform: {self.platform}")

    def get_agent_name(self, agent: str) -> str:
        return agent

    @property
    def config_dir_name(self) -> str:
        return "." + self.platform

    def get_config_dir(self, project_root: Path) -> Path:
        return project_root / self.config_dir_name

    def get_agent_path(self, agent: str, project_root: Path) -> Path:
        suffix = "toml" if self.platform == "codex" else "md"
        return self.get_config_dir(project_root) / "agents" / f"{agent}.{suffix}"

    def get_commands_path(self, project_root: Path, *parts: str) -> Path:
        return self.get_config_dir(project_root) / "commands" / Path(*parts)

    def get_moluoxixi_command_path(self, name: str) -> str:
        if self.platform == "codex":
            return f".agents/skills/moluoxixi-{name}/SKILL.md"
        return f".claude/commands/moluoxixi/{name}.md"

    def get_non_interactive_env(self) -> dict[str, str]:
        return {f"{self.platform.upper()}_NON_INTERACTIVE": "1"}

    def build_run_command(
        self,
        agent: str,
        prompt: str,
        session_id: str | None = None,
        skip_permissions: bool = True,
        verbose: bool = True,
        json_output: bool = True,
    ) -> list[str]:
        if self.platform == "codex":
            return ["codex", "exec", prompt]
        mapped_agent = self.get_agent_name(agent)
        cmd = ["claude", "-p"]
        cmd.extend(["--agent", mapped_agent])

        if session_id:
            cmd.extend(["--session-id", session_id])

        if skip_permissions:
            cmd.append("--dangerously-skip-permissions")

        if json_output:
            cmd.extend(["--output-format", "stream-json"])

        if verbose:
            cmd.append("--verbose")

        cmd.append(prompt)


        return cmd

    def build_resume_command(self, session_id: str) -> list[str]:
        if self.platform == "codex":
            return ["codex", "resume", session_id]
        return ["claude", "--resume", session_id]

    def get_resume_command_str(self, session_id: str, cwd: str | None = None) -> str:
        """Get human-readable resume command string.

        Args:
            session_id: Session ID to resume
            cwd: Optional working directory to cd into

        Returns:
            Command string for display
        """
        cmd = self.build_resume_command(session_id)
        cmd_str = " ".join(cmd)

        if cwd:
            return f"cd {cwd} && {cmd_str}"
        return cmd_str


    @property
    def is_claude(self) -> bool:
        return self.platform == "claude"

    @property
    def cli_name(self) -> str:
        return self.platform

    @property
    def supports_cli_agents(self) -> bool:
        return True

    @property
    def requires_agent_definition_file(self) -> bool:
        return self.is_claude

    @property
    def supports_session_id_on_create(self) -> bool:
        return self.is_claude


def get_cli_adapter(platform: str = "claude") -> CLIAdapter:
    if platform == "codex":
        return CLIAdapter("codex")
    if platform in ("claude", "claude-code"):
        return CLIAdapter("claude")
    raise ValueError(f"Unsupported platform: {platform}")


def detect_platform(project_root: Path) -> Platform:
    selected = os.environ.get("MOLUOXIXI_PLATFORM", "").lower()
    if selected:
        return get_cli_adapter(selected).platform
    if (project_root / ".codex").is_dir() and not (project_root / ".claude").is_dir():
        return "codex"
    return "claude"


def get_cli_adapter_auto(project_root: Path) -> CLIAdapter:
    return get_cli_adapter(detect_platform(project_root))
