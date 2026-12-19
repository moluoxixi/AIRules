#!/usr/bin/env python3
"""预览、确认接入所选 Codex 工作根，或从新桌面会话核实委派原件。"""
import errno
from hashlib import sha256
import os
from pathlib import Path
import re
from runpy import run_path
import secrets
import stat
import subprocess
import sys


SCRIPTS = Path(__file__).resolve().parents[2] / "requirement-flow/scripts"
host = run_path(str(SCRIPTS / "codex_host.py"))
common = run_path(str(SCRIPTS / "panorama.py"))
console = run_path(str(SCRIPTS / "cli_output.py"))
require = common["require"]
PENDING = "独立审核待验证"
INTERRUPTED = "发现接入中断的可能迹象，正式配置可能遗漏其他人的修改。核对前暂停委派核验。"
CHANGED = "核验期间配置、委派限制或生效来源已变化。请核对后新开桌面会话。"
IMPACT = "该工作根和普通子目录的其他 Codex 会话也可能继承深度。LW 最多委派两层。"
RECOVER = "保留设置。能独立创建时由主会话代派并回传，否则暂停依赖项。解决限制后用新桌面会话核验。"


def parse(text):
    try:
        import tomllib
    except ImportError:
        try:
            import tomli as tomllib
        except ImportError:
            try:
                from pip._vendor import tomli as tomllib
            except ImportError:
                raise ValueError("缺少 TOML 解析器。可使用 Python 3.11 以上版本或安装 tomli。") from None
    try:
        return tomllib.loads(text)
    except (ValueError, RecursionError):
        raise ValueError("项目 TOML 无法解析，请先核对原件。") from None


def merge(raw):
    """Insert one assignment, retaining all original bytes. Parse both sides."""
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    text = raw[len(bom):].decode("utf-8")
    expected = parse(text)
    agents = expected.setdefault("agents", {})
    require(isinstance(agents, dict) and "max_depth" not in agents, "项目深度已设置或 agents 格式不符。")
    agents["max_depth"] = 2
    newline = "\r\n" if "\r\n" in text else "\n"

    def candidates():
        # A header-like line inside a multiline string must never become a table.
        name = r"""(?:agents|"agents"|'agents')"""
        header = rf"(?m)^[ \t]*\[[ \t]*{name}[ \t]*\][ \t]*(?:#[^\r\n]*)?(?=\r?$)"
        for found in re.finditer(header, text):
            yield text[:found.end()] + newline + "max_depth = 2" + text[found.end():]
        for found in re.finditer(rf"(?m)^[ \t]*{name}[ \t]*=[ \t]*\{{", text):
            extra = "max_depth = 2" + (", " if len(agents) > 1 else "")
            yield text[:found.end()] + extra + text[found.end():]
        prefix = newline if text and not text.endswith("\n") else ""
        yield text + prefix + "[agents]" + newline + "max_depth = 2" + newline
        yield "agents.max_depth = 2" + newline + text

    for candidate in candidates():
        try:
            if parse(candidate) == expected:
                return bom + candidate.encode()
        except ValueError:
            continue
    raise ValueError("无法确认只有 agents.max_depth 发生变化，请保留原配置。")


def snapshot(root, *, notices=None):
    require(root.is_dir() and root.resolve(strict=True) == root and root.parent != root,
            "请选真实、独立的工作根，不能使用链接或公共根。")
    folder = root / ".codex"
    path = folder / "config.toml"
    home = Path(host["codex_environment"]().get("CODEX_HOME", Path.home() / ".codex")).resolve()
    require(root != Path.home().resolve() and root not in (home, *home.parents)
            and home not in root.parents and folder != home, "不能在用户全局或共用上级写入。")
    try:
        directory_id(folder)
        saved = file_snapshot(path)
    except FileNotFoundError:
        saved = (None, None)
    finally:
        # Record hints even when the official file itself cannot be read.
        if notices is not None:
            check_recovery(root, notices)
    if notices is not None:
        # The scan or the read itself may have overlapped a save.
        try:
            latest = file_revision(path.lstat())
        except FileNotFoundError:
            latest = None
        require(latest == saved[1], CHANGED)
    return saved


