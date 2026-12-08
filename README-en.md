# Moluoxixi AIRules

[简体中文](README.md) | English

AIRules distributes versioned capability bundles to AI hosts. A bundle combines the shared skills, commands, MCP servers, bundle CLI, project workflows, agents, hooks, and runtime assets it needs.

The source directory is now `bundles/`, replacing `roles/`. Each entry is an installable capability bundle; the Agents inside it can have separate execution roles. For compatibility, `role.yaml`, `role_id`, `extends_roles`, `role-assets`, and existing CLI arguments keep their names. Installed caches remain at `~/.moluoxixi/roles/<name>`.

Existing users should first update the installer with `npm install --global moluoxixi-ai-rules@latest`, then install or sync using the current bundle name documented below. The new loader prefers `bundles/` and also reads the `roles/` layout from pinned older versions. Older installers do not understand the new source layout.

There are two installation layers:

- `airules install <role>` installs user-level assets. It checks out pinned vendors, composes capabilities, projects skills through `~/.agents/skills`, distributes commands for each host, merges host MCP configuration, and installs declared bundle CLI packages.
- `init-project` installs project-level assets. It invokes the native bundle CLI to generate `.moluoxixi/` or `.trellis/`, then adds the AIRules knowledge and Simplified Chinese compatibility extensions.

The AIRules installer handles user-level package setup, asset distribution, and managed skill/command/MCP verification, but it does not dispatch agents. The host arranges planning, execution, and collaboration using the selected capabilities; some bundles also provide project workflows.

## `lite-workflow`

For capable models that judge and execute autonomously, this Codex bundle complements official Ponytail in full mode with business understanding, continuity, and reviewable evidence.

See the [next-stage plan](bundles/lite-workflow/NEXT.md) for entry-Skill dispatch, independent Agents, task archiving, and the explicit experience command. These planned capabilities are not implemented yet.

### Install

```bash
npm install --global moluoxixi-ai-rules@latest
airules install lite-workflow --host codex
python3 ~/.agents/skills/requirement-flow/scripts/ponytail.py setup --default full
airules verify lite-workflow --host codex
```

To migrate an existing installation, first upgrade the installer to a release that supports `lite-workflow`, then install and verify using the new ID. The old bundle ID `requirement-flow` is retired and has no alias. Existing project documentation, task data, and handoff records remain intact. The `requirement-task` and `requirement-flow` skill names, their paths under `~/.agents/skills/`, and their invocation syntax stay the same.

The bundle provides two skills. `requirement-task` opens and resumes task cards. `requirement-flow` maintains a shared panorama of tasks, product requirements and product features. Ponytail is installed and updated through its official plugin mechanism, with full as the default and specialist capabilities used when needed. Review its native hooks when prompted, then open a fresh session. No project initialization is needed; the bundle guide distinguishes installation checks from runtime verification.

### Features

Simple changes can proceed directly. One project model links confirmed product requirements, observed product features and the revisions, evidence and gaps from each task. AI reads `model.json`. People explore the same data in the generated `handbook.html`. Link to existing specifications, prototypes and evidence at their original locations.

The optional reader finds requirements and features alongside project Markdown. The evidence helper captures command output and declared inputs. The business conclusion depends on what the assertions and environment observations actually show.

### Usage

Describe the work in Codex or invoke `$requirement-flow`. Update with `airules install lite-workflow --host codex` as shown above; business documentation and handoff records remain project-owned. See the [bundle guide](bundles/lite-workflow/README.md).

The [verification record](bundles/lite-workflow/VERIFICATION.md) identifies exercised cases, evidence, unresolved limits, and how observed failures were resolved.

## `general`

For users who need to remember decisions across sessions, write skills, and organize documents. It also provides the shared base for development bundles.

### Install

```bash
npm install --global moluoxixi-ai-rules
airules install general --host all
airules verify general --host all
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

The `development` template inherits these capabilities with `extends_roles: [general]`. `moluoxixi`, `trellis`, and `matt` all inherit `development`. Installing a development bundle includes its inherited capabilities. See [General](bundles/general/README.md) and [bundle inheritance](capabilities/README.md#套装继承).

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

The shared development template adds `coding`, `productivity`, and `frontend` to the memory and documentation capabilities inherited from `general`. `matt`, `moluoxixi`, and `trellis` all use `extends_roles: [development]` and receive the same base skills and MCP servers. `matt` selects `engineering` separately; Moluoxixi and Trellis use their own engineering workflows.

### Install

```bash
npm install --global moluoxixi-ai-rules
airules install development --host all
airules verify development --host all
```

### Features

```text
general
└── development
    ├── matt
    ├── moluoxixi
    └── trellis
