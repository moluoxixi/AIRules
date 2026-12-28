"""Read-only Git checks for optional, isolated LW development assignments."""
from functools import lru_cache
import os
from pathlib import Path
import re
import subprocess


def require(value, message):
    if not value:
        raise ValueError(message)


def git(root, *args):
    # A caller's index, checkout or repository override must not change the recorded assignment.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1")
    try:
        result = subprocess.run(["git", "-c", "core.fsmonitor=false", *args], cwd=root, env=env,
                                capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError("无法读取本地 Git 工作区，请保留现场并检查原分工") from error
    require(not result.returncode, "无法核实 Git 工作区、分支或提交，请查原分工：" + args[0])
    return result.stdout.decode("utf-8").rstrip("\r\n")


def commit(value):
    require(isinstance(value, str) and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value),
            "请提供完整 Git 提交号")
    return value


def clean_head(root, name, reason, *paths, untracked="-uno"):
    status = git(root, "status", "--porcelain=v2", "--branch", "--no-ahead-behind", "-z",
                 untracked, "--", ".", *paths).split("\0")
    require("# branch.head " + name in status and name != "(detached)", "当前分支与原分工不一致：" + name)
    require(all(not line or line.startswith("# ") for line in status), reason)
    return commit(next((line.removeprefix("# branch.oid ") for line in status if line.startswith("# branch.oid ")), ""))


# Only results keyed by immutable commit IDs can be reused. Always re-read checkout state.
@lru_cache()
def ancestor(root, earlier, later):
    return git(root, "merge-base", commit(earlier), commit(later)) == earlier


@lru_cache()
def changes(root, base, tip):
    names = git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", "-z", base, tip, "--")
    return set(names.split("\0")) - {""}


def integration(project, split):
    spec = split["git"]
    require(Path(git(project, "rev-parse", "--show-toplevel")).resolve() == project.resolve(),
            "并行集成须从项目仓库根目录核对")
    head = clean_head(project, spec["branch"], "集成分支有未提交变更或合并冲突，请保留现场",
                      ":(exclude).requirements/**")
    require(ancestor(project, spec["base"], head), "集成分支不包含指定基线")
    allowed = {p for assignment in split["parts"] for p in assignment["files"]}
    require(changes(project, spec["base"], head) <= allowed, "集成分支包含本轮分工外的文件")
    return head


def workspace(project, part):
    path = Path(part["worktree"])
    require(path.is_absolute() and path.resolve() == path and path != project.resolve()
            and project.resolve() not in path.parents and path not in project.resolve().parents,
            "须使用项目目录外的独立 worktree 真实绝对路径")
    records = git(project, "worktree", "list", "--porcelain", "-z").split("\0\0")
    require(any(Path(location.removeprefix("worktree ")) == path and
                "branch refs/heads/" + part["branch"] in attrs
                for location, *attrs in (record.split("\0") for record in records)),
            "worktree 未登记在同一仓库或分支不符：" + part["id"])
    require(Path(git(path, "rev-parse", "--show-toplevel")).resolve() == path
            and Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
            == Path(git(project, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve(),
            "worktree 与项目仓库不一致")
    return path


def check_writer(project, split, part, *, candidate=None, retry=False, prerequisites=()):
    head = integration(project, split)
    path = workspace(project, part)
    # A resumed writer may retain confirmed work in its own files only.
    exclude = [":(exclude,literal)" + name for name in part["files"]] if retry else []
    tip = clean_head(path, part["branch"], "worktree 有未核实的改动，请先核对分工和进展", *exclude, untracked="-uall")
    for prior in prerequisites:
        require(ancestor(project, prior, head) and ancestor(project, prior, tip),
                "前置交稿尚未合入集成分支或当前 worktree")
    if candidate is None and not retry:
        require(head == tip, "请先将待派 worktree 快进到集成分支当前版本")
    else:
        base = git(project, "merge-base", head, tip)
        require(ancestor(project, split["git"]["base"], base), "分支与本轮基线不符")
        files = changes(project, base, tip)
        require(files <= set(part["files"]), "分支提交超出分工文件范围")
        if candidate is not None:
            require(files and tip == commit(candidate), "请先核收本分支实际提交，再合入集成分支")
    return path


def integrated(project, split, parts):
    head = integration(project, split)
    for part in parts:
        require(ancestor(project, part["candidate"], head), "尚未合入指定交稿：" + part["id"])
    return head