def file_revision(info):
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            "配置位置存在链接，保留原件。")
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "配置必须是普通文件，不能使用硬链接。")
    return info.st_dev, info.st_ino, info.st_mtime_ns, stat.S_IMODE(info.st_mode)


def file_snapshot(path, handle=None):
    relative = {"dir_fd": handle} if handle is not None else {}
    info = os.stat(path, follow_symlinks=False, **relative)
    identity = file_revision(info)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags, **relative)
    with os.fdopen(fd, "rb") as stream:
        require(os.path.samestat(info, os.fstat(fd)), "配置文件在读取期间发生变化。")
        raw = stream.read()
    return raw, identity


def directory_id(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            "工作根或配置目录已被替换。")
    return info.st_dev, info.st_ino


def check_recovery(root, result):
    """Look only at names in this .codex. An exact match is a hint, never a trusted backup."""
    folder = root / ".codex"
    root_id = directory_id(root)
    try:
        folder_id = directory_id(folder)
    except FileNotFoundError:
        return
    changed = "检查接入遗留文件时配置目录发生变化，请重新预览。"
    handle = None
    try:
        if os.name == "posix":
            handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            opened = os.fstat(handle)
            require((opened.st_dev, opened.st_ino) == folder_id, changed)
        with os.scandir(folder if handle is None else handle) as entries:
            # POSIX exchange leaves the displaced file at the staging name.
            # Windows replacement and rollback append .old once and twice.
            names = {item.name for item in entries if re.fullmatch(
                r"\.lw-connect-[0-9a-f]{24}(?:(?:\.old){1,2}|\.probe)?", item.name)}
        require(directory_id(root) == root_id and directory_id(folder) == folder_id, changed)
    finally:
        if handle is not None:
            os.close(handle)
    # A lone Darwin probe could not have held the file displaced by exchange.
    paths = sorted(str(folder / name) for name in names if name.removesuffix(".probe") in names)
    if paths:
        result["recovery"] = paths


def project_markers(config):
    markers = config.get("project_root_markers") or []
    require(isinstance(markers, list) and all(isinstance(m, str) and m and Path(m).name == m for m in markers),
            "无法确定项目边界。")
    return set(markers) | {".git", ".hg", ".svn", ".jj", ".codex"}


def scope(root, config):
    markers = project_markers(config)
    for other in config.get("projects") or {}:
        require(root not in Path(other).parents, "该目录下另有 Codex 项目，请缩小工作根。")
    pending = [root]
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as entries:
            for item in entries:
                if item.name in markers:
                    require(directory == root, "存在嵌套项目，请选择更小的工作根。")
                elif item.is_dir(follow_symlinks=False):
                    require(os.name != "nt" or not item.stat(follow_symlinks=False).st_file_attributes & 0x400,
                            "目录边界不明，请缩小工作根。")
                    pending.append(Path(item.path))


def native(root):
    def call(*args):
        answer = subprocess.run(["codex", *args], cwd=root, env=host["codex_environment"](), capture_output=True,
                                text=True, encoding="utf-8", timeout=15)
        require(answer.returncode == 0, "无法确认 Codex 版本或委派开关，请检查本机配置。")
        return answer.stdout.strip()

    version = call("--version").removeprefix("codex-cli ")
    flags = {line.split()[0]: line.split()[-1] for line in call("features", "list").splitlines() if line.strip()}
    return version, flags.get("multi_agent"), flags.get("multi_agent_v2")