```

The template can be installed independently without project initialization. Concrete bundles retain their own CLI, workflow, and initialization entry. Add shared development capabilities in the template once. See [Development](bundles/development/README.md) for capabilities and inheritance rules.

### Usage

```text
Use grilling to question this development plan and establish validation criteria.
Use frontend-design to design this interface, then inspect it with Playwright.
```

For a new development bundle, use `schema_version: 2` and declare `extends_roles: [development]` with `provides.capabilities: []` in its `role.yaml`. Add shared capabilities to its own declaration. v2 supports multiple parents, deduplicates shared ancestors and capabilities, and rejects conflicting configurations.

## `moluoxixi`

For users who want a complete AI development workflow with the native Moluoxixi CLI, project knowledge, multi-domain skills, and controlled multi-agent dispatch. It inherits all shared capabilities from `development` and adds its own project workflow.

### Install

```bash
npm install --global moluoxixi-ai-rules
airules install moluoxixi --host all
airules verify moluoxixi --host all
```

The bundle install includes Moluoxixi core and its global CLI, exposed as both commands:

```bash
moluoxixi --version
ml --version
```

Install the CLI package directly only when you do not want the complete bundle or need to repair the CLI installation:

```bash
npm install --global @moluoxixi/airules-moluoxixi-cli
```

### Features

#### Installed assets

| Layer | Assets | Responsibility |
| --- | --- | --- |
| User-level bundle | Moluoxixi core, `moluoxixi`/`ml`, `init-project` | Native initialization, update, task, memory, workflow, and channel commands |
| Shared capabilities | Shared tools inherited from `development` | General skills, productivity skills, frontend skills, and MCP servers |
| Native project | `.moluoxixi/workflow.md`, `tasks/`, `spec/`, `scripts/`, `agents/`, host configuration | Workflow state, task artifacts, project rules, and agent definitions |
| AIRules project extension | `.moluoxixi/knowledge/`, knowledge runtime and hook, `moluoxixi-knowledge` | Source change detection and traceable project knowledge |

`~/.agents/skills` is the canonical shared skill directory. Hosts that can discover it receive no duplicate private copy; AIRules creates managed projections for hosts that require one.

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
npm install --global moluoxixi-ai-rules
airules install matt --host all
airules verify matt --host all
```

### Features

#### Installed assets

`matt` inherits the base development capabilities from `development` and separately selects `engineering` to organize engineering work with Matt skills, without project initialization. The install includes shared skills and Hindsight, CodeGraph, Context7, Sequential Thinking, and Playwright MCP servers. Engineering and productivity skills use a pinned upstream revision. Hindsight uses the same project bank as other bundles; see [memory visualization](capabilities/common/skills/hindsight-memory/references/visualization.md) for console setup.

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

