# Moluoxixi AIRules

[简体中文](README.md) | English

AIRules installs project-scoped tools, skills and workflows for Codex and Claude Code.

## Project installation

All five bundles use **Common** for tools and shared skills. Each declares a compatible version range and installs missing assets automatically. Commands default to the current project and Codex on first use. Select Claude Code with `--host claude`, both hosts with `--host all`, or a different project with `--project <directory>`. Updates keep the installed hosts on the same bundle version.

### CLI quick start

```bash
airules install lite-workflow
airules install matt --host all
airules list
airules verify
airules update matt
airules common update
airules uninstall matt
```

Use `airules common install development` to keep the shared environment even after removing the last workflow. `airules common uninstall` releases that explicit selection. Each host keeps Common as long as a workflow still needs it.

To upgrade Common, use an installer with the target Common manifest and run `airules common update`. The installer checks compatibility with every installed workflow. Use `airules update <bundle>` to update one workflow and keep the compatible Common version already installed.

### Memory and tools

Common ships Hindsight deployment guidance by default. **Only an explicit `--memory hindsight` registers the workspace and its descendants in the user allowlist.** Run `airules install matt --memory hindsight` or `airules common update --memory hindsight` on an existing installation. Confirm the server and project scope first. The official plugin can ingest Git history, survey code and save conversations.

Once per host, run `npx @vectorize-io/hindsight-coding-agents install codex` or `install claude-code`. See the [setup and multi-instance guide](capabilities/hindsight/README.md). Updates retire the managed HTTP server and old memory skill. Later installs reuse the current choice. Switching to `--memory basic-memory` or removing the last owner withdraws only the unchanged mapping created for this project. Existing notes and banks remain intact.

| Capability | Connection and prerequisites |
| --- | --- |
| Hindsight or Basic Memory | [Hindsight](capabilities/hindsight/README.md) uses user-level hooks, stdio MCP and companion skills with `http://localhost:8888` by default. [Basic Memory](capabilities/basic-memory/skills/basic-memory/SKILL.md) uses uv and Python 3.12 to register a local Markdown library on first use |
| CodeGraph | Use the MCP server to explore call graphs. Run `codegraph init` in the project to create the index |
| Context Mode | Use MCP to process large outputs and retrieve context |
| Context7 | Look up library and API documentation with MCP. Supply credentials if required |
| ast-grep | Use the installed CLI or `npx -y --package @ast-grep/cli@0.51.4 ast-grep --help` |
| Ego Browser | Use the [shared skill](capabilities/ego-browser/skills/ego-browser/SKILL.md) for functional tests, UI comparisons, repro steps and screenshots. Installation checks the CLI and skill. Only testing starts the browser |

The installer reuses compatible tools and records a pinned launch command or setup instructions for missing dependencies. Use `airules list` for versions, hosts and counts. Run `airules verify` to recheck files, configurations and tools. A `!` flags an unavailable tool or service. Check project trust, MCP permissions and credentials in your host separately.

The [Common manifest](common/manifest.yaml) groups skills as follows.

| Group | Skills |
| --- | --- |
| Base | `create-skill`, `spec-organization` |
| Development | `grilling`, `teach`, `to-questionnaire`, `wait-what`, `writing-for-agents`, `frontend-design` |
| Testing | `ego-browser` |
| Memory | `hindsight-deployment` and `hindsight-docs` by default, or just `basic-memory` |

Default totals are 11 with Common, 29 with Matt and 45 with LW. Matt's 18 skills and LW's 34 share `tdd` and `codebase-design`. Together with Common they provide **61 unique skills**. Counts exclude manual commands, extensions and entries added by separate initialization.

### Offline installation

A standalone distribution needs only Node.js to install packaged assets. It includes pinned inputs for both memory choices and installs only the selected one. Get the complete directory from a trusted publisher. The digest detects damaged packages. Run these commands at the project root.

```bash
mkdir -p .agents
cp -R /path/to/dist/lite-workflow .agents/
node .agents/lite-workflow/install.mjs --host all
node .agents/lite-workflow/install.mjs verify
```

The entry point locates the project from its path. Keep the directory for offline maintenance. Back up the old package outside the project before copying a complete replacement and running `node .agents/lite-workflow/install.mjs update`. Use the `common update` subcommand to apply the bundled Common version separately, optionally with `--memory`. Use `uninstall` for all installed hosts or select a single host with `--host`. Installing packaged assets needs no npm, Git or network connection. External tools and workflow initialization have their own requirements.