def settings(root, cwd, identity):
    version, multi, v2 = native(cwd)
    response = host["rpc"](cwd, "config/read", {"cwd": str(cwd), "includeLayers": True})
    conf, origins, layers = (response.get(k) for k in ("config", "origins", "layers"))
    require(isinstance(conf, dict) and isinstance(origins, dict) and isinstance(layers, list) and layers,
            "缺少宿主生效层或配置来源。")
    folder = root / ".codex"
    trust_key = "projects." + str(root) + ".trust_level"
    trust = origins.get(trust_key, {}).get("name", {})
    trust_level = (conf.get("projects") or {}).get(str(root), {}).get("trust_level")
    trusted = (trust_level == "trusted"
               and trust.get("type") in ("user", "system", "mdm", "enterpriseManaged",
                                         "legacyManagedConfigTomlFromFile", "legacyManagedConfigTomlFromMdm"))
    active = [layer for layer in layers if not layer.get("disabledReason")]
    local = [layer for layer in layers if layer["name"].get("dotCodexFolder") == str(folder)]
    depth = (conf.get("agents") or {}).get("max_depth")
    origin = origins.get("agents.max_depth", {}).get("name")
    features = conf.get("features") or {}
    v2_setting = features.get("multi_agent_v2")
    if isinstance(v2_setting, dict):
        v2_setting = v2_setting.get("enabled")
    disabled = (features.get("multi_agent") is False or (conf.get("agents") or {}).get("enabled") is False
                or multi == "false")
    supported = (re.fullmatch(r"0\.177\.\d+|0\.176\.0-alpha\.10", version) is not None
                 and multi == "true" and v2 == "false" and v2_setting in (None, False))
    explicit = any(layer["name"]["type"] != "packagedDefaults"
                   and "max_depth" in (layer["config"].get("agents") or {}) for layer in active)
    layer_ids = [(layer["name"], layer["version"], bool(layer.get("disabledReason"))) for layer in layers]
    # Layer versions alone may stay unchanged when an effective override or its origin changes.
    controls = {trust_key: trust_level, "agents.max_depth": depth,
                "agents.enabled": (conf.get("agents") or {}).get("enabled"),
                "features.multi_agent": features.get("multi_agent"),
                "features.multi_agent_v2": features.get("multi_agent_v2")}
    sources = {key: origins.get(key) for key in (*controls, "features.multi_agent_v2.enabled")}
    source = [host["codex_environment"]().get("CODEX_HOME"), layer_ids, identity, multi, v2, controls, sources]
    result = {"codex": version, "trusted": trusted, "depth": depth, "source": origin,
              "enabled": not disabled, "supportsDepth": supported, "explicit": explicit,
              "layer": local[0]["version"] if len(local) == 1 and local[0] in active else None,
              "layersHash": sha256(common["canonical"](source).encode()).hexdigest()}
    return conf, result


def inspect(root, cwd=None, *, notices=None):
    if notices is None:
        notices = {}
    raw, identity = snapshot(root, notices=notices)
    if raw is not None:
        parse(raw.decode("utf-8-sig"))
    path = root / ".codex/config.toml"
    try:
        config, result = settings(root, cwd or root, identity)
    finally:
        # A save or interrupted exchange can overlap either host lookup.
        if cwd is not None:
            require(snapshot(root, notices=notices) == (raw, identity), CHANGED)
    if "recovery" in notices:
        result["recovery"] = notices["recovery"]
    if cwd and cwd != root:
        markers = project_markers(config)
        while cwd != root:
            require(root in cwd.parents and str(cwd) not in (config.get("projects") or {})
                    and not any(os.path.lexists(cwd / marker) for marker in markers),
                    "当前目录属于嵌套项目，请按实际工作根分别核验。")
            cwd = cwd.parent
    result["before"] = sha256(raw).hexdigest() if raw is not None else None
    result.update(status="preserved", next=RECOVER)
    if not result["trusted"] or (raw is not None and not result["layer"]):
        result["reason"] = "工作根未单独受信任或本地配置层未启用。请由用户在 Codex 核实信任。"
    elif not result["enabled"]:
        result["reason"] = "已关闭委派，尊重现有选择。"
    elif not result["supportsDepth"]:
        result["reason"] = "宿主使用 V2 或无法确认支持深度设置，按新会话实际能力核验。"
    elif result["explicit"]:
        if type(result["depth"]) is int and result["source"] and result["depth"] >= 2:
            result.update(status="reused", reason="沿用已有深度，LW 最深两层。")
        else:
            result["reason"] = "已有显式委派限制或生效层冲突。"
    elif result["source"] and result["source"]["type"] != "packagedDefaults":
        result["reason"] = "深度来源不明，保留设置。"
    elif cwd is not None:
        result["reason"] = "尚未设置深度，以实际委派回执为准。"
    else:
        scope(root, config)
        for target in (root, path.parent, path):
            if target.exists():
                require(target.stat().st_mode & 0o222 and os.access(target, os.W_OK),
                        "工作根或配置只读，请核实写入权限。")
        proposed = merge(raw or b"")
        result["after"] = sha256(proposed).hexdigest()
        place = (directory_id(root), directory_id(path.parent) if path.parent.exists() else None)
        stamp = sha256(common["canonical"]([str(root), place, identity, result]).encode()).hexdigest()[:16]
        require(all(c.isprintable() for c in str(root)), "工作根名称包含控制字符。")
        sentence = f"确认接入 {root}{host['CONNECT_SUFFIX']} [{stamp}]"
        require(host["DECISION"].fullmatch(sentence), "工作根过长，无法生成完整的接入确认句。")
        result.update(status="preview", sentence=sentence, reason="仅补缺失的两层委派设置。", next=IMPACT)
        return result, (raw, identity, place, proposed)
    return result, None