For users who want the native [Trellis](https://github.com/mindfold-ai/Trellis) task-and-specification workflow together with AIRules shared skills, MCP, project knowledge, and multi-agent dispatch. It inherits all shared capabilities from `development` and adds its own project workflow.

### Install

```bash
npm install --global moluoxixi-ai-rules
airules install trellis --host all
airules verify trellis --host all
trellis --version
```

The bundle install provides the Trellis CLI and user-level capabilities but does not modify a project. `init-project` creates project-local workflow assets.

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
| User-level bundle | Trellis CLI and `init-project` | Native `init/update/upgrade/uninstall/mem/workflow/platforms/channel` commands |
| Shared capabilities | Shared tools inherited from `development` | The same base skills and MCP servers as other development bundles |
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

This experimental bundle supports Codex, Claude Code, and Cursor. Once the bundle is available from the remote distribution source, install it with `airules install memory-superpowers --host codex` and check it with `airules verify memory-superpowers --host codex`. It requires uv, Git, Python 3.12, and network access for the initial pinned dependency downloads. See the [bundle guide](bundles/memory-superpowers/README.md) for initialization commands and host options.

### Features

Provides project-local Basic Memory, official Superpowers skills, and an on-demand BMAD requirements review entry point. It does not inherit the general/development tools or install additional plugins or hooks.

### Usage

Initialize each target project with `memory-superpowers` after installing the bundle. The `review-requirements` skill can be used independently. See the [bundle guide](bundles/memory-superpowers/README.md) and [verification record](bundles/memory-superpowers/VERIFICATION.md) for configuration, shared source indexes, and validation limits. Host file projection and MCP protocol tests do not establish real host chat behavior.

## Shared distribution

Shared skills, commands, MCP catalogs, and vendor declarations live together in `capabilities/<capability>/`, such as `capabilities/common/skills/`. Each capability is a data-only directory containing `capability.yaml`, its assets, and documentation. v2 bundles select shared capabilities in `provides.capabilities` and keep their own installation settings in `installation`. The runtime loader lives in `scripts/lib/capabilities.ts`, composes vendors in declaration order, merges compatible projections, deduplicates identical projections, and rejects source or target conflicts. See [capabilities/README.md](capabilities/README.md) for the layout and complete mapping.

v2 `extends_roles` combines shared capabilities from multiple parents before the child's own choices. Traversal follows declared parent order and visits each ancestor and capability once. Same-name skills and MCP servers deduplicate only when their sources and effective configurations agree; conflicts, missing parents, and cycles fail. Only `provides.capabilities` is inherited. Private assets, the bundle vendor, hosts, and CLI packages come from the selected bundle's `installation`. Staging is validated before setup and managed output is committed. External setup effects cannot be rolled back, and semantic overlap between differently named skills still requires human judgment. v1 and legacy modules retain single inheritance. See [bundle inheritance](capabilities/README.md#套装继承).

Host directories, aliases, skill projection switches, command projection policies, and MCP formats are declared in [hosts/hosts.yaml](hosts/hosts.yaml). `scripts/lib/hosts.ts` loads and validates the declaration and resolves paths; declaration types live in `scripts/lib/types/`. Adding a host only requires a YAML entry. See [hosts/README.md](hosts/README.md) for fields and maintenance guidance.

```mermaid
flowchart TD
  A["User runs airules install"] --> B["Compose bundles and capabilities"]
  B --> C["Check out pinned vendors"]
  C --> D["Stage, validate, and run setup"]
  D --> S["Ordinary skills"]
  D --> Q["vendor/commands"]
  D --> M["MCP catalogs"]
  S --> G["Shared ~/.agents/skills"]
  G --> H["Host skill projection"]
  Q --> N{"Native commands confirmed?"}
  N -->|Yes| NC["Host commands"]
  N -->|No| FS["Private host Skill"]
  M --> MC["Merge host MCP configuration"]
  H --> V["Verify managed assets"]
  NC --> V
  FS --> V
  MC --> V
```

The managed shared layer reflects the currently installed bundle, so bundles are not fully isolated environments that accumulate forever. Existing user MCP entries win same-name conflicts. `airules verify` checks managed skills, commands, host links, and MCP server names, not project agents and hooks generated by an initializer; the native workflow checks those assets.

### Commands

A bundle's command sources default to `bundles/<role>/commands/`. In a v2 `role.yaml`, `installation.assets.commands` can select another path relative to the bundle. Use either a single file or a directory with supporting resources; the filename or directory name determines the command name:

```text
bundles/example/commands/review.md
bundles/example/commands/release/COMMAND.md
bundles/example/commands/release/references/checklist.md
```

Names must be 1–64 characters long, using lowercase letters and digits with single hyphens as separators; they cannot start or end with a hyphen. If frontmatter includes `name`, it must match the path name. Same-name commands in different subdirectories conflict. `SKILL.md` is reserved for the generated fallback entry and must not be included in a source command package.

A shared capability can declare this projection in `capability.yaml`, with `source_dir` relative to the capability directory:

```yaml
role_projections:
  - kind: commands
    source_dir: commands
```

Sources stage separately in `vendor/commands`. Claude, Cursor, OpenCode, Qoder, and TRAE CN receive native commands. Codex receives a Skill in `~/.codex/skills/<name>/`; other hosts receive a fallback in their private skills directory. Neither commands nor their fallback Skills enter shared `~/.agents/skills`. See the [host mapping](hosts/README.md#commands-投影) for all paths.

Sources may include YAML frontmatter. AIRules adds a default `description` when it is missing or contains only whitespace and preserves an existing nonblank description. A fallback `SKILL.md` takes its name from the source path and sets `disable-model-invocation: true` and `user-invocable: true`. Its `agents/openai.yaml` also sets `policy.allow_implicit_invocation: false`. That policy belongs to Codex; other hosts may ignore it. Claude native commands also receive `disable-model-invocation: true`. Hosts whose invocation restrictions remain unverified produce a warning: writing these fields does not establish that the host prevents implicit invocation. Ordinary skills retain their existing invocation policy.

In the command body, use `{{COMMAND_DIR}}` for bundled resources, for example `{{COMMAND_DIR}}/references/checklist.md`. Installation replaces it with `<host-home>/.airules-command-assets/<name>` for a native command or the Skill's own directory for a fallback. `$ARGUMENTS` remains unchanged; expansion depends on the host and is not guaranteed for fallback Skills.

Sync only updates or removes command files generated by AIRules that have not been modified. It preserves conflicting unmanaged files and user edits and reports an error. `verify` checks generated files and resources; it does not execute a command or establish successful invocation in a host conversation.

## Development

```bash
npm install
npm test
npm run typecheck
npm run lint:check
```

## License

MIT
