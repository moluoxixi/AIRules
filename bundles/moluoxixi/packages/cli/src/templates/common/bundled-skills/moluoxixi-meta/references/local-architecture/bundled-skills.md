# Bundled skills

Moluoxixi renders each common skill into the selected project directories.
Claude Code reads `.claude/skills/<name>/SKILL.md` and Codex reads
`.agents/skills/<name>/SKILL.md`. The project keeps one shared `.moluoxixi/`
workflow and task store. Check each installed skill's supporting files when
moving or updating a skill.

## Locate a definition

1. Read the project skill entry and its referenced files.
2. Check `.moluoxixi/.template-hashes.json` for generated paths.
3. Review the selected platform's role and hook files before changing dispatch.
4. Keep local additions separate from the generated templates when upgrading.

The bundled `moluoxixi-meta` skill describes the installation.
`moluoxixi-session-insight` reads local session history on request.
`moluoxixi-channel` coordinates workers and `moluoxixi-spec-bootstrap` guides
the initial project-specific rules. Verify changes in each selected host.