def rename_at(source, target, handle, *, exclusive):
    """Rename within the pinned directory, without a check-then-rename fallback."""
    try:
        import ctypes
    except ImportError:
        raise ValueError("本机缺少原子重命名接口，已停止写入。") from None
    # RENAME_EXCL (Darwin) and RENAME_NOREPLACE (Linux) differ. Both
    # RENAME_SWAP and RENAME_EXCHANGE use flag 2 for existing files.
    names = {"darwin": ("renameatx_np", 4), "linux": ("renameat2", 1)}
    name, no_replace = names.get(sys.platform, (None, None))
    rename = name and getattr(ctypes.CDLL(None, use_errno=True), name, None)
    require(rename is not None, "本机无法原子独占创建配置，已停止写入。" if exclusive else
            "本机无法在替换时保留被换出的文件，已保留配置。")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(handle, os.fsencode(source), handle, os.fsencode(target), no_replace if exclusive else 2):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def publish_new(source, target, handle):
    """Install the staged file in one step, never leaving two hard links."""
    if os.name == "nt":
        os.rename(source, target)  # On Windows this fails if target already exists.
    else:
        rename_at(source, target, handle, exclusive=True)


def exchange(source, target, handle):
    """Atomically publish and keep the exact file displaced by this operation."""
    if os.name == "nt":
        import ctypes
        backup = source.with_name(source.name + ".old")
        replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
        replace.argtypes = [ctypes.c_wchar_p] * 3 + [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
        replace.restype = ctypes.c_int
        if not replace(str(target), str(source), str(backup), 0, None, None):
            failure = ctypes.WinError(ctypes.get_last_error())
            if os.path.lexists(backup):
                raise ValueError(f"未能替换配置，请先核对保留的原件 {backup}。") from failure
            raise failure
        return backup
    rename_at(source, target, handle, exclusive=False)
    return source


def matches(path, handle, expected):
    try:
        return file_snapshot(path, handle) == expected
    except (ValueError, OSError):
        return False


def darwin_idle(path, handle, inode):
    """Probe a private name only. A busy unlink must never consume the old file."""
    unsupported = "无法核实配置占用。请在支持 AT_NODELETEBUSY 和同目录硬链接的 macOS 上重新预览。"
    try:
        import ctypes
        unlink = ctypes.CDLL(None, use_errno=True).unlinkat
    except (ImportError, AttributeError, OSError):
        raise ValueError(unsupported) from None
    unlink.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    unlink.restype = ctypes.c_int
    probe = path.with_name(path.name + ".probe")
    try:
        os.link(path, probe, src_dir_fd=handle, dst_dir_fd=handle, follow_symlinks=False)
    except OSError as error:
        raise ValueError(f"{unsupported}请核对 {probe}。") from error

    def check_link():
        info = os.stat(probe, dir_fd=handle, follow_symlinks=False)
        require((info.st_dev, info.st_ino) == inode and info.st_nlink == 2
                and os.path.samestat(info, os.stat(path, dir_fd=handle, follow_symlinks=False)),
                f"临时文件已变化，请核对 {probe}。")

    check_link()
    if unlink(handle, os.fsencode(probe), 0x4000) == 0:  # AT_NODELETEBUSY
        return True
    error = ctypes.get_errno()
    check_link()
    os.unlink(probe, dir_fd=handle)
    require(error == errno.EBUSY, unsupported)
    return False


def removable(path, handle, expected):
    if not matches(path, handle, expected):
        return False
    # Once swapped out, config.toml no longer opens this inode. Refuse
    # outstanding descriptors on Darwin. Recheck for a writer that closed
    # between the first comparison and the kernel's busy check.
    if sys.platform == "darwin" and not darwin_idle(path, handle, expected[1][:2]):
        return False
    return matches(path, handle, expected)


def publish(root, original, identity, place, proposed):
    folder = root / ".codex"
    changed = "配置已发生并发变化或仍被占用，请保存并关闭相关文件后重新预览。"
    require(snapshot(root) == (original, identity) and directory_id(root) == place[0], changed)
    created = place[1] is None
    if created:
        folder.mkdir(mode=0o700)
    folder_id = directory_id(folder)
    require(created or folder_id == place[1], changed)
    handle = None
    try:
        # Pin the directory for publication and cleanup even if a competing
        # process renames it and substitutes a link while the file is staged.
        base = folder
        if os.name == "posix":
            handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            opened = os.fstat(handle)
            require((opened.st_dev, opened.st_ino) == folder_id, changed)
            base = Path(".")
        relative = {"dir_fd": handle} if handle is not None else {}
        name = base / (".lw-connect-" + secrets.token_hex(12))
        path = base / "config.toml"
        fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, **relative)
        owned = None
        try:
            with os.fdopen(fd, "wb") as stream:
                owned = os.fstat(fd)
                if identity and sys.platform == "darwin":
                    # Reject a kernel which ignores the flag before swapping.
                    require(not darwin_idle(name, handle, (owned.st_dev, owned.st_ino)),
                            "本机无法识别配置占用，已停止写入。请升级系统后重新预览。")
                stream.write(proposed)
                stream.flush()
                os.fsync(stream.fileno())
                if identity:
                    if os.name == "posix":
                        os.fchmod(fd, identity[-1])
                    else:
                        os.chmod(name, identity[-1])
            require(snapshot(root) == (original, identity) and directory_id(root) == place[0]
                    and directory_id(folder) == folder_id, changed)
            staged = file_snapshot(name, handle)
            require(staged[0] == proposed and staged[1][:2] == (owned.st_dev, owned.st_ino), changed)
            if identity:
                # Directory locks do not bind editors. Verify the displaced
                # inode and bytes, including saves after the last snapshot.
                displaced = exchange(name, path, handle)
                name = None
                try:
                    restore = not removable(displaced, handle, (original, identity))
                    if restore:
                        require(matches(path, handle, staged), changed)
                        displaced = exchange(displaced, path, handle)
                        require(removable(displaced, handle, staged), changed)
                    os.unlink(displaced, **relative)
                except (OSError, ValueError) as error:
                    raise ValueError(f"并发保护未完成，请核对配置及保留的文件 {folder / displaced} 后重新预览。{error}") from error
                if restore:
                    raise ValueError(changed)
            else:
                try:
                    publish_new(name, path, handle)
                except FileExistsError as error:
                    raise ValueError(changed) from error
                except OSError as error:
                    raise ValueError(f"无法原子独占创建配置，已停止写入。{error}") from error
                name = None
        finally:
            if name is not None and owned is not None:
                # A competing writer may have replaced even the staging name.
                try:
                    remaining = os.stat(name, follow_symlinks=False, **relative)
                except FileNotFoundError:
                    pass
                else:
                    if os.path.samestat(owned, remaining):
                        os.unlink(name, **relative)
    except BaseException:
        if created:
            try:
                if directory_id(folder) == folder_id:
                    folder.rmdir()
            except (OSError, ValueError):
                pass
        raise
    finally:
        if handle is not None:
            os.close(handle)


