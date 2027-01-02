"""Read a bundled LW role for native dispatch or an isolated instruction handoff."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


ROLES = ("lw-pm", "lw-pm-review", "lw-ui", "lw-architect", "lw-developer", "lw-code-reviewer",
         "lw-test-designer", "lw-tester", "lw-bugfix")
ENTRY_ASSETS = ("SKILL.md", "scripts/role.py", "references/lw-lead.md", "references/flow.md",
                "references/recovery.md", "references/workflows.md", "references/parallel.md", "references/experience.md",
                "scripts/workflows.py")


def project_receipt(root, project, skill):
    # The tool's installed location fixes the only acceptable receipt. A
    # desktop session can start below it, but cannot cross another checkout.
    cwd = project.resolve(strict=True)
    if not cwd.is_dir() or (cwd != root and root not in cwd.parents):
        raise ValueError("LW 入口与所选项目不一致，请使用目标项目内的技能")
    while cwd != root:
        for marker in (".git", ".hg", ".svn", ".jj", ".codex", ".claude", ".agents", ".airules"):
            try:
                (cwd / marker).lstat()
            except FileNotFoundError:
                continue
            raise ValueError("当前工作目录属于嵌套项目，请使用该项目内的 LW 入口")
        cwd = cwd.parent
    receipt = root / ".airules/lite-workflow.json"
    if receipt.resolve() != receipt or not receipt.is_file():
        raise ValueError("缺少有效的 LW 项目安装清单")
    state = json.loads(receipt.read_bytes())
    if (not isinstance(state, dict) or state.get("format") != 1 or state.get("role") != "lite-workflow"
            or not isinstance(state.get("version"), str) or not state["version"]
            or not isinstance(state.get("files"), dict)):
        raise ValueError("LW 项目安装清单无效")
    files = state["files"]
    if state.get("assets", {}).get("layer"):
        common = root / ".airules/common.json"
        if common.resolve() != common or not common.is_file():
            raise ValueError("缺少 Common 项目安装清单")
        shared = json.loads(common.read_bytes())
        prefix = f"{skill.parents[1].name}/skills/grilling/"
        if (shared.get("format") != 1 or shared.get("role") != "common"
                or not isinstance(shared.get("files"), dict)):
            raise ValueError("Common 项目安装清单无效")
        files.update({key: value for key, value in shared["files"].items() if key.startswith(prefix)})
    for name in ENTRY_ASSETS:
        asset = skill / name
        if (asset.resolve() != asset or not asset.is_file()
                or files.get(asset.relative_to(root).as_posix()) != sha256(asset.read_bytes()).hexdigest()):
            raise ValueError("LW 项目入口与安装清单不一致")
    return state


def definition(project, name, *, retired=None):
    if name not in ROLES:
        raise ValueError("无法识别 LW 角色")
    skill = Path(__file__).resolve().parents[1]
    root = skill.parents[1]
    files = None
    claude = root.name == ".claude"
    if root.name in (".agents", ".claude") and skill.parent.name == "skills":
        state = project_receipt(root.parent, project, skill)
        files = state["files"]
        root = root.parent / (".claude" if claude else ".codex")
    elif root.name != "lite-workflow" or not (root / "role.yaml").is_file():
        # Host links resolve to <AIRules --home>/vendor/skills/lite-workflow.
        if root.name != "vendor" or skill.parent.name != "skills":
            raise ValueError("无法定位 LW 套装的安装目录，请重新安装")
        root = root.parent / "roles" / "lite-workflow"
        if root.resolve() != root:
            raise ValueError("角色套装超出安装目录")
        source = root / "skills" / "lite-workflow"
        for asset in ENTRY_ASSETS:
            if (skill / asset).read_bytes() != (source / asset).read_bytes():
                raise ValueError("LW 入口与套装版本不一致，请核对安装来源")

    role = root / "agents" / (name + (".md" if claude else ".toml"))
    if role.resolve() != role or not role.is_file():
        raise ValueError("角色文件超出套装范围")
    data = role.read_bytes()
    if files is not None and files.get(role.relative_to(root.parent).as_posix()) != sha256(data).hexdigest():
        raise ValueError("LW 角色与项目安装清单不一致")
    if retired is not None and files is not None and not claude:
        records = state.get("retiredAgents", {})
        saved = records.get(role.relative_to(root.parent).as_posix()) if isinstance(records, dict) else None
        if isinstance(saved, dict):
            retired.update(saved)
    text = data.decode("utf-8").replace("\r\n", "\n")
    # Check this role's local methods against the same host receipt. Reading a
    # digest never injects skill text or authoring metadata into the handoff.
    if files is not None:
        for key in re.findall(r"^- [^\n]+时，使用 `([a-z][a-z0-9-]*)`。$", text, re.MULTILINE):
            directory = skill.parent / key
            prefix = directory.relative_to(root.parent).as_posix() + "/"
            if prefix + "SKILL.md" not in files:
                raise ValueError(f"LW 岗位技能与安装清单不一致 {key}")
            for path, expected in files.items():
                if not path.startswith(prefix):
                    continue
                item = root.parent / path
                if (item.resolve() != item or directory not in item.parents or not item.is_file()
                        or sha256(item.read_bytes()).hexdigest() != expected):
                    raise ValueError(f"LW 岗位技能与安装清单不一致 {key} ({item.name})")
    if claude:
        header, separator, instructions = text.partition("\n---\n")
        if not header.startswith(f"---\nname: {name}\ndescription:") or not separator or not instructions.strip():
            raise ValueError("LW 角色名称或指令格式不符")
        return {"name": name, "source": str(role), "sha256": sha256(data).hexdigest(),
                "project_file_matches": True, "role_markdown": text}
    header, _, instructions = text.partition('\ndeveloper_instructions = """')
    if (not header.startswith(f'name = "{name}"\ndescription = "')
            or not instructions.rstrip().endswith('"""')
            or not instructions.rstrip()[:-3].strip()):
        raise ValueError("LW 角色名称或指令格式不符")

    candidate = (root.parent if files is not None else project.resolve()) / ".codex" / "agents" / role.name
    matched = (candidate.is_file() and candidate.resolve() == candidate
               and candidate.read_bytes() == data)
    # A matching file does not prove the running host registered a named role.
    # An instruction-based handoff always needs the complete, trusted definition.
    return {"name": name, "source": str(role), "sha256": sha256(data).hexdigest(),
            "project_file_matches": matched, "role_toml": text}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--ownership", action="store_true", help="登记前仅调查需求归属")
    parser.add_argument("--request", help="已登记的本次委派请求号")
    parser.add_argument("--version", help="与请求绑定的版本")
    parser.add_argument("name", choices=ROLES)
    args = parser.parse_args()
    try:
        result = definition(args.project, args.name)
        if args.ownership:
            if args.name != "lw-pm" or args.request is not None or args.version is not None:
                parser.error("--ownership 仅用于登记前的 lw-pm 归属调查")
            result["assignment"] = {
                "stage": "ownership",
                "choices": ["补充已有需求", "新建需求", "独立任务"],
                "instruction": "只读调查，列依据、推荐和理由。将依据和缺口交给主会话合并复述，不直接提问。"
                               "不启动完整 grilling，不另派人、不登记。"
            }
        if args.request is not None or args.version is not None:
            if not all(x and x.strip() and x.isprintable() for x in (args.request, args.version)):
                parser.error("--request 和 --version 必须同时给出非空值")
            result.update(request=args.request, version=args.version)
        # JSON escapes preserve the complete TOML even through an ASCII-only pipe.
        print(json.dumps(result, ensure_ascii=sys.stdout.encoding != "utf-8"))
    except (OSError, ValueError) as error:
        parser.error(str(error))
