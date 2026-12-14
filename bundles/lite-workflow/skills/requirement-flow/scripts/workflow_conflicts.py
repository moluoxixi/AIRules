#!/usr/bin/env python3
"""Read-only inventory of project workflow settings that may conflict with RF + Ponytail full."""
from hashlib import sha256
import json
import os
from pathlib import Path
from runpy import run_path
import re
import stat
import sys

sys.dont_write_bytecode = True
console = run_path(str(Path(__file__).with_name("cli_output.py")))

FORMAT_VERSION = 1
MAX_FILE_BYTES = 1024 * 1024
MAX_FILES = 5000

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".pnpm-store", ".venv", "venv",
    "__pycache__", ".next", ".nuxt", ".output", "dist", "build", "coverage",
    ".cache", ".turbo", ".qoder", ".airules",
}
SKIP_LEGACY_DATA_DIRS = {"tasks", "logs", "history", "knowledge", "memory", "archive", "archives"}
INSTRUCTION_NAMES = {
    "agents.md", "claude.md", "gemini.md", "copilot-instructions.md",
    "cursor_rules.md", ".cursorrules",
}
TEXT_SUFFIXES = {".md", ".markdown", ".txt", ".yaml", ".yml", ".json", ".toml"}
SKILL_ROOTS = (
    ".agents/skills", ".codex/skills", ".claude/skills", ".github/skills",
    ".trellis/skills", ".moluoxixi/skills",
)
AGENT_ROOTS = (
    ".agents/agents", ".codex/agents", ".claude/agents",
    ".trellis/agents", ".moluoxixi/agents",
)
LEGACY_WORKFLOW_FILES = (
    ".trellis/workflow.md", ".trellis/workflow.yaml", ".trellis/workflow.yml",
    ".moluoxixi/workflow.md", ".moluoxixi/workflow.yaml", ".moluoxixi/workflow.yml",
    "workflow.md",
)

LEGACY_RE = re.compile(
    r"(?i)(?:\btrellis\b|\bmoluoxixi\b|\.trellis\b|\.moluoxixi\b|"
    r"trellis[-_/ ](?:start|before[-_]dev|continue|check|finish|channel|implement|research)|"
    r"moluoxixi[-_/ ](?:start|before[-_]dev|continue|check|finish|channel|implement|research))"
)
LEGACY_ENTRY_RE = re.compile(
    r"(?i)(?:\b(?:trellis|moluoxixi)\s+(?:task|workflow|channel|init|start|run|spawn|check|continue|finish)\b|"
    r"\b(?:trellis|moluoxixi)-(?:start|before[-_]dev|continue|check|finish|channel|implement|research)\b|"
    r"\.?(?:trellis|moluoxixi)/(?:scripts|agents|workflow))"
)
ORCHESTRATION_RE = re.compile(
    r"(?i)(?:workflow|phase|phases|stage|stages|task\s*card|task\.py|task\s+start|"
    r"plan\s*(?:->|→|to)\s*(?:execute|implement)|execute\s*(?:->|→|to)\s*finish|"
    r"dispatch|subagent|worker|approval|gate|任务卡|工作流|固定阶段|阶段|计划审批|"
    r"派发|子代理|子 agent|审批|门禁|执行阶段|完成阶段)"
)
DIRECTIVE_RE = re.compile(
    r"(?i)(?:\b(?:must|always|required|mandatory|every task|each task|follow|invoke|run|"
    r"start|use|call|create|dispatch|approve|enforce)\b|必须|每次|始终|一律|强制|"
    r"固定|请使用|调用|启动|遵循|按.{0,24}(?:流程|阶段|工作流)|先.{0,48}再|"
    r"每个任务|所有任务|创建.{0,12}任务|派发.{0,12}(?:agent|代理|子代理)|审批)"
)
NEGATION_RE = re.compile(
    r"(?i)(?:\b(?:do not|don't|never|must not|not use|no longer|without|avoid)\b|"
    r"不要|无需|不再|禁止|不得|不应|不需要|避免|已停用|不使用|不执行|不调用)"
)
GENERIC_FIXED_FLOW_RE = re.compile(
    r"(?i)(?:\b(?:fixed|mandatory|required|every|each)\s+(?:workflow\s+)?(?:phase|stage|step)|"
    r"\b(?:every|each)\s+task\s+(?:must|required|always)\b|"
    r"\b(?:must|required|always)\s+(?:create|open|start)\s+(?:a\s+)?(?:task|ticket)|"
    r"\b(?:plan|planning)\s*(?:->|→|then)\s*(?:execute|implementation)\b|"
    r"\b(?:approval|review)\s+gate\b|每个任务必须|所有任务必须|固定阶段|必须创建任务卡|"
    r"必须先.{0,40}(?:计划|审批|派发).{0,40}(?:执行|实现)|必须经过.{0,20}(?:阶段|审批|门禁))"
)
HOOK_RUNTIME_RE = re.compile(
    r"(?i)(?:\.trellis[/\\]|\.moluoxixi[/\\]|workflow[-_]state|subagent[-_]context|"
    r"\b(?:trellis|moluoxixi)\s+(?:task|workflow|channel|spawn|start|continue|check|finish)\b|"
    r"\b(?:trellis|moluoxixi)-(?:start|before[-_]dev|continue|check|finish|channel)\b)"
)
KNOWLEDGE_HOOK_PATH_RE = re.compile(
    r"(?i)\.(?:trellis|moluoxixi)[/\\]scripts[/\\]knowledge[-_]hook\.py(?![\w./\\-])"
)
SECRET_RE = re.compile(
    r"(?i)(\b(?:token|secret|password|api[_-]?key|authorization)\b\s*[:=]\s*)([^\s,;]+)"
)
BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")