### Ownership and migration

Project settings live in `.airules/config.yaml`. See `.airules/common/manifest.json` for the local memory choice and Common version, `.airules/bundles/<role>/manifest.json` for each workflow, and `.airules/shared/skills/` for shared engineering assets. The installer checks file and configuration digests against `.airules/<role>.json`. Keep installation records local. Review machine paths and memory settings in host files before committing.

The legacy `airules install general` entry installs Common. Development is now part of Common. Run `airules install superpowers` to upgrade a legacy `memory-superpowers` installation while retaining the local memory binding. Back up the project and keep the previous distribution. The installer checks existing receipts and managed assets before transferring ownership. It preserves unrecognized or modified files and reports conflicts. Failed installs roll back managed changes. Removing a workflow keeps personal skills, independent tools and workflow data.

| Asset | Codex | Claude Code |
| --- | --- | --- |
| Skills | `.agents/skills/` | `.claude/skills/` |
| Manual commands | `.agents/skills/<name>/` | `.claude/commands/` |
| Agents | `.codex/agents/*.toml` | `.claude/agents/*.md` |
| MCP | `.codex/config.toml` | `.mcp.json` |
| Project instructions | `AGENTS.md` | `CLAUDE.md` |
| Workflow hooks | `.codex/hooks.json` | `.claude/settings.json` |

Bundle initialization adds project instructions and hooks as needed. The native Trellis and Moluoxixi initializers also generate a shared `AGENTS.md`. When you select Claude Code alone, AIRules writes its rules to `CLAUDE.md` and leaves `.codex/` untouched.

## `lite-workflow`

Use `$requirement-flow` to open a read-only business map in Codex. Follow a feature to its product documents, implementation and test results for each client. Use `$requirement-task` to pick up a task at its recorded version. For exploration, design or delivery, [`$lite-workflow`](bundles/lite-workflow/skills/lite-workflow/SKILL.md) lets the project lead coordinate nine specialist roles as needed. The lead restates each new request once and waits for you to confirm the expected outcomes, key counterexamples, ownership and scope. For feature work, the lead normally implements and checks the change. A separate tester runs acceptance tests. External specifications, newly authored product rules and requirement changes get independent review. A simple change on one client can use the examples you confirm directly. A read-only query can skip the initial code review only after independent requirements review and a check of the actual diff. Complex scenarios get separate test design and review. Before delivery LW rechecks registered files, callers and test evidence. An independent tester submits exploratory evidence before receiving any pending review risks. Each risk requires a fresh observation and readback. A plan can stop before implementation. When you authorize work or change the rules, an independent reviewer checks the differences and refreshes the acceptance criteria. Work stops at delivery. You can request additional reviews. Existing tasks retain their original approval requirements.

