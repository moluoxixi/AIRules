"""Read a bundled LW role for native dispatch or an isolated instruction handoff."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys


ROLES = ("lw-pm", "lw-pm-review", "lw-ui", "lw-developer", "lw-code-reviewer",
         "lw-test-designer", "lw-tester", "lw-bugfix")


def definition(project, name):
    # The installed skill is a flattened copy. Only trust the matching AIRules
    # bundle, never a similarly named role supplied by the working directory.
    skill = Path(__file__).resolve().parents[1]
    root = skill.parents[1]
    if root.name != "lite-workflow" or not (root / "role.yaml").is_file():
        # Host links resolve to <AIRules --home>/vendor/skills/lite-workflow.
        if root.name != "vendor" or skill.parent.name != "skills":
            raise ValueError("无法定位 LW 套装的安装目录，请重新安装")
        root = root.parent / "roles" / "lite-workflow"
        if root.resolve() != root:
            raise ValueError("角色套装超出安装目录")
        source = root / "skills" / "lite-workflow"
        for asset in ("SKILL.md", "scripts/role.py", "references/recovery.md"):
            if (skill / asset).read_bytes() != (source / asset).read_bytes():
                raise ValueError("LW 入口与套装版本不一致，请核对安装来源")

    role = root / "agents" / (name + ".toml")
    if role.resolve().parent != root.resolve() / "agents" or role.is_symlink():
        raise ValueError("角色文件超出套装范围")
    data = role.read_bytes()
    text = data.decode("utf-8").replace("\r\n", "\n")
    header, _, instructions = text.partition('\ndeveloper_instructions = """')
    if (not header.startswith(f'name = "{name}"\ndescription = "')
            or not instructions.rstrip().endswith('"""')
            or not instructions.rstrip()[:-3].strip()):
        raise ValueError("LW 角色名称或指令格式不符")

    candidate = project.resolve() / ".codex" / "agents" / role.name
    matched = (candidate.is_file() and candidate.resolve() == candidate
               and candidate.read_bytes() == data)
    # A matching file does not prove the running host registered a named role.
    # An instruction-based handoff always needs the complete, trusted definition.
    return {"name": name, "source": str(role), "sha256": sha256(data).hexdigest(),
            "project_file_matches": matched, "role_toml": text}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--request", help="已登记的本次委派请求号")
    parser.add_argument("--version", help="与请求绑定的版本")
    parser.add_argument("name", choices=ROLES)
    args = parser.parse_args()
    try:
        result = definition(args.project, args.name)
        if args.request is not None or args.version is not None:
            if not all(x and x.strip() and x.isprintable() for x in (args.request, args.version)):
                parser.error("--request 和 --version 必须同时给出非空值")
            result.update(request=args.request, version=args.version)
        # JSON escapes preserve the complete TOML even through an ASCII-only pipe.
        print(json.dumps(result, ensure_ascii=sys.stdout.encoding != "utf-8"))
    except (OSError, ValueError) as error:
        parser.error(str(error))