def relative_name(root, path):
    return path.relative_to(root).as_posix()


def scrub(value, limit=240):
    value = SECRET_RE.sub(r"\1<redacted>", value)
    value = BEARER_RE.sub("Bearer <redacted>", value)
    value = " ".join(value.strip().split())
    if len(value) > limit:
        value = value[:limit - 1] + "…"
    return value


def add_warning(report, path, message):
    report["warnings"].append({"path": path, "message": message})
    report["incomplete"] = True


def is_skipped_dir(name):
    return name.casefold() in SKIP_DIRS


def walk_files(root, start, report, *, allowed_suffixes=TEXT_SUFFIXES, skip_legacy_data=False):
    """Yield regular text files under start without following directory symlinks."""
    if start.is_symlink():
        add_warning(report, relative_name(root, start), "符号链接目录未跟随，内容未检查")
        return
    if not start.exists():
        return
    for parent in start.parents:
        if parent == root.parent:
            break
        if parent.is_symlink() or bool(getattr(parent.lstat(), "st_file_attributes", 0) & 0x400):
            add_warning(report, relative_name(root, start), "父目录是链接，目录内容未检查")
            return
        if parent == root:
            break
    if start.is_symlink() or bool(getattr(start.lstat(), "st_file_attributes", 0) & 0x400):
        add_warning(report, relative_name(root, start), "符号链接目录未跟随，内容未检查")
        return
    if not start.is_dir():
        return
    def onerror(error):
        add_warning(report, relative_name(root, Path(error.filename)), "无法遍历目录：" + str(error))

    for current, dirs, names in os.walk(str(start), topdown=True, followlinks=False, onerror=onerror):
        current_path = Path(current)
        kept = []
        for name in sorted(dirs):
            child = current_path / name
            rel_parts = Path(relative_name(root, child)).parts
            if is_skipped_dir(name):
                continue
            if skip_legacy_data and len(rel_parts) > 1 and rel_parts[0] in (".trellis", ".moluoxixi") and name.casefold() in SKIP_LEGACY_DATA_DIRS:
                continue
            if child.is_symlink() or bool(getattr(child.lstat(), "st_file_attributes", 0) & 0x400):
                add_warning(report, relative_name(root, child), "符号链接目录未跟随，内容未检查")
                continue
            kept.append(name)
        dirs[:] = kept
        for name in sorted(names):
            path = current_path / name
            if path.suffix.lower() not in allowed_suffixes and path.name.casefold() not in INSTRUCTION_NAMES:
                continue
            if path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400):
                add_warning(report, relative_name(root, path), "符号链接文件未读取")
                continue
            yield path


