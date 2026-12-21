# Moluoxixi AIRules

[简体中文](README.md) | English

AIRules distributes versioned capability bundles to AI hosts. A bundle combines the shared skills, commands, MCP servers, bundle CLI, project workflows, agents, hooks, and runtime assets it needs.

## Project installation

All seven bundles support **Codex and Claude Code**. A standalone distribution needs only Node.js. Get the complete directory from a trusted publisher. Each distribution includes installation, upgrade, and removal instructions in `README.md`. The digest detects corruption and cannot authenticate the publisher. For a first install, run these commands at the root of an existing project.

```bash
mkdir -p .agents
cp -R /path/to/dist/lite-workflow .agents/
node .agents/lite-workflow/install.mjs
```

The entry locates the project from its real path. It installs and verifies Codex on first use. Add `--host claude` to install Claude Code or `--host all` for both. Repeating the command updates every installed host for this bundle, including a Claude-only installation. Adding a host keeps the others on the same version.

- Use `node .agents/lite-workflow/install.mjs verify` to check the installation. Use `uninstall` to remove it. Omit the host to cover all installed hosts, or use `--host codex` or `--host claude` to select one.
- Keep the directory for offline maintenance. Before upgrading, move the old directory outside the project and copy the complete new one into place. Merging directories can leave stale files. If an upgrade fails or cannot safely identify old assets, restore the old directory to verify or uninstall. Remove the distribution manually after uninstalling.
- Installation needs no global AIRules, npm, Git or network access. Set up MCP services separately. Workflow initialization and Python tools have their own prerequisites. Installation leaves project dependencies, user settings and PATH alone.

| Asset | Codex | Claude Code |
| --- | --- | --- |
| Skills | `.agents/skills/` | `.claude/skills/` |
| Manual commands | `.agents/skills/<name>/` | `.claude/commands/` |
| Agents | `.codex/agents/*.toml` | `.claude/agents/*.md` |
| MCP | `.codex/config.toml` | `.mcp.json` |
| Project instructions | `AGENTS.md` | `CLAUDE.md` |
| Workflow hooks | `.codex/hooks.json` | `.claude/settings.json` |

Bundle initialization adds project instructions and hooks as needed. The native Trellis and Moluoxixi initializers also generate a shared `AGENTS.md`. When you select Claude Code alone, AIRules writes its rules to `CLAUDE.md` and leaves `.codex/` untouched.

Trust the project and approve MCP servers when prompted. Project settings describe connections. Services, dependencies and stored data have their own lifecycles. Review machine-specific paths before committing configuration.

`.airules/<role>.json` tracks managed files and configuration digests. Reinstall to update. Conflicting names or local edits stop installation. Uninstall preserves shared assets, user settings and separately initialized project data, workflow files and runtime caches.

## `lite-workflow`

Use `$requirement-flow` to open a read-only business map in Codex. Follow a feature to its product documents, implementation and test results for each client. Use `$requirement-task` to pick up a task at its recorded version. For exploration, design or delivery, [`$lite-workflow`](bundles/lite-workflow/skills/lite-workflow/SKILL.md) lets the project lead coordinate nine specialist roles as needed. You can review, select and archive a technical design before authorizing development. You decide requirement ownership, test cases, the development plan and start scope, and what to archive.

