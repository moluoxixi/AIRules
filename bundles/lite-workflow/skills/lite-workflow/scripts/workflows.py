"""Discover local Markdown supplements. Nothing in a workflow is executed by this reader."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
import sys


DIRECTORY = Path(".airules/lite-workflow/workflows")


def describe(path):
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("只读取普通 Markdown 文件")
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("单个工作流超过 64 KiB，请拆出外部参考")
    body = raw.decode("utf-8-sig").replace("\r\n", "\n").strip()
    title = re.match(r"# +([^\n]+)", body)
    trigger = re.search(r"^## +触发条件[ \t]*\n(.*?)(?=^#{1,2} |\Z)", body, re.M | re.S)
    if not title or not title[1].strip() or not trigger or not trigger[1].strip():
        raise ValueError("需要一级标题和非空的「## 触发条件」")
    return dict(name=title[1].strip(), when=trigger[1].strip(), id=sha256(raw).hexdigest()), body


def catalog(project, home, task="", read=None):
    entries, conflicts, errors = {}, {}, []
    for scope, root in (("project", project), ("user", home)):
        directory = root.resolve() / DIRECTORY
        try:
            if directory.resolve() != directory or directory.is_symlink():
                raise ValueError("请使用真实目录，不能通过链接加载工作流")
            if not directory.exists():
                continue
            paths = sorted(directory.iterdir())
        except (OSError, ValueError, RuntimeError) as error:
            errors.append(dict(scope=scope, reason=str(error)))
            continue
        for path in paths:
            if path.suffix.lower() != ".md" or path.name.startswith("."):
                continue
            source = dict(scope=scope, file=path.name)
            try:
                header, body = describe(path)
            except (OSError, ValueError) as error:
                errors.append(dict(**source, reason=str(error)))
                continue
            if read == header["id"]:
                return dict(**header, **source, body=body)
            if read or header["id"] in entries:
                continue
            # Only rank obvious matches. Free-form conditions still need the lead's judgement.
            terms = re.split(r"[,，、。\n;；]", header["when"])
            terms = [re.sub(r"^(?:[-*] *)?(?:涉及|包含|修改|新增)?", "", t.strip()) for t in terms]
            hint = any(t and t.casefold() in task.casefold() for t in [header["name"], path.stem, *terms])
            entries[header["id"]] = dict(**header, **source, hint=hint)
            conflicts.setdefault(header["name"].casefold(), []).append(header["id"])
    if read:
        raise ValueError("找不到所选版本，请重新核对工作流目录及本次范围")
    return dict(workflows=sorted(entries.values(), key=lambda e: not e["hint"]),
                conflicts=[ids for ids in conflicts.values() if len(ids) > 1], errors=errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="列出项目及个人工作流的触发条件，或按原摘要读取一份正文")
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--task", default="", help="可选的任务摘要，仅用于排序")
    parser.add_argument("--read", metavar="ID")
    args = parser.parse_args()
    try:
        result = catalog(args.project, Path.home(), args.task, args.read)
        print(json.dumps(result, ensure_ascii=sys.stdout.encoding != "utf-8"))
    except ValueError as error:
        parser.error(str(error))