def collect_candidates(root, report):
    candidates = {}

    def add(path, kind):
        if path.exists() or path.is_symlink():
            key = relative_name(root, path)
            previous = candidates.get(key)
            if previous is None or kind in ("hooks", "config", "workflow"):
                candidates[key] = kind

    for name in ("README.md", "AGENTS.md", "CLAUDE.md", "GEMINI.md", "copilot-instructions.md", "workflow.md"):
        add(root / name, "instruction" if name != "workflow.md" else "workflow")

    add(root / ".codex/hooks.json", "hooks")
    add(root / ".codex/config.toml", "config")

    for name in LEGACY_WORKFLOW_FILES:
        add(root / name, "workflow")

    # Project instruction files can be nested; skip generated/vendor trees and legacy task history.
    for path in walk_files(root, root, report, allowed_suffixes=TEXT_SUFFIXES, skip_legacy_data=True):
        if path.name.casefold() in INSTRUCTION_NAMES:
            add(path, "instruction")

    # Only inspect project-level skill/agent definitions, not vendor packages or historical task data.
    for name in SKILL_ROOTS:
        for path in walk_files(root, root / name, report, allowed_suffixes={".md", ".markdown", ".yaml", ".yml"}, skip_legacy_data=True):
            add(path, "skill")
    for name in AGENT_ROOTS:
        for path in walk_files(root, root / name, report, allowed_suffixes={".md", ".markdown", ".yaml", ".yml", ".toml"}, skip_legacy_data=True):
            add(path, "agent")

    return sorted(candidates.items())


