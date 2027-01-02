"""Read-only Codex Desktop boundary. Never submit prompts, set trust or edit a thread.

A reference locates a decision, it cannot grant permission. Trust the running
desktop and the local Codex installation, not callers' files or command text.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import queue
import re
from runpy import run_path
import shlex
import subprocess
import sys
import threading
import time

READ_METHODS = {"config/read", "hooks/list", "thread/read", "thread/items/list", "thread/turns/list"}
DESKTOP = "Codex Desktop"
PAGE_SIZE = 100
MAX_PAGES = 1024
TOO_LONG = "无法在核验上限内查完会话。请新开同项目主会话接手，重新确认当前范围，旧单缺证时暂停重派。"
MANUAL = "无法核实原生问答。请本人在主会话单独发送完整确认句原文。"
_environment = ContextVar("codex_environment", default=None)
DECISION = re.compile(r"确认([^\r\n\x00]{1,512}) \[([0-9a-f]{16})\]")
# Mirror lifecycle.display(), sentence() and their callers. Only the fixed
# action and field layout express intent. Words inside labels are business data.
LABEL = r"[\w.·-]{1,36}"
SHORT_ID = r"[\w-][\w.-]{35}·[0-9a-f]{16}"
OBJECT = rf"(?:{LABEL}|{SHORT_ID})"
SCOPE = rf"{LABEL}(?:、{LABEL})*"
ASSIGNMENT = rf"(?:独立任务|(?:新建|补充){LABEL} (?:[\w-][\w.-]*|{SHORT_ID}) 正式版[0-9]+)"
APPROVAL = rf"目标[0-9]+ 版{LABEL} {LABEL} {SCOPE}"
TDD_HINT = "含 TDD 测试入口及可观察结果（{} 项） "
CASES = rf"(?:{TDD_HINT.format('[1-9][0-9]*')})?{APPROVAL}"
SOLUTION = rf"技术方案[1-9][0-9]* 选项{LABEL}"
START = rf"(?:{SOLUTION} )?{APPROVAL}"
START_SUFFIX = " 含范围内修复与复验"
CONNECT_SUFFIX = " 并仅在该根 .codex/config.toml 补 agents.max_depth = 2"
ROUND_ACTIONS = {"采用用例", "按方案开工", "归档任务", "延期任务", "恢复延期任务", "按现有规则局部改字并自检"}
INTENT = rf"(?:开发至交付|仅做方案) {LABEL} {SCOPE} {ASSIGNMENT}"
HINTS = {
    "需求并授权": INTENT, "继续原授权": INTENT,
    "登记任务": ASSIGNMENT, "补充关联": ASSIGNMENT, "新建需求": rf"待审草案 {LABEL}",
    "保存项目全景新版结构": r"当前项目修订[0-9]+",
    "采用用例": CASES, "按方案开工": START + START_SUFFIX,
    "采用技术方案": SOLUTION + " 不开工", "归档技术方案": SOLUTION + " 不开工",
    "归档任务": rf"(?:局部改字|(?:按本轮已审用例全部实测通过后 )?目标[0-9]+ {LABEL} {SCOPE})",
    "归档整项需求": rf"目标[0-9]+ 任务{SCOPE}",
    "归档需求说明": rf"目标[0-9]+ 设计{LABEL}", "归档原型": rf"目标[0-9]+ 设计{LABEL}",
    "延期任务": SCOPE, "恢复延期任务": SCOPE,
    "补录现有事实": rf"(?:业务功能|需求条款) 第[0-9]+版 {LABEL} {LABEL} 第[0-9]+行",
    "按现有规则局部改字并自检": rf"{LABEL}改为{LABEL}",
}
MISSING = "无法核实本项目的 Codex 桌面主会话。请在启动本次工作的原会话核实后重试。"
UNLOADED = "无法核实本单首次角色加载前已终止。请查原创建、首轮命令和回执，已加载的用 created 接续，缺证时暂停重派。"
ROLE_TOOL = Path(__file__).resolve().parents[2] / "lite-workflow/scripts/role.py"


def require(value, reason):
    if not value:
        raise ValueError(reason)


def codex_environment(environment=None):
    """Resolve the caller's CODEX_HOME before changing a child's working directory."""
    if Path(__file__).resolve().parents[3].name == ".claude":
        raise ValueError("Claude Code 项目不能使用 Codex 会话核验，正式审批与委派凭据须在 Codex 桌面核验。")
    if environment is None:
        pinned = _environment.get()
        if pinned is not None:
            return pinned
        environment = os.environ
    env = dict(environment)
    if "CODEX_HOME" in env:
        home = env["CODEX_HOME"]
        require(isinstance(home, str) and home.strip(), "请核实 CODEX_HOME 指向的用户配置目录。")
        env["CODEX_HOME"] = str(Path(home).resolve())
    return env


@contextmanager
def fixed_environment():
    """Keep one home for preview, locked recheck, publication and readback."""
    token = _environment.set(codex_environment())
    try:
        yield
    finally:
        _environment.reset(token)


@contextmanager
def session(cwd, timeout=15, environment=None):
    """Reuse one initialized connection within a check. Never cache a decision."""
    end = time.monotonic() + timeout
    proc = subprocess.Popen(["codex", "app-server", "--stdio"], cwd=cwd, env=codex_environment(environment),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            text=True, encoding="utf-8", bufsize=1)
    inbox = queue.Queue()

    def listen():
        try:
            for line in proc.stdout:
                inbox.put(line)
        except (OSError, ValueError):
            pass
        finally:
            inbox.put(None)

    reader = threading.Thread(target=listen, daemon=True)
    reader.start()
    seq = 0

    def call(method, params=None):
        nonlocal seq
        require(method in READ_METHODS or (seq == 0 and method == "initialize"), "仅可调用 Codex 只读接口")
        seq += 1
        proc.stdin.write(json.dumps({"method": method, "id": seq, "params": params}) + "\n")
        proc.stdin.flush()
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(TOO_LONG)
            try:
                line = inbox.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError("Codex app-server timed out: " + method + "。 " + TOO_LONG) from None
            require(line is not None, "Codex app-server 提前结束，请复核本机版本。")
            msg = json.loads(line)
            require(isinstance(msg, dict), "Codex 响应格式未知")
            if msg.get("id") != seq or "method" in msg:
                continue
            require("error" not in msg and isinstance(msg.get("result"), dict),
                    "Codex 无法返回可信的只读记录，请检查版本与访问范围。" + method)
            return msg["result"]

    try:
        call("initialize", {"clientInfo": {"name": "airules-lw-inspect", "version": "1.0"},
                            "capabilities": {"experimentalApi": True, "requestAttestation": False}})
        proc.stdin.write('{"method":"initialized"}' + "\n")
        proc.stdin.flush()
        yield call
        if time.monotonic() >= end:
            raise TimeoutError(TOO_LONG)
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=0.25)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        reader.join(timeout=1)
        proc.stdout.close()


def rpc(cwd, method, params, timeout=15, environment=None):
    require(method in READ_METHODS, "仅可调用 Codex 只读接口")
    with session(cwd, timeout, environment) as call:
        return call(method, params)


def _thread(call, project, identity, *, candidate=False):
    require(isinstance(identity, str) and identity, MISSING)
    t = call("thread/read", {"threadId": identity, "includeTurns": False}).get("thread")
    require(isinstance(t, dict) and t.get("id") == identity and t.get("originator")
            and "attachedToThreadId" in t and "forkedFromId" in t
            and isinstance(t.get("cwd"), str) and Path(t["cwd"]).is_absolute(), MISSING)
    local = (t["originator"] == DESKTOP and t["attachedToThreadId"] is None and t["forkedFromId"] is None
             and Path(t["cwd"]).resolve(strict=True) == Path(project).resolve(strict=True))
    if candidate and not local:
        return None
    require(local, MISSING)
    return t


def _root(call, project, identity):
    t = _thread(call, project, identity)
    require(t.get("threadSource") == "user" and t.get("source") == "vscode"
            and t.get("parentThreadId", "?") is None and t.get("sessionId"), MISSING)
    return t


def _main(call, project):
    identity = os.environ.get("CODEX_THREAD_ID")
    t = _root(call, project, identity)
    require(t["sessionId"] == os.environ.get("CODEX_SESSION_ID")
            and os.environ.get("CODEX_INTERNAL_ORIGINATOR_OVERRIDE") == DESKTOP
            and os.environ.get("CODEX_TOOL_CALL_ID"), MISSING)
    return identity


def main_thread(project):
    with session(project) as call:
        return _main(call, project)


def require_main(project, thread):
    """Verify an earlier owner for inspection, without transferring any approval."""
    with session(project) as call:
        _main(call, project)
        return _root(call, project, thread)["id"]


def _pages(call, method, params, reason, *, limit=PAGE_SIZE):
    """Consume at most 102,400 rows, within the shared connection deadline."""
    cursor = None
    seen = set()
    for index in range(MAX_PAGES):
        page = call(method, {**params, "cursor": cursor, "limit": limit})
        rows = page.get("data")
        require(isinstance(rows, list) and len(rows) <= limit and "nextCursor" in page, reason)
        following = page["nextCursor"]
        require(rows or (cursor is None and following is None), reason)
        if following is not None:
            require(isinstance(following, str) and following.strip() and following not in seen, reason)
            require(index + 1 < MAX_PAGES, TOO_LONG)
            seen.add(following)
        yield rows
        if following is None:
            return
        cursor = following


def _item_rows(rows, seen):
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("item"), dict), MISSING)
        turn, item = row.get("turnId"), row["item"]
        require(all(isinstance(x, str) and x for x in (turn, item.get("type"), item.get("id"))), MISSING)
        key = (turn, item["id"])
        require(key not in seen, MISSING)
        seen.add(key)
        yield turn, item


def _items(call, identity, direction="desc", *, limit=PAGE_SIZE):
    seen = set()
    for rows in _pages(call, "thread/items/list", {"threadId": identity, "sortDirection": direction},
                       MISSING, limit=limit):
        yield from _item_rows(rows, seen)


def _decision_head(rows):
    """Keep identities and decision evidence, ignoring changes to live tool output."""
    require(isinstance(rows, list) and len(rows) <= PAGE_SIZE, MISSING)
    head = []
    for turn, item in _item_rows(rows, set()):
        evidence = None
        if item["type"] == "userMessage":
            evidence = item.get("clientId"), item.get("content")
        elif item["type"] == "agentMessage" and item.get("questions"):
            evidence = item.get("phase"), item["questions"]
        if evidence:
            evidence = sha256(json.dumps(evidence, sort_keys=True).encode()).digest()
        head.append((turn, item["id"], item["type"], evidence))
    return head


def _ref(thread, turn, item, text):
    require(all(isinstance(i, str) and i for i in (thread, turn, item.get("id"))), MISSING)
    return dict(thread=thread, turn=turn, item=item["id"], sha256=sha256(text.encode()).hexdigest())


def _user_text(item):
    content = item.get("content")
    require(isinstance(item.get("clientId"), str) and item["clientId"].strip()
            and isinstance(content, list) and len(content) == 1
            and isinstance(content[0], dict) and content[0].get("type") == "text"
            and isinstance(content[0].get("text"), str), "请在主会话直接发送完整确认句。")
    return content[0]["text"].strip()


def _unique(pairs):
    require(len(dict(pairs)) == len(pairs), "审核回执有重复字段。")
    return dict(pairs)


def _reply(text):
    """This text alone is never proof, even with a plausible native question ID."""
    match = re.fullmatch(r"<send_user_message_question_reply>\s*(.+?)\s*</send_user_message_question_reply>",
                         text, re.S)
    require(match, MANUAL)
    try:
        rows = json.loads(match[1], object_pairs_hook=_unique)
        require(isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict)
                and set(rows[0]) == {"questionItemId", "question", "answer"}
                and all(isinstance(v, str) and v.strip() for v in rows[0].values()), MANUAL)
        key = json.loads(rows[0]["questionItemId"])
    except (ValueError, RecursionError):
        raise ValueError(MANUAL) from None
    require(isinstance(key, list) and len(key) == 3 and key[0] == "request_user_input_async"
            and isinstance(key[1], str) and re.fullmatch(r"call_[\w-]+", key[1])
            and type(key[2]) is int and key[2] == 0, MANUAL)
    return key[1], rows[0]["question"], rows[0]["answer"]


def _check_question(item, reply):
    identity, title, answer = reply
    questions = item.get("questions")
    require(item["id"] == identity and item.get("phase") == "final_answer"
            and isinstance(questions, list) and len(questions) == 1 and isinstance(questions[0], dict)
            and questions[0].get("title") == title, MANUAL)
    options = questions[0].get("options")
    require(isinstance(options, list) and all(isinstance(option, str) for option in options)
            and options.count(answer) == 1, MANUAL)


def _decision(line, reason, *, recorded=False):
    """Identify a generated action. A syntactically valid sibling is never a grant."""
    match = isinstance(line, str) and DECISION.fullmatch(line)
    require(match, reason)
    action, _, body = match[1].partition(" ")
    stamp = match[2]
    if action == "接入":
        root = body.removesuffix(CONNECT_SUFFIX)
        require(root != body and root.isprintable() and Path(root).is_absolute(), reason)
        return (action, root), stamp
    if action == "保存业务地图":
        require(re.fullmatch(r"[\w ·.-]{1,80} · [0-9]+ 份资料的索引与解读", body), reason)
        return (action,), stamp
    fields = re.fullmatch(rf"{LABEL} ({OBJECT}) (?:第([1-9][0-9]*)轮 )?(.+)", body)
    # A retired instruction may share the recorded message of an old decision.
    # It is never itself a valid target, or a substitute for a new decision.
    if recorded and action == "调整修复上限":
        require(fields and not fields[2] and re.fullmatch(r"上限[0-9]+轮", fields[3]), reason)
        return (action, fields[1], None), stamp
    require(action in HINTS and fields and bool(fields[2]) == (action in ROUND_ACTIONS), reason)
    obj, number, hint = fields.groups()
    pattern = HINTS[action]
    # sentence() limits the hint to 290 characters. A long scope can end at
    # its separator or midway through the fixed suffix, never in free text.
    if len(hint) == 290:
        if action == "按方案开工":
            scope, sep, suffix = hint.rpartition(" ")
            if START_SUFFIX.startswith(sep + suffix) and re.fullmatch(START, scope):
                hint = scope
            pattern = START
        if "、" in pattern and hint.endswith("、"):
            hint = hint[:-1]
    require(len(hint) <= 290 and re.fullmatch(pattern, hint), reason)
    return ("需求并授权" if action == "继续原授权" else action, obj, number), stamp


# Match a whole message. Neither a question nor a bare "continue" is a grant,
# and neither can hide an earlier withdrawal or a second instruction.
INQUIRY = re.compile(
    r"(?:请问[，, ]?)?(?:现在|目前|当前)?"
    r"(?:(?:什么|啥)?(?:进度|进展)(?:呢|如何|怎么样|怎样|到哪(?:一步|里)?)?了?|"
    r"(?:做|进行|开发|改|处理)?到哪(?:一步|里)?了|还要多久|(?:做|改|进行|处理)得怎么样了?|"
    r"(?:做完|完成|结束|搞定|改完|做好|跑完)了吗|"
    r"(?:能|可以)?(?:给我看|看|查|汇报|说|同步)一下(?:当前|现在的?)?(?:进度|进展)吗?|"
    r"为什么(?:要)?(?:这样|这么)(?:设计|做|改)|解释一下(?:原因|这个方案|当前方案))[？?。]?"
)


def require_decision(project, sentence, *, previous=None, archived=False, retired=(), question=None):
    """Accept only complete, generated approval lines. Never search substrings."""
    target, fingerprint = _decision(sentence, "请先预览操作，取得含具体范围与版本指纹的确认句。")
    reason = "未找到当前范围的明确同意，或后来有变更。请核实后在主会话单独回复完整确认句。"
    known = {fingerprint: sentence}
    heads = {}
    legacy = None
    if previous is not None and len(target) == 3 and len(target[1]) > 36:
        # A pre-upgrade line can only attest the exact item already recorded.
        legacy = sentence.replace(" " + target[1] + " ", " " + target[1][:36] + " ", 1)

    def checked_lines(text, ref):
        original = ref == previous
        # Only replay can pass a separately recorded setting. Bind the entire
        # user message to the original thread, turn, item and content digest.
        stamps = {stamp for old, stamp in retired if previous and ref == old}
        lines = text.splitlines()
        require(lines, reason)
        if legacy and original and legacy in lines:
            # Do not overlook a later revision expressed using the old key.
            old_key = _decision(legacy, reason)[0]
            require(all(line == legacy or _decision(line, reason, recorded=original)[0] != old_key
                        for line in [*known.values(), *lines]), reason)
            lines = [sentence if line == legacy else line for line in lines]
        for line in lines:
            key, stamp = _decision(line, reason, recorded=original or bool(stamps))
            if key[0] == "调整修复上限" and not original:
                require(stamp in stamps, reason)
            require(known.setdefault(stamp, line) == line and (key != target or line == sentence), reason)
        return lines

    def read(method, params):
        page = call(method, params)
        if not archived and params["cursor"] is None:
            thread = params["threadId"]
            new = _decision_head(page.get("data"))
            more = page.get("nextCursor") is not None
            if thread in heads:
                # A prefix of tool activity is safe only while the old head
                # and the rest of the overlapping page are still identifiable.
                old, continued = heads[thread]
                require(old and len(new) >= len(old) and old[0] in new, reason)
                offset = new.index(old[0])
                require(not any(row[-1] for row in new[:offset]) and new[offset:] == old[:len(new) - offset]
                        and more == (continued or offset + len(old) > len(new)), reason)
            else:
                heads[thread] = new, more
        return page

    def scan(thread):
        found = None
        pending = {}
        paired = set()
        unmatched = set()
        had_user = False
        for turn, item in _items(read, thread):
            # Newest first. A native answer needs its earlier question even if
            # either event crosses a page boundary. Tools may run between them.
            if item["type"] == "agentMessage" and item.get("questions"):
                if turn in pending:
                    _check_question(item, pending.pop(turn))
                    paired.add(turn)
                else:
                    require(turn not in paired, MANUAL)
                    unmatched.add(turn)
                continue
            if item["type"] != "userMessage":
                continue
            require(turn not in pending, MANUAL)
            # Earlier conversation cannot withdraw a later direct decision.
            # Still exhaust pagination and verify any pending native binding.
            skip = found or (archived and (turn != previous["turn"] or item["id"] != previous["item"]))
            if skip:
                content = item.get("content")
                if (turn not in paired or not isinstance(content, list) or len(content) != 1
                        or not isinstance(content[0], dict) or content[0].get("type") != "text"):
                    continue
            text = _user_text(item)
            if INQUIRY.fullmatch(text) or (previous and text in ("继续", "继续吧", "按原计划继续")):
                continue
            if text.startswith("<send_user_message_question_reply>"):
                require((turn not in unmatched or archived) and item["content"][0].get("text_elements") == [], MANUAL)
                pending[turn] = _reply(text)
                text = pending[turn][2]
                if not skip and target[0] == "需求并授权" and sentence in text.splitlines():
                    require(text == sentence and question == pending[turn][1], MANUAL)
            if skip:
                continue
            had_user = True
            ref = _ref(thread, turn, item, text)
            if sentence in checked_lines(text, ref) and (previous is None or previous == ref):
                found = ref
        require(not pending, MANUAL)
        require(had_user, reason)
        return found

    with session(project) as call:
        identity = _main(call, project)
        if archived:
            # Historical attribution only. Never use this branch to locate a new grant.
            require(sentence.startswith(("确认归档整项需求 ", "确认采用用例 ", "确认按方案开工 ", "确认采用技术方案 ",
                                         "确认需求并授权 ", "确认继续原授权 ", "确认延期任务 "))
                    and isinstance(previous, dict) and set(previous) == {"thread", "turn", "item", "sha256"},
                    "只能按原回执回查已正式收录的历史决定")
            identity = _root(call, project, previous["thread"])["id"]
        found = scan(identity)
        require(found, reason)
        # Stable cursors may hide a later change while scanning a long history.
        if not archived:
            next(_items(read, identity), None)
        return found


def _role_command(project, item, role, binding):
    """Return the actual marker arguments, or None for a different command."""
    if not isinstance(item.get("command"), str):
        return None
    try:
        words = shlex.split(item["command"])
        if len(words) == 3 and words[1] in ("-lc", "-c") and words[0] in (
                "/bin/bash", "/bin/zsh", "/bin/sh", "/usr/bin/bash", "/usr/bin/zsh", "bash", "zsh", "sh"):
            words = shlex.split(words[2])
        if len(words) not in (6, 10) or words[1] != "-B" or words[3] != "--project":
            return None
        if (words[0] not in {"python3", "python", "python.exe", "python3.exe"}
                and not (Path(words[0]).is_absolute() and Path(words[0]).resolve() == Path(sys.executable).resolve())):
            return None
        base = Path(item["cwd"])
        root = base if words[4] in ("$PWD", "${PWD}") else base / words[4]
        if not base.is_absolute() or (base / words[2]).resolve() != ROLE_TOOL or root.resolve() != Path(project).resolve():
            return None
        args = words[5:]
        if len(args) == 5:
            if role is None:
                # A competing load binds a request even under a different role.
                role = args[-1] if args[0] == "--request" else args[0]
            if args[0] == role:
                args = [*args[1:], role]
            if args[0::2] != ["--request", "--version", role] or not args[1] or not args[3]:
                return None
            if binding and (args[1], args[3]) != binding:
                return None
            return dict(request=args[1], version=args[3])
        return {} if args == [role] and not binding else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _opening(call, child, reason, *, check_role):
    """Check the complete history without retaining the detailed tool outputs."""
    identity, created = child["id"], child.get("createdAt")
    page = call("thread/turns/list", {"threadId": identity, "limit": 1,
                                      "sortDirection": "asc", "itemsView": "summary"})
    turns = page.get("data")
    require(type(created) is int and isinstance(turns, list) and len(turns) == 1
            and isinstance(turns[0], dict) and type(turns[0].get("startedAt")) is int
            and turns[0]["startedAt"] >= created, reason)
    first = turns[0]

    def check(item):
        require(isinstance(item, dict) and item.get("type") and item["type"] != "userMessage", reason)
        start = item.get("startedAtMs")
        require(start is None or (type(start) is int and start >= created * 1000), reason)

    order = {}
    for turn in _turns(call, identity, first, reason, "asc"):
        order[turn["id"]] = len(order)
        require(isinstance(turn.get("items"), list), reason)
        for item in turn["items"]:
            check(item)

    def details():
        previous = 0
        for turn, item in _items(call, identity, "asc"):
            require(turn in order and order[turn] >= previous, reason)
            previous = order[turn]
            check(item)
            if turn == first["id"] and check_role:
                yield item

    return first, _first_command((first["items"] if check_role else (), details()), reason)


def _before_tool(item):
    return item["type"] == "reasoning" or (item["type"] == "agentMessage" and item.get("phase") == "commentary")


def _first_command(views, reason):
    """Either list may omit the command. Neither may place another tool before it."""
    command, kinds = {}, {}
    earliest = None
    for items in views:
        seen = set()
        first, answered = True, False
        for item in items:
            key = item.get("id")
            require(isinstance(key, str) and key and key not in seen
                    and kinds.setdefault(key, item["type"]) == item["type"], reason)
            seen.add(key)
            if _before_tool(item):
                continue
            if item["type"] == "agentMessage" and item.get("phase") == "final_answer":
                answered = True
                continue
            require(not answered, reason)
            start = item.get("startedAtMs")
            if start is not None:
                earliest = start if earliest is None else min(earliest, start)
            if first:
                require(item["type"] == "commandExecution", reason)
                for field in ("id", "command", "cwd", "status", "exitCode", "startedAtMs",
                              "completedAtMs", "aggregatedOutput"):
                    if item.get(field) is not None:
                        value = command.setdefault(field, item[field])
                        require(type(value) is type(item[field]) and value == item[field], reason)
                first = False
    start = command.get("startedAtMs")
    require(start is None or start == earliest, reason)
    return command


def _loaded_role(project, item, spawn, role, *, binding=None, history_start=None):
    """Trust the installed definition and the first native command, never a later echo."""
    library = run_path(str(ROLE_TOOL))
    require(role in library["ROLES"], "无法识别执行角色。")
    retired = {}
    definition = library["definition"](Path(project), role, retired=retired if history_start is not None else None)
    native = spawn.get("agent_role") == role and definition["project_file_matches"]
    if spawn.get("agent_role") and not native:
        return False
    if item.get("status") != "completed" or type(item.get("exitCode")) is not int or item["exitCode"] != 0:
        return False
    args = _role_command(project, item, role, binding)
    if args is None:
        return False
    try:
        output = _json(item["aggregatedOutput"])
        # Earlier CLIs omitted TOML for a matching project file. Only
        # native creation under that named role can attest such a record.
        actual = json.loads(output)
        if native and "role_toml" not in actual:
            definition.pop("role_toml")
        if history_start is not None and actual.get("sha256") != definition["sha256"]:
            # A verified in-place upgrade records the exact replaced bytes.
            # Never let an old instruction authorize a new dispatch or probe.
            digest = actual.get("sha256")
            until = retired.get(digest)
            started = item.get("startedAtMs")
            if not (type(started) is int and type(until) is int
                    and 0 < history_start <= started < until <= time.time_ns() // 1_000_000
                    and isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest)):
                return False
            if "role_toml" in definition:
                text = actual.get("role_toml")
                if not isinstance(text, str) or "\r" in text or not any(
                        sha256(raw.encode()).hexdigest() == digest for raw in (text, text.replace("\n", "\r\n"))):
                    return False
                definition["role_toml"] = text
            definition["sha256"] = digest
        return output == _json(json.dumps({**definition, **args}))
    except (ValueError, KeyError, TypeError):
        return False


def _unmarked_load(call, project, parent, identity, binding, earliest, *, prior=False, include_prior=False):
    """Return True for a competing load, False for an unrelated start, None if unresolved."""
    try:
        child = _thread(call, project, identity, candidate=True)
    except (ValueError, FileNotFoundError, PermissionError):
        return False if prior else None
    if child is None:
        return False
    source = child.get("source")
    agent = source.get("subAgent") if isinstance(source, dict) else None
    spawn = agent.get("thread_spawn") if isinstance(agent, dict) else None
    # Creation is recorded in seconds. Keep the finer event evidence when
    # that second straddles the opening, otherwise use the receiver's clock.
    created = child.get("createdAt")
    if type(created) is int:
        prior = created < int(earliest) or (prior and created < earliest)
    if (child.get("threadSource") not in (None, "subagent") or child.get("parentThreadId") not in (None, parent)
            or (isinstance(spawn, dict) and spawn.get("parent_thread_id") not in (None, parent))
            or (prior and not include_prior)):
        return False
    unknown = False if prior else None
    if (not child.get("threadSource") or not child.get("parentThreadId") or not isinstance(spawn, dict)
            or not spawn.get("parent_thread_id")):
        return unknown
    turns = next(_pages(call, "thread/turns/list", {"threadId": identity, "sortDirection": "asc",
                                                    "itemsView": "summary"}, MISSING, limit=1))
    first = turns[0] if turns else {}
    require(not turns or (isinstance(first, dict) and first.get("id")
                          and isinstance(first.get("items"), list)), MISSING)

    def action(items):
        for item in items:
            require(isinstance(item, dict) and item.get("type"), MISSING)
            if not _before_tool(item):
                return item

    def details():
        # A first turn can start between the two calls. Even then, never
        # promote a later turn's command or search an unrelated transcript.
        first_id = first.get("id")
        for turn, item in _items(call, identity, "asc", limit=1):
            if first_id is None:
                first_id = turn
            if turn != first_id:
                break
            yield item

    brief, detail = action(first.get("items", ())), action(details())
    if not (brief or detail) and first.get("status") not in ("completed", "failed", "cancelled"):
        return unknown
    # A command and its working directory may be split across the two views.
    # Neither an echoed result nor a later role lookup can bind this thread.
    incomplete = False
    for item, other in ((brief, detail), (detail, brief)):
        if item and item["type"] == "commandExecution":
            if other and other["type"] == item["type"] and item.get("id") and item["id"] == other.get("id"):
                item = {**other, **{k: v for k, v in item.items() if v is not None}}
            if _role_command(project, item, None, binding):
                return True
            if not item.get("command") or not item.get("cwd"):
                incomplete = True
    return unknown if incomplete else False


def _check_unmarked(call, project, parent, events, binding, *, identity=None, probe_peer=None, earliest=0,
                    include_prior=False):
    """Join starts by receiver before looking up unlabelled, potentially competing launches."""
    candidates, earlier, current = set(), set(), set()
    opening_us = round(earliest * 1_000_000)
    identified = {identity, parent, probe_peer}
    # Absence must be proved even before the first proxy-open. A restriction
    # can arrive after an attempted launch, with no matching failure event.
    check_absence = identity is None
    unresolved = False
    for event in events.values():
        lower = event.get("startedAtMs")
        malformed = False
        if event["type"] == "subAgentActivity" and event.get("kind") == "started":
            receivers = [event.get("agentThreadId")]
            upper = lower
        elif event["type"] == "collabAgentToolCall":
            tool, sender, status = event.get("tool"), event.get("senderThreadId"), event.get("status")
            if ((isinstance(tool, str) and tool.strip() and tool != "spawnAgent")
                    or (isinstance(sender, str) and sender.strip() and sender != parent)):
                continue
            receivers, states = event.get("receiverThreadIds"), event.get("agentsStates")
            actor = event.get("agentThreadId")
            # An empty failure needs affirmative evidence and no trace of an executor.
            if status == "failed" and receivers == [] and states == {} and actor is None:
                continue
            if not isinstance(receivers, list):
                malformed = receivers is not None
                receivers = []
            if isinstance(states, dict):
                receivers = [*receivers, *states]
            elif states is not None:
                malformed = True
            if actor is not None:
                receivers = [*receivers, actor]
            # The call brackets the receiver's start. Its return time is
            # only an upper bound, never proof of a post-opening start.
            upper = event.get("completedAtMs") if status in ("completed", "failed", "cancelled") else None
        else:
            continue
        if type(upper) is int and (upper < 0 or (type(lower) is int and upper < lower)):
            upper = None
        missing = malformed or not receivers or not all(isinstance(r, str) and r.strip() and r != parent
                                                       for r in receivers)
        receivers = {r for r in receivers if isinstance(r, str) and r.strip()}
        path, prompt = event.get("agentPath"), event.get("prompt")
        if ((isinstance(path, str) and re.fullmatch(r"lw_[0-9a-f]{16}", path.rsplit("/", 1)[-1]))
                or (isinstance(prompt, str) and any(re.fullmatch(r"LW-REQUEST \S+ \S+", line)
                                                   for line in prompt.splitlines()))):
            # The caller already adjudicates explicit markers and hashed names.
            identified.update(receivers)
            continue
        # Without an identity there is no receiver to reconcile on another
        # page. Only an upper bound before the request can exclude the start.
        if missing and (type(upper) is not int or upper * 1000 >= opening_us):
            unresolved = True
        if type(lower) is int and lower * 1000 >= opening_us:
            current.update(receivers)
        elif type(upper) is int and upper * 1000 < opening_us:
            earlier.update(receivers)
            # A restricted owner knew the request before proxy-open. Also
            # check the opening second when proving absence or dating a
            # receiver from a call alone. Other old events need no lookup
            # unless a second observation makes this receiver a candidate.
            boundary = upper // 1000 == int(earliest)
            if not include_prior and not (boundary and (check_absence or event["type"] == "collabAgentToolCall")):
                continue
        candidates.update(receivers)
    for other in candidates - identified:
        # A crossing or undated call must not erase an exact earlier start.
        # Conflicting positive evidence still requires resolving the load.
        prior = other in earlier and other not in current
        competing = _unmarked_load(call, project, parent, other, binding, earliest,
                                   prior=prior, include_prior=include_prior or prior)
        require(not competing, "发现同单启动事件，请核实所有执行者及原件，暂停登记或重派。")
        unresolved |= competing is None
    # A known actor can be inspected while another start is unresolved.
    # Proving absence or issuing a replacement needs a stronger result.
    require(not (check_absence and unresolved),
            "原派发者有待查的启动事件，请在原会话核实首轮及执行者归属，暂停认定未创建或重派。")
    return unresolved


def _creation(call, project, child, parent, spawn, binding, since, reason, probe_peer=None):
    created = child.get("createdAt")
    require(type(created) is int, reason)
    earliest = 0
    if since is not None:
        require(isinstance(since, str), reason)
        date = datetime.fromisoformat(since.replace("Z", "+00:00"))
        require(date.utcoffset() is not None, reason)
        earliest = date.timestamp()
        require(created >= int(earliest), reason)
    identity = child["id"]
    marker = "LW-REQUEST " + " ".join(binding) if binding else None
    tag = "lw_" + sha256(marker.encode()).hexdigest()[:16] if marker else None
    started, marked = None, False
    path = spawn.get("agent_path")
    require(path is None or isinstance(path, str), reason)
    name = (path or "").rsplit("/", 1)[-1]
    if marker and re.fullmatch(r"lw_[0-9a-f]{16}", name):
        require(name == tag, reason)
        marked = True
    events = _activities(call, parent)
    for row in events.values():
        start = row["type"] == "subAgentActivity" and row.get("kind") == "started"
        if not start and not (row["type"] == "collabAgentToolCall" and row.get("tool") == "spawnAgent"):
            continue
        receivers = [row.get("agentThreadId")] if start else row.get("receiverThreadIds")
        if not isinstance(receivers, list) or identity not in receivers:
            # A formal request has one executor. Only the proxy connection
            # probe checks a named pair, each with its own role and original.
            other = row.get("agentPath")
            require(not (path and other == path), reason)
            named = tag and isinstance(other, str) and other.rsplit("/", 1)[-1] == tag
            if named or (marker and isinstance(row.get("prompt"), str) and marker in row["prompt"].splitlines()):
                require(probe_peer and receivers == [probe_peer]
                        and (start or (row.get("senderThreadId") == parent and row.get("status") == "completed")),
                        "同单出现其他创建记录，请核实所有执行者及原件，暂停登记或重派。")
            continue
        _isolation(row, reason)
        if start:
            require(row.get("agentPath") and row["agentPath"] == spawn.get("agent_path")
                    and type(row.get("startedAtMs")) is int and row["startedAtMs"] >= created * 1000, reason)
        else:
            require(receivers == [identity] and row.get("senderThreadId") == parent
                    and row.get("status") == "completed" and row.get("agentPath") in (None, path), reason)
        # A tool call can omit its own timestamp when activity supplies it.
        # Inspect both views in either order, even across different pages.
        stamp = row.get("startedAtMs")
        if stamp is not None:
            require(type(stamp) is int and stamp >= earliest * 1000, reason)
            started = stamp if started is None else min(started, stamp)
        if binding and row.get("prompt") is not None:
            require(isinstance(row["prompt"], str), reason)
            markers = [line for line in row["prompt"].splitlines() if line.startswith("LW-REQUEST ")]
            require(markers == [marker], reason)
            marked = True
    require(started is not None, reason)
    unresolved = binding and _check_unmarked(call, project, parent, events, binding, identity=identity,
                                              probe_peer=probe_peer, earliest=earliest)
    return started, marked, unresolved


def _isolation(spawn, reason):
    explicit = None
    for key in ("fork_context", "forkContext", "fork_turns", "forkTurns"):
        if key in spawn:
            context = key in ("fork_context", "forkContext")
            require(spawn[key] is False if context else spawn[key] == "none", reason)
            explicit = "fork_context=false" if context else "fork_turns=none"
    return explicit or "desktop-new-thread"


def _unloaded(call, project, identity, role, binding, first, marked, turn):
    """Prove that the first turn stopped without loading the role or performing other work."""
    require(turn.get("id") == first and isinstance(turn.get("items"), list), UNLOADED)
    items = []
    for turn_id, item in _items(call, identity, "asc"):
        require(turn_id == first, UNLOADED)
        items.append(item)
    # A turn summary may omit details. It cannot contradict the command or hide a final answer.
    for item in turn["items"]:
        require(isinstance(item, dict) and item.get("type"), UNLOADED)
        if item["type"] == "commandExecution":
            fields = ("id", "type", "command", "cwd", "status", "exitCode")
            require(item.get("id") and any(all(row.get(k) == item[k] for k in fields if k in item)
                                           for row in items), UNLOADED)
        else:
            items.append(item)
    failed, answers = None, []
    for item in items:
        if _before_tool(item):
            continue
        if item["type"] == "agentMessage" and item.get("phase") == "final_answer":
            text = item.get("text")
            require(isinstance(text, str), UNLOADED)
            # Only the dispatch layer knows the stage-specific report schema.
            # Keep both native views for that check, including a summary-only answer.
            if text not in answers:
                answers.append(text)
            continue
        output = item.get("aggregatedOutput") or ""
        require(not failed and item["type"] == "commandExecution" and item.get("id")
                and _role_command(project, item, role, binding)
                and item.get("status") in ("failed", "cancelled", "completed")
                and type(item.get("exitCode")) is int and item["exitCode"] != 0
                and isinstance(output, str) and not output.lstrip().startswith("{"), UNLOADED)
        failed = item["id"]
    require(marked or failed, "缺少同单创建标识或已失败的首条角色命令。请回查原生创建记录，勿重复派发。")
    proof = dict(turn=first, failedCommand=failed, marked=marked)
    if answers:
        proof["answers"] = answers
    return proof


def _latest_turn(call, identity, reason):
    page = call("thread/turns/list", {"threadId": identity, "limit": 1,
                                     "sortDirection": "desc", "itemsView": "summary"})
    turns = page.get("data")
    require(isinstance(turns, list) and len(turns) == 1 and isinstance(turns[0], dict), reason)
    return turns[0]


def _child(call, project, identity, parent, role, *, history=False, request=None, version=None, since=None,
           unloaded=False, probe_peer=None, settling=False):
    root = _main(call, project)
    parent = parent or root
    reason = "缺少同项目独立委派与首条角色加载证据，请核实原请求、版本及创建时间，不要重复派发。"
    require(identity not in {root, parent}, reason)
    binding = None
    if any(x is not None for x in (request, version, since)):
        require(role and all(isinstance(x, str) and x.strip() and x.isprintable() for x in (request, version)), reason)
        binding = (request, version)
    if settling:
        require(binding and since and probe_peer is None and not unloaded, reason)
    if probe_peer is not None:
        require(binding and re.fullmatch(r"LW-[0-9a-f]{16}", request) and version == "P0-1a"
                and role in ("lw-pm", "lw-pm-review") and parent == root and not history
                and since is None and not unloaded and isinstance(probe_peer, str) and probe_peer
                and probe_peer not in (identity, parent), reason)
    depth = 1
    if parent != root:
        owner = _thread(call, project, parent)
        if owner.get("threadSource") == "subagent":
            ancestor = owner.get("parentThreadId")
            require(ancestor and ancestor != identity and (ancestor == root or history), reason)
            depth = 2
            _root(call, project, ancestor)
        else:
            require(history, reason)
            _root(call, project, parent)
    child = _thread(call, project, identity)
    source = child.get("source")
    require(child.get("threadSource") == "subagent" and child.get("parentThreadId") == parent
            and isinstance(source, dict) and isinstance(source.get("subAgent"), dict), reason)
    spawn = source["subAgent"].get("thread_spawn")
    require(isinstance(spawn, dict) and spawn.get("parent_thread_id") == parent
            and type(spawn.get("depth")) is int and spawn["depth"] == depth, reason)
    isolation = _isolation(spawn, reason)
    if role or isolation == "desktop-new-thread":
        # Author checks can have no request of their own. A no-fork flag
        # still cannot override conflicting evidence of the author's launch.
        stamp, marked, unresolved = _creation(call, project, child, parent, spawn, binding, since, reason, probe_peer)
        first, command = _opening(call, child, reason, check_role=role and not unloaded)
    if role and not unloaded:
        # A pending request can predate an upgrade even within the same main
        # thread. Only relax the role digest, never its parent or start proof.
        start = max(stamp, first["startedAt"] * 1000) if history or settling else None
        require(_loaded_role(project, command, spawn, role, binding=binding, history_start=start), reason)
    turn = _latest_turn(call, identity, reason)
    # Another server's still-active turn can look interrupted. Never turn a
    # missing or ambiguous completion into permission to run a second copy.
    status = {"completed": "completed", "failed": "failed", "cancelled": "cancelled",
              "inProgress": "active"}.get(turn.get("status"), "unknown")
    result = dict(thread=identity, parent=parent, role=role, depth=depth, status=status, isolation=isolation)
    if unloaded:
        require(status in ("failed", "cancelled", "completed"), "终态不明，请查原会话，暂停重派。")
        require(role in run_path(str(ROLE_TOOL))["ROLES"] and spawn.get("agent_role") in (None, role), UNLOADED)
        result["unloaded"] = _unloaded(call, project, identity, role, binding, first["id"], marked, turn)
    if binding:
        result["createdAtMs"] = stamp
        if unresolved:
            result["unresolvedStart"] = True
    return result, turn


def require_child(project, thread, *, parent, role, request=None, version=None, since=None, history=False,
                  probe_peer=None, settling=False):
    with session(project) as call:
        return _child(call, project, thread, parent, role, request=request, version=version,
                      since=since, history=history, probe_peer=probe_peer, settling=settling)[0]


def require_unloaded(project, thread, *, parent, role, request, version, since, history=False):
    """Prove an aborted start for stopped only. Never accept a result on this path."""
    require(parent and role and request and version and since, UNLOADED)
    with session(project) as call:
        return _child(call, project, thread, parent, role, request=request, version=version,
                      since=since, history=history, unloaded=True)[0]


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _json(text):
    value = json.loads(text, object_pairs_hook=_unique)
    require(isinstance(value, dict) and value, "审核回执需要完整的 JSON 对象。")
    return _canonical(value)


def _answer_payload(text):
    """Only a complete object can supply evidence. Duplicate fields remain ambiguous."""
    if not text.lstrip().startswith("{"):
        return None
    try:
        return json.loads(text, object_pairs_hook=_unique)
    except json.JSONDecodeError:
        return None


def _turns(call, thread, anchor, reason, direction="desc"):
    """Bind the whole paginated history to the independently read first or latest turn."""
    params = {"threadId": thread, "sortDirection": direction, "itemsView": "summary"}
    seen = set()
    for rows in _pages(call, "thread/turns/list", params, reason):
        require(rows, reason)
        for row in rows:
            require(isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"]
                    and row["id"] not in seen, reason)
            if not seen:
                require(all(row.get(k) == anchor.get(k)
                            for k in ("id", "status", "items", "startedAt", "completedAt")), reason)
            seen.add(row["id"])
            yield row


def _receipt_key(payload):
    """A proxy proposal, its acknowledgement and a relayed probe are separate records."""
    request = payload.get("request")
    if request:
        if (set(payload) == {"request", "received"} and isinstance(payload["received"], str)
                and re.fullmatch("[0-9a-f]{64}", payload["received"])):
            return request, "ack"
        if (payload.get("phase") == "blind" and payload.get("stage") == "test"
                and payload.get("role") == "lw-tester" and isinstance(payload.get("report"), dict)):
            return request, "blind"
        return request, "result"
    if set(payload) == {"reviewer", "result"} and isinstance(payload["result"], dict):
        request = payload["result"].get("request")
        if request:
            return request, "relay"
    return None


def _add_activity(activities, turn, item, reason):
    """A single native event may expose different fields in the two views."""
    require(isinstance(item, dict) and item.get("type"), reason)
    if item["type"] not in ("collabAgentToolCall", "subAgentActivity"):
        return
    require(isinstance(item.get("id"), str) and item["id"], reason)
    event = activities.setdefault((turn, item["id"]), {})
    for field in ("type", "tool", "kind", "senderThreadId", "prompt", "status", "receiverThreadIds",
                  "agentsStates", "startedAtMs", "completedAtMs", "agentPath", "agentThreadId",
                  "fork_context", "fork_turns", "forkContext", "forkTurns"):
        if field in item:
            value = event.setdefault(field, item[field])
            require(type(value) is type(item[field]) and value == item[field], reason)


def _activities(call, thread):
    """Read both complete views, including a dispatcher whose current turn is still live."""
    reason = "两处创建或启动事件不完整或不一致，请查原单"
    events, turns, kinds = {}, set(), {}
    latest = _latest_turn(call, thread, reason)
    for turn in _turns(call, thread, latest, reason):
        require(isinstance(turn.get("items"), list), reason)
        turns.add(turn["id"])
        for item in turn["items"]:
            _add_activity(events, turn["id"], item, reason)
            if item.get("id"):
                key = (turn["id"], item["id"])
                require(isinstance(item["id"], str) and key not in kinds, reason)
                kinds[key] = item["type"]
    for turn, item in _items(call, thread):
        require(turn in turns and kinds.get((turn, item["id"]), item["type"]) == item["type"], reason)
        _add_activity(events, turn, item, reason)
    return events


def _final_answers(call, thread, anchor, reason, *, direction="desc", activities=None, allow_active=False,
                   independent=False):
    """Corroborate the terminal turn for each original, even if one view omits it."""
    answers = {}
    phases = {}

    def add(turn, item, *, summary=False):
        require(turn in answers and isinstance(item, dict) and item.get("type"), reason)
        # shortcut: startup injection needs dispatcher isolation until the host exposes it in receipts.
        if independent and item["type"] == "mcpToolCall":
            tool = str(item.get("tool", "")).rsplit("__", 1)[-1]
            if item.get("server") in ("hindsight", "basic-memory", "basic_memory") or tool.startswith("hindsight_"):
                require(tool in ("hindsight_diagnose", "hindsight_sync_status")
                        or (item.get("status") in ("failed", "cancelled") and not item.get("result")),
                        "独立会话调用了共享记忆，请隔离记忆后重新核对，不能采信本次回执。")
        if item.get("id"):
            require(isinstance(item["id"], str), reason)
            key = (turn, item["id"])
            phase = item["type"] == "agentMessage" and item.get("phase") == "final_answer"
            require(phases.setdefault(key, phase) == phase, reason)
        if activities is not None:
            _add_activity(activities, turn, item, reason)
        if item["type"] != "agentMessage" or item.get("phase") == "commentary":
            return
        require(item.get("phase") == "final_answer"
                and isinstance(item.get("id"), str) and item["id"]
                and isinstance(item.get("text"), str) and item["text"].strip(), reason)
        status, original = answers[turn]
        require(status != "inProgress", reason)
        require(original is None or (not summary and (item["id"], item["text"]) ==
                                     (original["id"], original["text"])), reason)
        if original and original.get("completedAtMs") is not None:
            end = original["completedAtMs"]
            require(item.get("completedAtMs") is None or item["completedAtMs"] == end, reason)
            item = {**item, "completedAtMs": end}
        answers[turn] = status, item

    for turn in _turns(call, thread, anchor, reason, direction):
        require((turn.get("status") in ("completed", "failed", "cancelled")
                 or (allow_active and turn.get("status") == "inProgress"))
                and isinstance(turn.get("items"), list), reason)
        answers[turn["id"]] = turn["status"], None
        for item in turn["items"]:
            add(turn["id"], item, summary=True)
    for turn, item in _items(call, thread):
        add(turn, item)
    return answers


def require_terminal(project, thread, *, parent, role, request, version, since, history=False):
    """Check an already loaded executor. The caller validates reports before any retry."""
    reason = "终态或两处原件无法核齐。请核对原请求，暂不重派。"
    require(parent and role and request and version and since, reason)
    with session(project) as call:
        child, latest = _child(call, project, thread, parent, role, request=request, version=version,
                               since=since, history=history)
        answers = _final_answers(call, thread, latest, reason)
        child["answers"] = list(dict.fromkeys(item["text"] for _, item in answers.values() if item))
        return child


def require_receipt(project, thread, text, *, parent=None, previous=None, role=None, history=False, probe_peer=None,
                    issued_at=None):
    """Resolve one original. Conflicting results invalidate every choice, including the latest."""
    reason = "独立会话未完成或原始回执不一致，保留待复核状态。"
    require(isinstance(text, str) and text.strip(), reason)
    expected = _json(text) if text.lstrip().startswith("{") else text
    payload = json.loads(expected) if expected.startswith("{") else {}
    key = _receipt_key(payload)
    binding = {}
    if "report" in payload and "role" in payload:
        role = role or payload["role"]
        require(key and isinstance(role, str) and role, reason)
    if role and key:
        # A formal executor or connection probe is created for this request.
        # A specialist requesting a proxy was created for an earlier assignment.
        source = payload["result"] if key[1] == "relay" else payload
        if "report" in source or "candidate" in source:
            require(source.get("role", role) == role, reason)
            binding = dict(request=key[0], version=source.get("version", source.get("candidate")))

    def matches(original):
        require(isinstance(original, str), reason)
        actual = _answer_payload(original)
        if actual is None:
            return original == expected
        if _canonical(actual) == expected:
            return True
        if key:
            require(_receipt_key(actual) != key, "同一请求有不同原件，请暂停并核对全部结论。")
        return False

    with session(project) as call:
        child, latest = _child(call, project, thread, parent, role, history=history or previous is not None,
                               probe_peer=probe_peer, since=issued_at, settling=issued_at is not None, **binding)
        found = None
        independent = previous is None and "report" in payload and (
            role in ("lw-code-reviewer", "lw-tester", "lw-pm-review") or payload.get("stage") == "architecture-review")
        answers = _final_answers(call, thread, latest, reason, independent=independent)
        for turn, (status, item) in answers.items():
            if item is None:
                require(status != "completed" or previous or key, reason)
                continue
            original = item["text"]
            if matches(original):
                ref = dict(_ref(thread, turn, item, original), parent=child["parent"])
                if previous is None or ref == previous:
                    if not key:
                        return ref
                    # Repeating the same result must not displace the original.
                    found = ref
            require(previous or key, reason)
        if found:
            return found
    raise ValueError(reason)