[Explore the LW architecture diagrams](bundles/lite-workflow/README.md#协作架构) (in Chinese) to see the role handoffs, design review and authorization to start development.

### Install

LW 0.33.0 is experimental.

```bash
mkdir -p .agents
cp -R /path/to/dist/lite-workflow .agents/
node .agents/lite-workflow/install.mjs
node .agents/lite-workflow/install.mjs verify
```

LW ships 34 workflow skills (45 with default Common), 9 agents and two manual commands. Add `--extensions` to include `code-review` and `test-design`. Use the default LW selection alongside Matt because their `code-review` skills differ. Use [compose-agents](capabilities/agent-orchestration/skills/compose-agents/SKILL.md) to add a project skill. Its YAML header selects roles and trigger conditions. The installed tool can preview, apply and verify changes offline for both hosts. Claude Code supports project skills, roles, the manual commands and read-only inspection. Formal onboarding, approvals and independent review receipts still require a Codex desktop session.

### Features

Explore the project, requirements, features, implementation and tasks. Open a requirement to check its state transitions, end-to-end frontend and backend behavior, and test evidence for each client. Development pauses when either review is missing or fails.

LW includes four verified Ponytail skill texts. Codex development tasks reuse an existing verified plugin or read the bundled text on demand when no plugin is installed. LW respects opt-outs and leaves plugins and shared preferences unchanged. Frontend, backend and UI checks load on demand. Selecting documents for reading leaves project settings alone. Explicitly request project setup to preview any changes. Invoke `lw-experience` to summarize lessons from selected tasks.

### Usage

In the project folder, ask Codex “Use $requirement-flow to show what is blocked and where the evidence is. Only read the sources I selected.” To resume a task, ask “Use $requirement-task to show which version we used and what is still open.”

[Getting started](bundles/lite-workflow/README.md) · [Verification](bundles/lite-workflow/VERIFICATION.md) · [Local progress](bundles/lite-workflow/NEXT.md)

## `moluoxixi`

For users who want a complete AI development workflow with the native Moluoxixi CLI, project knowledge, multi-domain skills, and controlled multi-agent dispatch. It includes shared development capabilities and its own project workflow.

### Install

```bash
mkdir -p .agents
cp -R /path/to/dist/moluoxixi .agents/
node .agents/moluoxixi/install.mjs
node .agents/moluoxixi/install.mjs verify
```

The installer places the bundle's package sources in `.airules/moluoxixi.packages/`. The first invocation of `init-project` requires Node.js, npm and network access to build the project CLI in `.airules/moluoxixi/runtime/`.

### Features

#### Installed assets

| Layer | Assets | Responsibility |
| --- | --- | --- |
| Project bundle | Moluoxixi core, `moluoxixi`/`ml`, `init-project` | Native initialization, update, task, memory, workflow, and channel commands |
| Shared capabilities | Directly selected shared tools | General skills, productivity skills, frontend skills, and MCP servers |
| Native project | `.moluoxixi/workflow.md`, `tasks/`, `spec/`, `scripts/`, `agents/`, host configuration | Workflow state, task artifacts, project rules, and agent definitions |
| AIRules project extension | `.moluoxixi/knowledge/`, knowledge runtime and hook, `moluoxixi-knowledge` | Source change detection and traceable project knowledge |

The two hosts share project workflow and knowledge data. Skills, instructions and hook settings are generated per selected host.

#### Skills

Project workflow entries become slash commands or discoverable skills according to host capabilities; the table uses their common logical names.

| Source | Skill | Purpose |
| --- | --- | --- |
| Bundle entry | `init-project` | Run the installed Moluoxixi CLI, then install knowledge, host hooks, and Chinese task conventions |
| Project workflow | `moluoxixi-start` | Load identity, Git state, active task, and specs, then select the task path |
| Project workflow | `moluoxixi-brainstorm` | Clarify requirements and tradeoffs and produce PRD, design, and implementation plans |
| Project workflow | `moluoxixi-before-dev` | Load current task artifacts and applicable `.moluoxixi/spec/` rules before editing |
| Project workflow | `moluoxixi-continue` | Resume the active task from its phase index |
| Project workflow | `moluoxixi-check` | Check specs, lint, types, tests, cross-layer flow, reuse, and scope |
| Project workflow | `moluoxixi-break-loop` | Analyze recurring bug causes and preserve prevention mechanisms |
| Project workflow | `moluoxixi-update-spec` | Store confirmed implementation and debugging contracts in project specs |
| Project workflow | `moluoxixi-finish-work` | Verify gates, prompt for commit, archive the task, and record the journal |
| Project workflow | `moluoxixi-channel` | Start, inspect, and coordinate live workers through `moluoxixi channel` |
| Project workflow | `moluoxixi-session-insight` | Search prior conversations through `moluoxixi mem` |
| Project workflow | `moluoxixi-spec-bootstrap` | Build or refresh project-specific coding specs from real source |
| Project workflow | `moluoxixi-meta` | Inspect and customize `.moluoxixi/`, host hooks, agents, skills, and workflow templates |
| Knowledge extension | `moluoxixi-knowledge` | Organize sources into library pages, update `index.md` and `relations.json`, then acknowledge a valid batch |

The workflow uses the memory service and Ego Browser provided by [Common](common/manifest.yaml).

#### Agents, hooks, and dispatch

| Agent | Responsibility | Write boundary |
| --- | --- | --- |
| `moluoxixi-research` | Research source, specs, and technical options | Writes only to the active task's `research/`; read-only elsewhere |
| `moluoxixi-implement` | Implement from PRD/design/implement and run checks | May edit implementation; never commits or recursively dispatches |
| `moluoxixi-check` | Independently review diff, specs, tests, and scope | May fix mechanical issues; never commits or recursively dispatches |

The main session is the sole dispatcher. In automatic mode, research can precede the execution chain `implement -> check -> update-spec -> commit -> finish-work`. With `dispatch_mode: inline`, the main session runs `before-dev -> edit -> check` itself. `moluoxixi channel spawn --agent <name>` loads definitions from `.moluoxixi/agents/`; its supervisor bridges workers and the main session through the event log.

Hooks inject context but do not replace skills:

```text
UserPrompt/SessionStart
  -> workflow-state hook reads the active task and workflow.md
  -> knowledge-hook.py calls common/knowledge.py for index + status
  -> current phase, task, and impacted knowledge assets enter context
  -> the main session invokes workflow or knowledge skills as needed

SubagentStart
  -> subagent-context hook identifies research/implement/check
  -> injects task JSONL, PRD, design, implement, and relevant specs
```

The knowledge hook performs deterministic scanning and context injection only. `moluoxixi-knowledge` performs semantic organization. `relations.json` is the single machine-readable source of truth for each canonical asset's dependency on one or more sources; the runtime derives the reverse source-to-assets impact index.

### Usage

For first-time full workflow and knowledge setup, ask in the target host:

```text
Use init-project to initialize the Moluoxixi workflow in this project for Codex.
```

A typical task moves through:

```text
describe requirement -> start -> brainstorm -> task start
  -> research when needed -> implement -> check -> update-spec
  -> user-approved commit -> finish-work
```

Put reference material in `.moluoxixi/knowledge/sources/`. On each turn the hook checks for changes; pending sources route the AI through `moluoxixi-knowledge` before the main task.

Use `init-project` only for first-time setup, adding or reconfiguring a host, or restoring extensions. It is unnecessary for shared skills or CLI-only use. Running `moluoxixi init` directly installs native project assets without the AIRules knowledge extension.

Bundle source: [`bundles/moluoxixi`](bundles/moluoxixi).

## `matt`

For users who want Matt Pocock's engineering and productivity methods together with shared grilling and memory capabilities.

### Install

```bash
mkdir -p .agents
cp -R /path/to/dist/matt .agents/
node .agents/matt/install.mjs
node .agents/matt/install.mjs verify
```

### Features

#### Installed assets

`matt` adds the following 18 pinned engineering skills to Common. It needs no project initialization.

#### Skills

| Capability | Skill | Purpose |
| --- | --- | --- |
| `engineering` | `ask-matt` | Explicit router that selects the appropriate Matt skill or flow |
| `engineering` | `code-review` | Review changes since a baseline against standards and specification |
| `engineering` | `codebase-design` | Improve module boundaries, interfaces, and testability using deep-module principles |
| `engineering` | `diagnosing-bugs` | Diagnose difficult bugs, performance problems, and regressions |
| `engineering` | `domain-modeling` | Create or revise domain models, `CONTEXT.md`, and ADRs |
| `engineering` | `grill-with-docs` | Interview a design while producing ADR and vocabulary documents |
| `engineering` | `implement` | Implement an existing specification or ticket set |
| `engineering` | `improve-codebase-architecture` | Find architectural improvement opportunities and drive decisions |
| `engineering` | `prototype` | Build a disposable prototype to answer design, state, or UI questions |
| `engineering` | `research` | Research primary sources and write repository Markdown |
| `engineering` | `resolving-merge-conflicts` | Resolve an active merge/rebase and run checks |
| `engineering` | `setup-matt-pocock-skills` | Configure issue tracking, triage labels, and domain documentation |
| `engineering` | `tdd` | Develop through red-green-refactor |
| `engineering` | `to-spec` | Convert the conversation into a specification and publish it to the issue tracker |
| `engineering` | `to-tickets` | Split a plan or spec into dependency-aware tracer-bullet tickets |
| `engineering` | `triage` | Validate and classify issues or external PRs into agent-ready briefs |
| `engineering` | `wayfinder` | Plan work larger than one agent session as a decision and ticket map |
| `engineering` | `wizard` | Generate an interactive Bash wizard for human-only credentials, consoles, or migrations |

#### Dispatch

`matt` has no project agent scheduler. The host discovers skills from their `SKILL.md` descriptions, and manually constrained skills are not guaranteed to trigger automatically. Explicitly request `ask-matt` when the right path is unclear.

### Usage

No `init-project` step is required. State the engineering goal or name a skill directly:

```text
Use ask-matt to select the right engineering workflow for this requirement.
Use diagnosing-bugs to find the cause of this performance regression.
Turn this proposal into a spec, then use to-tickets to split the work.
Implement this behavior with tdd, then run code-review.
```

A typical extended chain is `setup-matt-pocock-skills -> to-spec -> to-tickets -> implement -> code-review`; isolated problems can invoke one skill directly. The host, repository documents, or issue tracker owns task state. Confirmed reusable decisions can be retained with the selected memory service.

Bundle source: [`bundles/matt`](bundles/matt).

## `trellis`

For users who want the native [Trellis](https://github.com/mindfold-ai/Trellis) task-and-specification workflow together with AIRules shared skills, MCP, project knowledge, and multi-agent dispatch. It includes shared development capabilities and its own project workflow.

### Install

```bash
mkdir -p .agents
cp -R /path/to/dist/trellis .agents/
node .agents/trellis/install.mjs
node .agents/trellis/install.mjs verify
```

The first `init-project` run needs npm and network access. It prepares the CLI in `.airules/trellis/runtime/` and adds native workflow files and project extensions.

### Local task dashboard

After running the project-level `init-project`, run this command from the project root:

```bash
node .trellis/scripts/airules-dashboard.mjs
```

Use `--no-open` to skip opening a browser or `--port 3780` to choose a starting port. The launcher fetches the pinned community package `@terranc/trellis-dashboard@0.1.5` on demand through npm without lifecycle scripts. It serves the existing tasks, PRDs, specs and workspace logs on loopback and does not replace the native Trellis CLI. Requires Node.js 18+, npm and Python 3. Stop it with Ctrl+C and do not forward its port.

Existing projects need not re-run `trellis init` just to open the dashboard. After syncing the updated bundle, run its `init-project/assets/project-extension/runtime/airules-dashboard.mjs` by its installed path from the project root, or use the project-local entry point after the next normal project initialization/reconfiguration.

### Features

#### Installed assets

| Layer | Assets | Responsibility |
| --- | --- | --- |
| Project bundle | Trellis CLI and `init-project` | Native `init/update/upgrade/uninstall/mem/workflow/platforms/channel` commands |
| Shared capabilities | Directly selected shared tools | The same base skills and MCP servers as other development bundles |
| Native project | `.trellis/workflow.md`, `tasks/`, `spec/`, `scripts/`, `agents/`, host configuration | Plan/Execute/Finish state, task artifacts, specs, and agent definitions |
| AIRules project extension | `.trellis/knowledge/`, knowledge runtime and hook, `trellis-knowledge` | Source change detection and bidirectionally traceable knowledge |

#### Skills

Native Trellis projects workflow entries as commands or skills according to host capabilities; the table uses their common skill names.

| Source | Skill | Purpose |
| --- | --- | --- |
| Bundle entry | `init-project` | Run native `trellis init`, then add knowledge, README usage, and Chinese task conventions |
| Project workflow | `trellis-start` | Initialize a development session and select the task path |
| Project workflow | `trellis-brainstorm` | Clarify complex requirements and create PRD, design, and implementation plans |
| Project workflow | `trellis-before-dev` | Load applicable project coding guidelines before implementation |
| Project workflow | `trellis-continue` | Resume the current task from its phase index |
| Project workflow | `trellis-check` | Check specs, lint, types, tests, reuse, scope, and cross-layer consistency |
| Project workflow | `trellis-break-loop` | Analyze recurring bugs and establish prevention mechanisms |
| Project workflow | `trellis-update-spec` | Preserve confirmed contracts and coding conventions in `.trellis/spec/` |
| Project workflow | `trellis-finish-work` | Verify quality gates, archive the task, and record the journal |
| Project workflow | `trellis-channel` | Coordinate live multi-agent work through the channel runtime |
| Project workflow | `trellis-session-insight` | Search prior conversations through `trellis mem` |
| Project workflow | `trellis-spec-bootstrap` | Build or refresh specs from real source |
| Project workflow | `trellis-meta` | Inspect and customize `.trellis/`, platform hooks, agents, skills, and workflow |
| Knowledge extension | `trellis-knowledge` | Organize sources, update library/index/relations, and acknowledge a stable batch |

The workflow uses the memory service and Ego Browser provided by [Common](common/manifest.yaml).

#### Agents, hooks, and dispatch

| Agent | Responsibility | Dispatch point |
| --- | --- | --- |
| `trellis-research` | Research code, specs, and technical choices, writing only task research | Plan or pre-execution research |
| `trellis-implement` | Implement from task artifacts and run baseline checks | Execute |
| `trellis-check` | Independently review implementation and repair mechanical issues | After implement, before commit |

The main session normally dispatches `trellis-implement -> trellis-check`, inserting research when needed. Subagent prompts start with `Active task`, then hooks inject context in the order `JSONL -> prd.md -> design.md -> implement.md -> spec`. Implement and check agents cannot dispatch each other or recurse. With `dispatch_mode: inline`, the main session runs `trellis-before-dev -> edit -> trellis-check`.

Plan creates and confirms the PRD and, for complex work, design and implementation artifacts before `task.py start`. Execute implements and checks. Finish runs break-loop when needed, updates specs, asks for commit approval, and runs finish-work. The channel runtime can also load `.trellis/agents/implement.md` and `check.md` as persistent workers.

The knowledge chain mirrors Moluoxixi: a host event invokes `knowledge-hook.py`; the shared scanner computes source changes, impacted assets, and relationship errors; the hook injects `<trellis-knowledge>`; `trellis-knowledge` performs organization and acknowledgement.

### Usage

For first-time full workflow and knowledge setup, ask:

```text
Use init-project to initialize the Trellis workflow in this project for developer wl and Codex.
```

Use the workflow entry points during development:

```text
Use Trellis to start this requirement: <describe the requirement>
Use Trellis to continue the current task.
Use Trellis to check the current changes.
Use Trellis to finish this work.
```

The workflow is Plan → Execute → Finish. Put reference material in `.trellis/knowledge/sources/`; when the hook finds changes it routes through `trellis-knowledge` before the main task.

Use `init-project` only for first-time setup, adding a host, or reconfiguration. It is unnecessary when using only the bundle's shared skills and MCP servers.

Bundle source: [`bundles/trellis`](bundles/trellis).

## `superpowers`

### Install

```bash
mkdir -p .agents
cp -R /path/to/dist/superpowers .agents/
node .agents/superpowers/install.mjs
node .agents/superpowers/install.mjs verify
```

Separate initialization requires uv, Git, Python 3.12 and network access. See the [setup guide](bundles/superpowers/README.md).

### Features

Initialize official Superpowers and run BMAD requirements reviews on demand. The workflow uses the project's Common memory service. Basic Memory can also be used with any other bundle.

### Usage

Run `superpowers` to initialize the project or use `review-requirements` independently. See the [bundle guide](bundles/superpowers/README.md) and [verification record](bundles/superpowers/VERIFICATION.md).

## Shared distribution

The [capability catalog](capabilities/README.md) owns reusable skills, commands and MCP definitions. Each `bundles/<role>/role.yaml` selects capabilities and declares its own entry points. Each of the five bundles builds without reading a sibling manifest.

Build from a clean checkout. The packer excludes `.env`, `.env.*`, `.npmrc`, `*.local`, `.sync` and common caches by name. It keeps `.env.example`, `.env.sample` and `.env.template`. Review templates and other retained files before distribution because the packer does not scan their contents.

Maintainers build standalone directories from the source tree with the repository dependencies installed. Use a fresh output directory. Omit the bundle name to build all five. The build resolves pinned upstream commits over the network or from local Git mirrors at `<mirrors>/<vendor-id>` with `--mirrors <mirrors>`. The resulting `artifacts/dist/` is separate from the npm CLI's `dist/`.

```bash
pnpm pack:project lite-workflow
pnpm pack:project --out-dir /path/to/dist
```

Every distribution includes identical `install.mjs` and `airules-install.mjs` entry points, a portable runtime and pinned inputs. Copy the complete build output. Source directories still need external inputs. Installation and upgrades use a project lock. Each bundle records its distribution digest and managed assets in `.airules/<role>.json`. After replacing a package, run the installer before verifying.

Identical assets remain until the last owner uninstalls. Conflicting content at the same path stops installation and leaves the original intact. Use separate projects for the Trellis and Moluoxixi `init-project` workflows. If you enabled the knowledge extension, follow the installed `init-project` instructions to uninstall it before removing the bundle.

### Remote CLI

The optional global installation below installs the CLI. Workflows stay in the specified project. The Hindsight plugin and allowlist are user-scoped. Use `npx --package moluoxixi-ai-rules airules` for an on-demand CLI. The remote installer requires Git and network access. Before upgrading Common, it checks every installed workflow's supported range.

```bash
npm install --global moluoxixi-ai-rules
airules install matt --project . --host codex
airules verify matt --project . --host codex
airules uninstall matt --project . --host codex
```

The [host adapters](hosts/README.md) project the assets. Installation checks and runs [required scripts](capabilities/agent-orchestration/README.md). Project rules and hooks are created during separate initialization.

### Commands

A manual command becomes `.claude/commands/<name>.md` in Claude Code and a manual-only `.agents/skills/<name>/SKILL.md` in Codex. Uninstall verifies all managed resources before removing them.

## Development

```bash
npm install
npm test
npm run typecheck
npm run lint:check
```

## License

MIT
