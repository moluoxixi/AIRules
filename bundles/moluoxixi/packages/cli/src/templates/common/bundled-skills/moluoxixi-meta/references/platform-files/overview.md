# Platform Files Overview

Moluoxixi connects the same local architecture to different AI tools. `.moluoxixi/` stores the shared runtime; platform directories store adapter files that define how each AI tool enters Moluoxixi.

When a local AI modifies Moluoxixi, it should distinguish two file categories first:

- **Shared files**: `.moluoxixi/workflow.md`, `.moluoxixi/tasks/`, `.moluoxixi/spec/`, `.moluoxixi/scripts/`.
- Project platform files live in `.claude/`, `.codex/` and `.agents/skills/`.

Platform files do not store business state. They let the corresponding AI tool read Moluoxixi state, call Moluoxixi scripts, and load Moluoxixi skills/agents/hooks.

## Platform File Categories

| Category | Common paths | Purpose |
| --- | --- | --- |

## Three Platform Integration Modes

### 1. Hook / Extension Driven

These platforms can trigger scripts or plugins on specific events and actively inject Moluoxixi context into AI.

Common capabilities:

- session-start injection of a `.moluoxixi/` overview.
- workflow-state hints for each user turn.
- PRD/spec/research injection when sub-agents start.
- Shell commands inheriting session identity.

To change "when the AI knows what," inspect hooks/plugins/extensions and settings first.

### 2. Agent Prelude / Pull-Based

Some platforms cannot reliably let hooks rewrite sub-agent prompts, so the agent file itself instructs the agent to read the active task, PRD, and JSONL context after startup.

To change how sub-agents load context, inspect the agent files themselves.

### 3. Main-Session Workflow

Some platforms do not have Moluoxixi sub-agent or hook capabilities. They rely on workflows/skills/commands to guide the main-session AI to read files, run scripts, and move tasks forward.

To change behavior, inspect platform workflows/skills/commands and `.moluoxixi/workflow.md`.

## Local Modification Order

When the user asks to customize behavior for a platform, the AI should inspect files in this order:

1. Read `.moluoxixi/workflow.md` to confirm the shared flow.
2. Read the target platform's settings/config to see which hooks/agents/skills/commands are registered.
3. Read the target platform's agents/skills/commands/hooks.
4. Modify the local file closest to the user's need.
5. If the change affects the shared flow, synchronize `.moluoxixi/workflow.md` or `.moluoxixi/spec/`.

Do not modify only platform files and forget the shared workflow. Do not modify only `.moluoxixi/workflow.md` and forget that platform entry points may still contain old descriptions.