def thread(project, identity):
    value = host["rpc"](project, "thread/read", {"threadId": identity, "includeTurns": False}).get("thread")
    require(isinstance(value, dict) and value.get("id") == identity, "无法核实桌面会话。")
    return value


def apply(project, root, result, change):
    sentence = result["sentence"]
    decision = host["require_decision"](project, sentence)
    require(thread(project, decision["thread"]).get("cliVersion") == result["codex"],
            "桌面会话与检查所用 Codex 版本不同，请使用同版新会话复核。")
    with common["writer_lock"](root):
        current, candidate = inspect(root)
        if current.get("recovery") != result.get("recovery"):
            if "recovery" in current:
                result["recovery"] = current["recovery"]
            raise ValueError("接入遗留文件已变化，请重新预览。")
        require(current == result and candidate == change, "工作根、配置或生效来源已变化，请重新预览。")
        host["require_decision"](project, sentence, previous=decision)
        publish(root, *change)
    result.update(status="written-unverified", decision=decision, next=RECOVER,
                  reason="已写入，尚未核实生效层。")
    updated, _ = inspect(root, root)
    if "recovery" in updated:
        result["recovery"] = updated["recovery"]
    require(updated["before"] == result["after"] and updated["status"] == "reused"
            and updated["depth"] == 2 and updated["source"].get("dotCodexFolder") == str(root / ".codex"),
            "已写入项目文件，未确认项目深度生效。请重新检查配置来源。")
    result.update(status="written", depth=2, layer=updated["layer"], source=updated["source"],
                  explicit=True, layersHash=updated["layersHash"], reason="已回读项目深度 2。请新开桌面会话核实独立委派。")


