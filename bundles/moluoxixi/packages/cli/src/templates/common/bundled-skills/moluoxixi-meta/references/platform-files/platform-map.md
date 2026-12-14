# Platform file map

| Host | Initialization flag | Project instructions | Skills | Roles | Hooks |
| --- | --- | --- | --- | --- | --- |
| Claude Code | `--claude` | `CLAUDE.md` | `.claude/skills/` | `.claude/agents/*.md` | `.claude/hooks/` and `.claude/settings.json` |
| Codex | `--codex` | `AGENTS.md` | `.agents/skills/` | `.codex/agents/*.toml` | `.codex/hooks/` and `.codex/hooks.json` |

Check which platforms were selected before changing files. The workflow,
tasks and project knowledge under `.moluoxixi/` are shared. Keep platform
settings separate and preserve user additions. Verify the generated files
against the project manifest and exercise the affected hook after a change.