def read_candidate(root, relpath, report):
    path = root / Path(relpath)
    try:
        info = path.lstat()
    except OSError as error:
        add_warning(report, relpath, "无法读取文件元信息：" + str(error))
        return None
    if stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400):
        add_warning(report, relpath, "符号链接文件未读取")
        return None
    # An explicit candidate can still be reached through a symlinked parent (for example .codex).
    for parent in path.parents:
        if parent == root.parent:
            break
        try:
            parent_info = parent.lstat()
        except OSError as error:
            add_warning(report, relpath, "无法检查父目录：" + str(error))
            return None
        if stat.S_ISLNK(parent_info.st_mode) or bool(getattr(parent_info, "st_file_attributes", 0) & 0x400):
            add_warning(report, relpath, "父目录是链接，未读取")
            return None
        if parent == root:
            break
    if not stat.S_ISREG(info.st_mode):
        add_warning(report, relpath, "不是普通文件，已跳过")
        return None
    if info.st_size > MAX_FILE_BYTES:
        add_warning(report, relpath, "文件超过 1 MiB，已跳过")
        return None
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        descriptor = os.open(str(path), flags)
        with os.fdopen(descriptor, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                add_warning(report, relpath, "打开目标不是普通文件，已跳过")
                return None
            data = stream.read(MAX_FILE_BYTES + 1)
            after = os.fstat(stream.fileno())
    except OSError as error:
        add_warning(report, relpath, "无法读取文件：" + str(error))
        return None
    if len(data) > MAX_FILE_BYTES:
        add_warning(report, relpath, "读取内容超过 1 MiB，已跳过")
        return None
    before_mark = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
    after_mark = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
    if before_mark != after_mark:
        add_warning(report, relpath, "读取期间文件发生变化，结果不完整")
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeError:
        add_warning(report, relpath, "文件不是有效 UTF-8，内容未检查")
        return None


def markdown_visible_lines(content):
    """Ignore fenced examples and HTML comments so examples are not treated as live instructions."""
    content = re.sub(r"<!--.*?(?:-->|\Z)", lambda match: "\n" * match.group(0).count("\n"),
                     content, flags=re.DOTALL)
    inside_fence = False
    fence_char = None
    fence_size = 0
    for number, raw in enumerate(content.splitlines(), 1):
        stripped = raw.lstrip()
        fence = re.match(r"(`{3,}|~{3,})", stripped)
        if fence:
            token = fence.group(1)
            if not inside_fence:
                inside_fence, fence_char, fence_size = True, token[0], len(token)
            elif token[0] == fence_char and len(token) >= fence_size:
                inside_fence, fence_char, fence_size = False, None, 0
            continue
        if not inside_fence:
            yield number, raw


# Split independent directives, not path dots or shared lists of negated objects.
CLAUSE_BOUNDARY_RE = re.compile(
    r"(?i)[;；。！？!?]|\.(?=\s|$)|\b(?:but|however|yet)\b|(?<!不)(?:但是|但)(?=必须|应|请|不要|不得|不再|始终|一律)"
    r"|(?:[,，]\s*|\b(?:and|then|while)\s+|并且|同时|然后)(?=(?:\b(?:always|must|required|never|do not|don't|no longer|avoid|please)\b|必须|始终|一律|不要|不得|不再|无需|不需要|禁止|请使用))"
    r"|(?=\bwithout\b)"
)


def classify_instruction_line(path, kind, line):
    # Negation applies to its own clause. Do not combine unrelated positive
    # words and legacy mentions across clauses into a new instruction either.
    matches = [classify_instruction_clause(clause) for clause in CLAUSE_BOUNDARY_RE.split(line)]
    return max((match for match in matches if match), key=lambda match: (
        match["severity"] == "high", match["category"] == "legacy_workflow_instruction"
    ), default=None)


def classify_instruction_clause(line):
    if NEGATION_RE.search(line):
        return None
    legacy_entry = bool(LEGACY_ENTRY_RE.search(line))
    legacy = bool(LEGACY_RE.search(line))
    generic_flow = bool(GENERIC_FIXED_FLOW_RE.search(line))
    directive = bool(DIRECTIVE_RE.search(line))
    orchestration = bool(ORCHESTRATION_RE.search(line))

    if (legacy and directive) or (legacy_entry and orchestration):
        strong = bool(GENERIC_FIXED_FLOW_RE.search(line) or re.search(
            r"(?i)(?:\b(?:must|required|always|mandatory|every task|each task)\b|必须|每次|强制|固定|一律|请使用|必须先)", line
        ))
        severity = "high" if strong else "medium"
        return {
            "severity": severity,
            "status": "declared",
            "category": "legacy_workflow_instruction",
            "reason": "项目说明中仍有旧工作流的调用或编排要求；它可能与 RF + Ponytail full 的自主执行方式叠加。",
            "next_step": "只复核并调整仍要求旧任务卡、固定阶段或旧派发入口的句子；保留业务规则、权限边界和验证要求。",
        }
    if generic_flow and directive:
        return {
            "severity": "medium",
            "status": "declared",
            "category": "mandatory_orchestration_instruction",
            "reason": "项目说明要求固定阶段、任务卡或审批/派发流程；它可能与 RF 不增加固定阶段的工作方式冲突，但也可能是项目自己的有效治理要求。",
            "next_step": "确认这是否是必须保留的业务/合规门禁；若只是旧代理编排，再仅调整对应入口。",
        }
    return None


def hook_command_conflict(command):
    return bool(HOOK_RUNTIME_RE.search(KNOWLEDGE_HOOK_PATH_RE.sub("", command)))


def iter_json_commands(value, trail=()):
    if isinstance(value, dict):
        for key, child in value.items():
            next_trail = trail + (str(key),)
            if str(key).casefold() == "command" and isinstance(child, str):
                yield child, next_trail
            elif str(key).casefold() == "command" and isinstance(child, list) and all(isinstance(item, str) for item in child):
                yield " ".join(child), next_trail
            else:
                yield from iter_json_commands(child, next_trail)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from iter_json_commands(child, trail + (str(index),))


def hook_event(trail):
    known = {
        "sessionstart", "userpromptsubmit", "pretooluse", "posttooluse", "stop",
        "subagentstart", "subagentstop", "notification", "sessionend",
    }
    for part in trail:
        if part.casefold() in known:
            return part
    return "未识别事件"


TOML_STRING_PATTERN = r"\"(?:\\.|[^\"\\\r\n])*\"|'[^'\r\n]*'"
TOML_STRING_RE = re.compile(TOML_STRING_PATTERN)
TOML_ARRAY_RE = re.compile(
    r"\[\s*(?:(?:" + TOML_STRING_PATTERN + r")(?:\s*,\s*(?:" + TOML_STRING_PATTERN + r"))*\s*,?\s*)?\]"
)


def toml_code_line(line):
    """Return comment-free code and structural characters outside ordinary strings."""
    quote = None
    escaped = False
    outside = []
    for index, char in enumerate(line):
        if quote is not None:
            if escaped:
                escaped = False
            elif quote == '"' and char == "\\":
                escaped = True
            elif char == quote:
                quote = None
        elif char == "#":
            return line[:index], "".join(outside)
        elif char in ('"', "'"):
            quote = char
        else:
            outside.append(char)
    return line, "".join(outside)


def toml_string_value(raw):
    if raw.startswith('"'):
        try:
            return json.loads(raw)
        except ValueError:
            return raw[1:-1]
    return raw[1:-1]


def toml_hook_commands(content):
    lines = content.splitlines()
    section = ""
    index = 0
    while index < len(lines):
        line, outside = toml_code_line(lines[index])
        stripped = line.strip()
        if stripped.startswith("[") and "]" in outside:
            section = stripped.split("]", 1)[0].casefold()
        if "hook" not in section:
            index += 1
            continue
        match = re.match(r"(?i)^\s*command\s*=\s*(.*)$", line)
        if not match:
            index += 1
            continue
        start_line = index + 1
        raw = match.group(1).strip()
        if raw.startswith("["):
            fragments = [raw]
            while "]" not in outside and index + 1 < len(lines):
                index += 1
                code, outside = toml_code_line(lines[index])
                fragments.append(code)
            if "]" not in outside:
                yield start_line, "", section, "多行 command 数组未闭合，无法安全解析"
                index += 1
                continue
            raw = " ".join(fragments).strip()
            if not TOML_ARRAY_RE.fullmatch(raw):
                yield start_line, "", section, "command 数组不是受支持的字符串数组，无法安全解析"
                index += 1
                continue
            command = " ".join(toml_string_value(value.group(0)) for value in TOML_STRING_RE.finditer(raw))
        elif TOML_STRING_RE.fullmatch(raw):
            command = toml_string_value(raw)
        else:
            yield start_line, "", section, "command 不是受支持的字符串或数组，无法安全解析"
            index += 1
            continue
        if command:
            yield start_line, command, section, None
        index += 1


def json_pointer(trail):
    return "".join("/" + part.replace("~", "~0").replace("/", "~1") for part in trail)


def add_finding(report, *, path, line=None, severity, status, category, evidence, reason, next_step, event=None,
                pointer=None):
    finding = {
        "path": path,
        "line": line,
        "severity": severity,
        "status": status,
        "category": category,
        "evidence": scrub(evidence),
        "reason": reason,
        "next_step": next_step,
    }
    if event:
        finding["event"] = event
    if pointer is not None:
        finding["json_pointer"] = pointer
    report["findings"].append(finding)


def bundled_guide(project, relpath, content, report):
    # The guide quotes legacy directives as examples. Still scan local edits.
    if relpath != ".agents/skills/requirement-flow/references/workflow-conflicts.md":
        return False
    receipt = ".airules/lite-workflow.json"
    if not (project / receipt).is_file():
        return False
    try:
        state = json.loads(read_candidate(project, receipt, report) or "{}")
        return (isinstance(state, dict) and state.get("format") == 1 and state.get("role") == "lite-workflow"
                and isinstance(state.get("files"), dict)
                and state["files"].get(relpath) == sha256(content.encode("utf-8")).hexdigest())
    except (ValueError, OSError):
        return False


def scan_project(project):
    report = {
        "format": FORMAT_VERSION,
        "target": "requirement-flow + Ponytail full",
        "project": str(project),
        "read_only": True,
        "runtime_activation_verified": False,
        "incomplete": False,
        "scanned_files": 0,
        "warnings": [],
        "findings": [],
    }
    candidates = collect_candidates(project, report)
    if len(candidates) > MAX_FILES:
        add_warning(report, ".", "候选文件超过 5000 个，扫描已截断")
        candidates = candidates[:MAX_FILES]

    for relpath, kind in candidates:
        content = read_candidate(project, relpath, report)
        if content is None or bundled_guide(project, relpath, content, report):
            continue
        report["scanned_files"] += 1

        if kind == "hooks":
            try:
                parsed = json.loads(content)
            except ValueError as error:
                add_warning(report, relpath, "hooks.json 不是有效 JSON：" + str(error))
                continue
            hook_data = parsed.get("hooks") if isinstance(parsed, dict) else None
            trail_prefix = ("hooks",) if hook_data is not None else ()
            if hook_data is None and isinstance(parsed, dict):
                hook_keys = {str(key).casefold() for key in parsed}
                if hook_keys.intersection({"sessionstart", "userpromptsubmit", "pretooluse", "posttooluse", "subagentstart"}):
                    hook_data = parsed
            for command, trail in iter_json_commands(hook_data if hook_data is not None else {}, trail_prefix):
                if hook_command_conflict(command):
                    add_finding(
                        report, path=relpath, line=content[:content.find(command)].count("\n") + 1 if content.count(command) == 1 else None,
                        severity="high", status="configured", category="legacy_hook_command",
                        evidence="command = " + command,
                        reason="Codex 项目 Hook 配置了旧工作流脚本或命令；对应事件触发时可能自动注入/执行旧编排。静态扫描不能证明当前会话已加载该配置。",
                        next_step="核对该 Hook 的事件、命令和目标文件；只处理冲突的旧 Hook 条目，保留 Ponytail、知识库及其他无关 Hook。",
                        event=hook_event(trail), pointer=json_pointer(trail),
                    )
            continue

        if kind == "config":
            for line_number, command, section, parse_error in toml_hook_commands(content):
                if parse_error:
                    add_warning(report, relpath, parse_error)
                    continue
                if hook_command_conflict(command):
                    add_finding(
                        report, path=relpath, line=line_number, severity="high", status="configured",
                        category="legacy_hook_command", evidence="command = " + command,
                        reason="Codex TOML Hook 配置引用旧工作流入口；事件触发时可能自动执行。静态扫描不能证明当前会话已加载该配置。",
                        next_step="核对该 Hook 的事件和命令；只处理冲突条目，保留其他配置与无关 Hook。",
                        event=section,
                    )
            continue

        if kind == "workflow" and relpath in (".trellis/workflow.md", ".trellis/workflow.yaml", ".trellis/workflow.yml",
                                                ".moluoxixi/workflow.md", ".moluoxixi/workflow.yaml", ".moluoxixi/workflow.yml"):
            add_finding(
                report, path=relpath, severity="medium", status="present_unconfirmed",
                category="legacy_workflow_definition", evidence="存在旧工作流定义文件",
                reason="旧工作流定义仍保留在项目中；它可能被 AGENTS.md、Hook、Skill 或 Agent 引用，但文件存在本身不能证明仍在执行。",
                next_step="检查是否有活动 Hook、项目指令或 Skill 引用它；保留历史任务、日志、业务规范，不要因发现该文件就删除整个目录。",
            )

        legacy_agent_or_skill = kind in ("skill", "agent") and bool(LEGACY_RE.search(relpath))
        if legacy_agent_or_skill:
            add_finding(
                report, path=relpath, severity="medium", status="available_unconfirmed",
                category="legacy_skill_or_agent", evidence="项目级旧工作流 Skill/Agent 定义仍存在",
                reason="旧工作流的 Skill/Agent 仍可被宿主发现或被 Hook/指令调用；仅凭定义文件不能证明它当前已触发。",
                next_step="检查宿主发现路径和调用引用；只调整冲突的入口，保留可复用的业务知识与验证内容。",
            )

        for line_number, line in markdown_visible_lines(content):
            classification = classify_instruction_line(relpath, kind, line)
            if classification:
                add_finding(
                    report, path=relpath, line=line_number,
                    evidence=line,
                    **classification,
                )

    # Keep each JSON hook entry, even when its line, event or redacted evidence is identical.
    seen = set()
    findings = []
    for finding in sorted(report["findings"], key=lambda item: (
        item["path"], item.get("line") or 0, item["category"], item.get("event", "")
    )):
        key = (finding["path"], finding.get("line"), finding["category"], finding.get("event"),
               finding.get("json_pointer"))
        if key not in seen:
            seen.add(key)
            findings.append(finding)
    report["findings"] = findings
    unique_warnings = []
    seen_warnings = set()
    for warning in report["warnings"]:
        key = (warning["path"], warning["message"])
        if key not in seen_warnings:
            seen_warnings.add(key)
            unique_warnings.append(warning)
    report["warnings"] = unique_warnings
    report["summary"] = {
        "total": len(findings),
        "high": sum(1 for item in findings if item["severity"] == "high"),
        "medium": sum(1 for item in findings if item["severity"] == "medium"),
        "warnings": len(report["warnings"]),
    }
    return report


def render_text(report):
    summary = report["summary"]
    lines = [
        "工作流冲突扫描（只读）",
        "项目：" + report["project"],
        "目标：" + report["target"],
        "扫描文件：{}；发现：{}（高优先级 {}，需复核 {}）；警告：{}".format(
            report["scanned_files"], summary["total"], summary["high"], summary["medium"], summary["warnings"]
        ),
        "",
    ]
    if not report["findings"]:
        lines.append("未发现明确的旧编排冲突。")
    for item in report["findings"]:
        label = "高优先级" if item["severity"] == "high" else "需复核"
        location = item["path"] + (":" + str(item["line"]) if item.get("line") else "")
        if item.get("event"):
            location += " [" + item["event"] + "]"
        if item.get("json_pointer"):
            location += " " + item["json_pointer"]
        lines.extend([
            "[{}] {} — {} ({})".format(label, location, item["category"], item["status"]),
            "  证据：" + item["evidence"],
            "  判断：" + item["reason"],
            "  建议：" + item["next_step"],
        ])
    if report["warnings"]:
        lines.append("")
        lines.append("未完整检查的项目：")
        for warning in report["warnings"]:
            lines.append("  - {}：{}".format(warning["path"], warning["message"]))
    lines.extend([
        "",
        "边界：只读取候选文件，不执行 Hook/Skill/Agent/CLI，不创建或修改项目文件；配置存在不等于运行时已触发。",
    ])
    return "\n".join(lines)


def main(argv=None):
    parser = console["ConsoleParser"](description=__doc__)
    parser.add_argument("--project", required=True, help="要检查的项目根目录")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="输出格式，默认 text")
    args = parser.parse_args(argv)
    try:
        project = Path(args.project).expanduser().resolve(strict=True)
        if not project.is_dir():
            raise ValueError("项目路径不是目录：" + str(project))
        report = scan_project(project)
        if args.format == "json":
            console["print_json"](report)
        else:
            console["print_text"](render_text(report), sys.stdout)
        if report["incomplete"]:
            return 2
        return 1 if report["summary"]["total"] else 0
    except (OSError, ValueError) as error:
        console["print_json"]({"error": str(error)}, stream=sys.stderr, indent=None)
        return 2


if __name__ == "__main__":
    sys.exit(main())