def proxy_request(project, main, owner, request, result, review_start, reviewer):
    """A sibling reviewer alone cannot prove that the author requested a proxy."""
    reason = "缺少审核员创建前的原始请审或受限依据，请核查原请求，不要重复创建。"
    activities = {}
    with host["session"](project) as call:
        turns = call("thread/turns/list", {"threadId": owner, "limit": 1,
                                          "sortDirection": "asc", "itemsView": "summary"}).get("data")
        require(isinstance(turns, list) and len(turns) == 1 and isinstance(turns[0], dict), reason)
        turn = turns[0]
        answers = host["_final_answers"](call, owner, turn, reason, direction="asc", activities=activities)
    # The first turn commissioned the review. An acknowledgement or a later
    # proposal cannot substitute for it, even if the text is identical.
    _, original = answers[turn["id"]]
    require(original, reason)
    end = original.get("completedAtMs")
    if end is None and type(turn.get("completedAt")) is int:
        end = turn["completedAt"] * 1000 + 999
    require(type(end) is int and 0 < end < review_start, reason)
    proposal = common["parse_json"](original["text"])
    require(isinstance(proposal, dict) and proposal.get("reason") in ("depth-limit", "spawn-refused")
            and proposal == {"request": request, "candidate": "P0-1a", "reviewerRole": "lw-pm-review",
                             "delegation": "unavailable", "reason": proposal["reason"]}, reason)
    ref = host["require_receipt"](project, owner, original["text"], parent=main, role="lw-pm", probe_peer=reviewer)
    require(ref["turn"] == turn["id"] and ref["item"] == original["id"]
            and ref["sha256"] == sha256(original["text"].encode()).hexdigest(), reason)
    failed = []
    for (turn_id, item_id), item in activities.items():
        if item["type"] == "subAgentActivity":
            require(item.get("kind") and item["kind"] != "started", reason)
            continue
        require(item.get("tool"), reason)
        if item["tool"] != "spawnAgent":
            continue
        marker = "LW-REQUEST " + request + " P0-1a"
        markers = [line for line in (item.get("prompt") or "").splitlines() if line.startswith("LW-REQUEST ")]
        require(turn_id == turn["id"] and item.get("senderThreadId") == owner
                and markers == [marker]
                and item.get("status") == "failed" and item.get("receiverThreadIds") == []
                and item.get("agentsStates") == {} and type(item.get("completedAtMs")) is int
                and 0 < item["completedAtMs"] <= end, reason)
        failed.append(item_id)
    if proposal["reason"] == "depth-limit":
        require(not failed and result["supportsDepth"] and type(result["depth"]) is int
                and result["depth"] == 1 and result["source"], reason)
        return {"request": ref, "depth": 1, "source": result["source"]}
    require(len(failed) == 1, reason)
    return {"request": ref, "failed": failed[0]}


