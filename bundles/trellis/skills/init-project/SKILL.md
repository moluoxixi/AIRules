---
name: init-project
description: Initialize or reconfigure a repository with official native Trellis project assets, then install the AIRules-owned knowledge workflow and temporary Simplified Chinese task conventions. Use when a user asks to initialize Trellis, install Trellis into a project, add Trellis support for coding platforms, or run the project-level step after installing the AIRules trellis role.
---

# Initialize Native Trellis

Run the role-local wrapper so the official `trellis init` completes before the
AIRules extension is installed. Trellis owns its native generated project
assets. AIRules owns only the knowledge workflow, managed project instruction
block, opt-in local Dashboard launcher, and README usage block installed after native initialization succeeds.

## Workflow

1. Resolve the intended project root. Prefer the repository root when the
   request refers to the current repository. If the location is ambiguous, ask
   the user. Never initialize the user home directory.
2. Inspect `git status --short` and whether `.trellis` already exists. Preserve
   unrelated work. If Trellis is already initialized, explain that the command
   will reconfigure or update it and obtain confirmation unless the user
   explicitly requested that operation.
3. Verify that the selected AIRules project contains this skill. The wrapper
   installs the native CLI under `.airules/trellis/runtime/` on first use.
   It needs Node.js, npm and network access for that step.
4. Obtain the developer identifier used by Trellis. Use a value supplied or
   confirmed by the user; never silently invent one. A detected Git user name
   may be offered as a suggestion, but requires confirmation.
5. Pass `--platform codex` or `--platform claude`. Use `--platform all`
   only if the user selected both. Other platforms are unavailable.
6. Show the resolved project root and exact wrapper command before execution.
   An explicit request to initialize that root is sufficient approval;
   otherwise ask for confirmation.
7. Execute from any directory using the absolute Skill path:

   ```bash
   node "<skill-root>/scripts/run-role-cli.mjs" --project "<project-root>" --platform <platform> --developer <confirmed-developer> <confirmed-native-options>
   ```

   The wrapper runs `trellis init` in the project root, localizes a newly
   generated default bootstrap task, then installs the knowledge workflow and
   README block. It requires at least one platform so the knowledge Skill and
   supported Hook can be projected to the right host.
8. Treat exit code `2` as an AIRules managed-file or README conflict. Preserve
   the affected user file and report it; do not retry with `--force` unless the
   user explicitly authorizes overwriting the managed portion. Propagate every
   other CLI failure without claiming initialization succeeded.
9. Read the wrapper's `freshInitialization`, `bootstrapTaskCreated`, and
   `bootstrapLocalization` fields, then apply Bootstrap Hygiene below.
10. Report the native Trellis, bootstrap hygiene, and AIRules extension results.
    Point out `.trellis/knowledge/sources/` as the document inbox and summarize
    changed paths using `git status --short`. Mention the optional
    `node .trellis/scripts/airules-dashboard.mjs` launcher; do not run it during
    initialization. Do not stage or commit generated
    files unless the user explicitly requests it.

## Bootstrap Hygiene

Automatic organization is allowed only when `freshInitialization` and
`bootstrapTaskCreated` are both `true`, and `bootstrapLocalization.status` is
`updated`. Otherwise audit the spec/task and report findings without changing,
archiving, or deleting them.

For a proven fresh bootstrap:

1. Inspect repository content outside Trellis-generated paths and inspect the
   generated spec. User-selected/custom spec content is an audit-only case.
2. When real source code or established convention documents exist, load and
   follow `trellis-spec-bootstrap`. Reshape `.trellis/spec/` from repository
   evidence, satisfy that skill's done criteria, then run:

   ```bash
   python ./.trellis/scripts/task.py archive --no-commit 00-bootstrap-guidelines
   ```

3. When the repository has no real source or convention evidence, re-read the
   exact generated task and spec paths. If the task still matches the localized
   bootstrap content and the spec still contains only generic placeholders,
   remove exactly `.trellis/spec/` and
   `.trellis/tasks/00-bootstrap-guidelines/`. Report the removed paths and tell
   the user to run `trellis-spec-bootstrap` after project conventions exist.
4. Preserve everything and report the mismatch when either generated area was
   modified after init or the evidence is ambiguous. Other tasks and all paths
   outside the two exact bootstrap targets are never part of cleanup.

## Native Boundary

- Use the project CLI resolved by the wrapper. Do not install a second copy
  with `npx` or a project dependency.
- Let the installed CLI own `.trellis` workflow, commands, skills, agents, and
  native hooks. AIRules localizes the default bootstrap task created during
  first initialization and then applies the evidence-driven hygiene branch
  above; it preserves pre-existing or customized task/spec content.
- Keep AIRules assets under this role-local Skill. Never depend on another role
  or modify an upstream Trellis package during project initialization.
- Preserve `.trellis/knowledge/index.md`, `relations.json`, `sources/`,
  `library/`, and `.state.json` across re-initialization and `--force`.
- The temporary Simplified Chinese task convention is isolated between
  `AIRULES:TRELLIS-ZH-COMPAT` markers in the selected host’s `AGENTS.md` or
  `CLAUDE.md` block. Remove only that inner block after upstream Trellis provides equivalent localization.

## Knowledge extension maintenance

A conflicting runtime script or module prevents registration of a knowledge
hook. The installer removes a matching managed registration on the selected
host and leaves manual commands and unsupported settings intact. Check the
paths listed under `uncheckedHooks` before using an unselected host. Its
registration may still point to the conflicting script.

The private `.trellis/airules-init-manifest.json` records hashes and ownership.
Ordinary merges do not save the original settings. Forced replacements and
older installations can require a private, Git-ignored backup under
`.trellis/.airules-init-backups/`. Keep these files local until removal.
Restoration keeps only permissions allowed by both the original and the
replacement. Older backups without recorded permissions are limited to owner
read/write access on POSIX. An upgrade cannot remove copies of an old
manifest already committed to Git.

If version 1.0 filtered out a manual command, an upgrade can report a settings
conflict. Uninstall restores the original bytes only when the settings still
match the old installer's output exactly. With later edits, keep the backup
and compare the two versions before resolving the conflict.

To remove the knowledge extension from all initialized hosts, run this **before
uninstalling the bundle**, while the initializer is still present. Preview with
`--dry-run` first if needed.

```bash
node "<skill-root>/scripts/install-extension.mjs" --project "<project-root>" --uninstall
```

The command removes managed hooks, instruction blocks, knowledge skills and
scripts. It preserves project knowledge, native initialization and the README
usage block. Exit code `2` leaves the extension in place for conflict resolution.
The bundle uninstaller does not run this command for you.