[Explore the LW architecture diagrams](bundles/lite-workflow/README.md#协作架构) (in Chinese) to see the role handoffs, design review and authorization to start development.

### Install

LW 0.25.0 is experimental.

```bash
mkdir -p .agents
cp -R /path/to/dist/lite-workflow .agents/
node .agents/lite-workflow/install.mjs
node .agents/lite-workflow/install.mjs verify
```

LW ships 37 skills, 9 agents and two manual commands. Add `--extensions` to include `code-review` and `test-design`. Use the default LW selection alongside Matt because their `code-review` skills differ. Use [compose-agents](capabilities/agent-orchestration/skills/compose-agents/SKILL.md) to add a project skill. Its YAML header selects roles and trigger conditions. The installed tool can preview, apply and verify changes offline for both hosts. Claude Code supports project skills, roles, the manual commands and read-only inspection. Formal onboarding, approvals and independent review receipts still require a Codex desktop session.

### Features

Explore the project, requirements, features, implementation and tasks. Open a requirement to check its state transitions, end-to-end frontend and backend behavior, and test evidence for each client. Development pauses when either review is missing or fails.

LW includes four verified Ponytail skill texts. Codex development tasks reuse an existing verified plugin or read the bundled text on demand when no plugin is installed. LW respects opt-outs and leaves plugins and shared preferences unchanged. Frontend, backend and UI checks load on demand. Selecting documents for reading leaves project settings alone. Explicitly request project setup to preview any changes. Invoke `lw-experience` to summarize lessons from selected tasks.

### Usage

In the project folder, ask Codex “Use $requirement-flow to show what is blocked and where the evidence is. Only read the sources I selected.” To resume a task, ask “Use $requirement-task to show which version we used and what is still open.”

[Getting started](bundles/lite-workflow/README.md) · [Verification](bundles/lite-workflow/VERIFICATION.md) · [Local progress](bundles/lite-workflow/NEXT.md)

## `general`

Use general to remember decisions across sessions, write skills and organize documents. Other bundles select the same shared capabilities directly and can be installed on their own.

### Install

```bash
mkdir -p .agents
cp -R /path/to/dist/general .agents/
node .agents/general/airules-install.mjs
node .agents/general/airules-install.mjs verify
```

### Features

`general` selects `common`, providing four skills and the Hindsight memory MCP:

| Skill | Purpose |
| --- | --- |
| `hindsight-memory` | Recall and retain confirmed project knowledge and connect memory visualization |
| `hindsight-docs` | Consult Hindsight API, deployment, and configuration documentation |
| `create-skill` | Create or revise a reusable agent skill |
| `spec-organization` | Organize document directories, indexes, and links |

The default MCP endpoint is `http://localhost:8888/mcp/`. The official Hindsight console at `http://localhost:9999` shows facts, source documents, and entity relationships. Connect a standalone console to an existing API, or use the bundled Docker Compose assets for a new deployment. Model settings live in the user configuration directory and data persists in a named volume. See [memory visualization](capabilities/common/skills/hindsight-memory/references/visualization.md).

`development`, `moluoxixi`, `trellis` and `matt` each select `common` in their own manifest. They use the same [capability catalog](capabilities/README.md#套装组合) and can each be built and installed independently.

### Usage

Describe the goal or name a skill directly:

```text
Organize this project's documentation directories, indexes, and links.
Remember our confirmed decisions, reasoning, and next validation criteria.
Recall this project's earlier decisions and check whether they still apply.
Open this project's memory visualization to inspect facts and entity relationships.
```

Roles share the same Hindsight API and project bank. Start the service using the deployment guide and verify memory reads and writes before using it.

## `development`

`development` provides `common`, `coding`, `productivity` and `frontend`. Each development bundle selects these capabilities directly. `matt` also selects `engineering`. Moluoxixi and Trellis supply their own engineering workflows.

### Install

```bash
mkdir -p .agents
cp -R /path/to/dist/development .agents/
node .agents/development/airules-install.mjs
node .agents/development/airules-install.mjs verify
```

### Features

```text
general       → common
development   → common + coding + productivity + frontend
matt          → common + coding + productivity + frontend + engineering
moluoxixi     → common + coding + productivity + frontend
trellis       → common + coding + productivity + frontend
```

This bundle requires no project initialization. See [Development](bundles/development/README.md) for the capability list.

### Usage

```text
Use grilling to question this development plan and establish validation criteria.
Use frontend-design to design this interface, then inspect it with Playwright.
```

Use `schema_version: 2` and `extends_roles: []` for a new bundle. List the capabilities in `provides.capabilities`. Building it requires only the selected source bundle, shared tooling and its declared capabilities.

## `moluoxixi`

For users who want a complete AI development workflow with the native Moluoxixi CLI, project knowledge, multi-domain skills, and controlled multi-agent dispatch. It includes shared development capabilities and its own project workflow.

### Install

```bash
mkdir -p .agents
cp -R /path/to/dist/moluoxixi .agents/
node .agents/moluoxixi/airules-install.mjs
node .agents/moluoxixi/airules-install.mjs verify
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
| `common` | `create-skill` | Create or revise a reusable agent skill |
| `common` | `spec-organization` | Reorganize specification directories, names, indexes, and links |
| `common` | `hindsight-memory` | Retain and recall project memory through MCP across sessions |
| `common` | `hindsight-docs` | Look up Hindsight API, deployment, and advanced configuration |
| `frontend` | `frontend-design` | Give intentional visual direction when creating or reshaping interfaces |
| `productivity` | `grill-me` | Start a rigorous interview that turns an idea into an executable plan |
| `productivity` | `grilling` | Stress-test plans, decisions, and designs |
| `productivity` | `handoff` | Compress the conversation into a document another agent can resume |
| `productivity` | `teach` | Run stateful teaching across sessions in the current repository |
| `productivity` | `to-questionnaire` | Turn unresolved decisions into a questionnaire for an informed person |
| `productivity` | `wait-what` | Restate misunderstood material in direct technical English |
| `productivity` | `writing-for-agents` | Write skills, `AGENTS.md`, and `CLAUDE.md` for agent consumption |

Shared tools are maintained in [Development](bundles/development/README.md). The Moluoxixi workflow below owns engineering implementation and review.

The `common` capability configures the Hindsight HTTP memory MCP at `http://localhost:8888/mcp/`. See [Common](capabilities/common/README.md) for service startup and model configuration. The `coding` capability installs CodeGraph, Context7, and Sequential Thinking MCP for code relationships, library documentation, and structured reasoning. The `frontend` capability installs Playwright MCP for browser inspection and automation.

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
node .agents/matt/airules-install.mjs
node .agents/matt/airules-install.mjs verify
```

### Features

#### Installed assets

`matt` selects the four shared development capabilities and `engineering` to organize engineering work with Matt skills, without project initialization. The install includes shared skills and Hindsight, CodeGraph, Context7, Sequential Thinking, and Playwright MCP servers. Engineering and productivity skills use a pinned upstream revision. Hindsight uses the same project bank as other bundles; see [memory visualization](capabilities/common/skills/hindsight-memory/references/visualization.md) for console setup.

#### Skills

| Capability | Skill | Purpose |
| --- | --- | --- |
| `common` | `create-skill` | Create or revise a reusable agent skill |
| `common` | `spec-organization` | Organize document directories, indexes, and links |
| `common` | `hindsight-memory` | Retain and recall project memory and connect the official console |
| `common` | `hindsight-docs` | Consult Hindsight API and deployment documentation |
| `frontend` | `frontend-design` | Guide visual design for new interfaces and redesigns |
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
| `productivity` | `grill-me` | Start a rigorous planning interview |
| `productivity` | `grilling` | Stress-test a plan, decision, or design |
| `productivity` | `handoff` | Produce a resumable cross-agent handoff |
| `productivity` | `teach` | Teach across sessions with recorded state |
| `productivity` | `to-questionnaire` | Turn unknowns into a questionnaire for an informed person |
| `productivity` | `wait-what` | Restate material that was not understood |
| `productivity` | `writing-for-agents` | Write agent-facing documents and skills |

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

A typical extended chain is `setup-matt-pocock-skills -> to-spec -> to-tickets -> implement -> code-review`; isolated problems can invoke one skill directly. The host, repository documents, or issue tracker owns task state. Confirmed reusable decisions can be retained with `hindsight-memory`.

Bundle source: [`bundles/matt`](bundles/matt).

## `trellis`

For users who want the native [Trellis](https://github.com/mindfold-ai/Trellis) task-and-specification workflow together with AIRules shared skills, MCP, project knowledge, and multi-agent dispatch. It includes shared development capabilities and its own project workflow.

### Install

```bash
mkdir -p .agents
cp -R /path/to/dist/trellis .agents/
node .agents/trellis/airules-install.mjs
node .agents/trellis/airules-install.mjs verify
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
| `common` | `create-skill` | Create or revise a reusable agent skill |
| `common` | `spec-organization` | Reorganize project specification documents and indexes |
| `common` | `hindsight-memory` | Retain and recall project memory through MCP across sessions |
| `common` | `hindsight-docs` | Look up Hindsight API, deployment, and advanced configuration |
| `frontend` | `frontend-design` | Guide intentional frontend design and redesign |
| `productivity` | `grill-me` | Start a rigorous requirements interview |
| `productivity` | `grilling` | Stress-test plans, decisions, and designs |
| `productivity` | `handoff` | Produce a cross-agent handoff |
| `productivity` | `teach` | Teach across sessions with recorded progress |
| `productivity` | `to-questionnaire` | Turn unresolved questions into a questionnaire |
| `productivity` | `wait-what` | Restate misunderstood material |
| `productivity` | `writing-for-agents` | Write agent-facing documents and skills |

Shared tools are maintained in [Development](bundles/development/README.md). The Trellis workflow below owns engineering implementation and review.

Trellis configures Hindsight, CodeGraph, Context7, Sequential Thinking, and Playwright MCP. Its bundle-owned MCP manifest is empty; these servers come from `common`, `coding`, and `frontend` capabilities. See [Common](capabilities/common/README.md) for Hindsight service requirements.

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

## `memory-superpowers`

### Install

```bash
mkdir -p .agents
cp -R /path/to/dist/memory-superpowers .agents/
node .agents/memory-superpowers/airules-install.mjs
node .agents/memory-superpowers/airules-install.mjs verify
```

Separate initialization requires uv, Git, Python 3.12 and network access. See the [setup guide](bundles/memory-superpowers/README.md).

### Features

Provides project-local Basic Memory, official Superpowers skills, and an on-demand BMAD requirements review entry point. It does not inherit the general/development tools or install additional plugins or hooks.

### Usage

Initialize each target project with `memory-superpowers` after installing the bundle. The `review-requirements` skill can be used independently. See the [bundle guide](bundles/memory-superpowers/README.md) and [verification record](bundles/memory-superpowers/VERIFICATION.md) for configuration, shared source indexes, and validation limits. Host file projection and MCP protocol tests do not establish real host chat behavior.

## Shared distribution

The [capability catalog](capabilities/README.md) owns reusable skills, commands and MCP definitions. Each `bundles/<role>/role.yaml` selects capabilities and declares its own entry points. Each of the seven bundles builds without reading a sibling manifest.

Build from a clean checkout. The packer excludes `.env`, `.env.*`, `.npmrc`, `*.local`, `.sync` and common caches by name. It keeps `.env.example`, `.env.sample` and `.env.template`. Review templates and other retained files before distribution because the packer does not scan their contents.

Maintainers build standalone directories from the source tree with the repository dependencies installed. Use a fresh output directory. Omit the bundle name to build all seven. The build resolves pinned upstream commits over the network or from local Git mirrors at `<mirrors>/<vendor-id>` with `--mirrors <mirrors>`. The resulting `artifacts/dist/` is separate from the npm CLI's `dist/`.

```bash
pnpm pack:project lite-workflow
pnpm pack:project --out-dir /path/to/dist
```

Every distribution includes identical `install.mjs` and `airules-install.mjs` entry points, a portable runtime and pinned inputs. Copy the complete build output. Source directories still need external inputs. Installation and upgrades use a project lock. Each bundle records its distribution digest and managed assets in `.airules/<role>.json`. After replacing a package, run the installer before verifying.

Identical assets remain until the last owner uninstalls. Conflicting content at the same path stops installation and leaves the original intact. Use separate projects for the Trellis and Moluoxixi `init-project` workflows. If you enabled the knowledge extension, follow the installed `init-project` instructions to uninstall it before removing the bundle.

### Remote CLI compatibility

For the existing remote channel, use a matching installer with `--project` and required script support. The CLI defaults to both hosts on install. Pass the desired host explicitly. LW 0.25.0 requires support for `read_only_agents`. Use its standalone distribution if your CLI cannot read this field.

```bash
npm install --global moluoxixi-ai-rules
airules install development --project . --host codex
airules verify development --project . --host codex
airules uninstall development --project . --host codex
```

The [host registry](hosts/README.md) limits accepted platform IDs. Adapters render skills, manual commands, agent definitions and MCP entries in each project's native format. Workflow initialization adds project instructions and hooks on request. Installing LW alone leaves project rules and settings intact.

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