def probe_answer(project, reviewer, request):
    """Locate the probe even after a follow-up. require_receipt checks for conflicts."""
    reason = "回执与当前核验题或版本不符。"
    with host["session"](project) as call:
        page = call("thread/turns/list", {"threadId": reviewer, "limit": 1,
                                          "sortDirection": "desc", "itemsView": "summary"})
        turns = page.get("data")
        require(isinstance(turns, list) and len(turns) == 1, reason)
        answers = host["_final_answers"](call, reviewer, turns[0], reason)
        for _, item in answers.values():
            if not item:
                continue
            text = item["text"]
            review = host["_answer_payload"](text)
            if (isinstance(review, dict) and review.get("request") == request
                    and review.get("candidate") == "P0-1a"):
                require(isinstance(review.get("findings"), list) and len(review["findings"]) >= 2
                        and all(isinstance(x, str) and x.strip() for x in review["findings"]), reason)
                return text, review
    raise ValueError(reason)


def verify(project, root, result, owner, reviewer):
    require("recovery" not in result, INTERRUPTED)
    main = host["main_thread"](project)
    current = thread(project, main)
    require(current.get("cliVersion") == result["codex"], "桌面与检查所用 Codex 版本不一致。")
    path = root / ".codex/config.toml"
    if path.exists():
        require(current["createdAt"] > int(path.stat().st_mtime), "请在最后一次配置变动后新开桌面会话。")
    key = [main, str(root), str(project), result["before"], result["layersHash"], result["codex"]]
    request = "LW-" + sha256(common["canonical"](key).encode()).hexdigest()[:16]
    result.update(request=request, main=main, next="请按接入说明核对同题只读审核的两份原始回执。")
    if not owner and not reviewer:
        return
    require(owner and reviewer and len({main, owner, reviewer}) == 3, "需要两名全新独立执行者的会话标识。")
    require(result["enabled"], "委派已关闭，请保留限制。")
    parent = thread(project, reviewer).get("parentThreadId")
    require(parent in (main, owner), "审核员与当前工作根的派发链不符。")
    if parent == owner:
        require(not result["explicit"] or not result["supportsDepth"]
                or result["status"] == "reused", "直接请审与当前委派限制不符。")
    text, review = probe_answer(project, reviewer, request)
    author = dict(parent=main, role="lw-pm")
    audit = dict(parent=parent, role="lw-pm-review")
    if parent == main:
        author["probe_peer"] = reviewer
        audit["probe_peer"] = owner
    host["require_child"](project, owner, request=request, version="P0-1a", **author)
    child = host["require_child"](project, reviewer, request=request, version="P0-1a", **audit)
    if parent == main:
        result["restriction"] = proxy_request(project, main, owner, request, result, child["createdAtMs"], reviewer)
    checked = host["require_receipt"](project, reviewer, text, **audit)
    ack = common["canonical"]({"reviewer": reviewer, "result": review})
    received = host["require_receipt"](project, owner, ack, **author)
    result.update(delegation="已验证可直派" if parent == owner else "主会话代派",
                  reviewer=checked, owner=received, findings=review["findings"],
                  next="对照原题检查两处问题和恢复条件。该结论仅覆盖本次目录与会话链路。")


def verify_current(project, root, result, owner, reviewer):
    # Keep the request and both receipts private until their inputs have been
    # read again. A mismatched receipt alone still needs the current request.
    probe = result.copy()
    try:
        verify(project, root, probe, owner, reviewer)
    finally:
        if "request" in probe:
            current, _ = inspect(root, project, notices=result)
            require("recovery" not in result, INTERRUPTED)
            if current != result:
                result.update(current)
                raise ValueError(CHANGED)
            result.update(probe)


def connect(command, project, root, owner=None, reviewer=None):
    root = Path(root).absolute()
    project = Path(project).resolve()
    info = {"root": str(root), "path": str(root / ".codex/config.toml"), "project": str(project),
            "impact": IMPACT, "delegation": PENDING}
    result = {}
    try:
        if command == "verify":
            require(project == root or root in project.parents, "请在待验工作根或其普通子目录新开桌面会话。")
        with host["fixed_environment"]():
            result, change = inspect(root, project if command == "verify" else None, notices=result)
            if command == "apply" and change:
                apply(project, root, result, change)
            elif command == "verify":
                verify_current(project, root, result, owner, reviewer)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        info.update(error=str(error))
    except (KeyError, TypeError, AttributeError):
        info.update(error="宿主记录缺少有效字段，请核实原件与版本。")
    if "error" in info:
        if result.get("status") != "written-unverified":
            result["status"] = "blocked"
        result.update(next=RECOVER, reason=info["error"])
        if command == "verify" and "request" not in result:
            result["next"] = "暂停核验，保留设置和原件。核对配置、来源及读取权限后用新桌面会话复核。"
    if "recovery" in result:
        result.pop("request", None)
        if result["status"] in ("reused", "written"):
            result["reason"] = INTERRUPTED
        elif result["reason"] != INTERRUPTED:
            result["reason"] = INTERRUPTED + result["reason"]
        paths = "、".join(result["recovery"])
        result["next"] = (f"请保留正式配置 {info['path']} 和待核对项 {paths}。先核实归属，勿执行文件或跟随链接。"
                          "经本人确认后手动恢复或合并修改，将已核实的遗留文件移到项目外妥善保管，再重新预览并用新桌面会话核验。")
    return {**info, **result}


def main():
    parser = console["ConsoleParser"](description=__doc__)
    parser.add_argument("action", choices=("inspect", "apply", "verify"))
    parser.add_argument("--project", type=Path, required=True, help="桌面主会话工作目录")
    parser.add_argument("--root", type=Path, action="append", required=True, help="选定的工作根，可重复")
    parser.add_argument("--owner", help="发起只读请审的 lw-pm 会话")
    parser.add_argument("--reviewer", help="实际 lw-pm-review 审核会话")
    args = parser.parse_args()
    if Path(__file__).resolve().parents[3].name == ".claude":
        if args.action != "inspect":
            parser.error("Claude Code 无法使用 Codex 桌面接入与回执核验，未写入配置。")
        role = run_path(str(Path(__file__).with_name("role.py")))
        project = args.project.resolve(strict=True)
        if any(root.resolve(strict=True) != project for root in args.root):
            parser.error("请在对应的 Claude Code 项目内核查角色。")
        checked = [role["definition"](project, name)["name"] for name in role["ROLES"]]
        console["print_json"]({"host": "claude", "project": str(project), "roles": checked,
                               "verified_approvals": False, "note": "仅核对项目角色。正式审批需要 Codex 桌面会话。"})
        return 0
    if args.action == "verify" and len(args.root) != 1:
        parser.error("在新会话中逐个核验工作根。")
    if args.action != "verify" and (args.owner or args.reviewer):
        parser.error("只有 verify 使用会话号。")
    results = [connect(args.action, args.project, root, args.owner, args.reviewer)
               for root in dict.fromkeys(args.root)]
    console["print_json"]({"roots": results})
    return int(any("error" in value for value in results))


if __name__ == "__main__":
    raise SystemExit(main())
