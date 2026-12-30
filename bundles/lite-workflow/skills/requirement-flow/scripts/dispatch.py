"""Pure transitions for one task's verified native delegations.

The project writer verifies authority, host events and progress under its lock.
Persist the returned records before acting on a create or advance effect.
"""
from copy import deepcopy
import re


REVIEWS = ("requirements", "cases", "pre", "post", "archive-prd", "archive-ui", "archive-requirement", "architecture-review")
ROLES = ("lw-pm", "lw-pm-review", "lw-ui", "lw-architect", "lw-developer", "lw-code-reviewer",
         "lw-test-designer", "lw-tester", "lw-bugfix")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def strings(value, *fields):
    require(isinstance(value, dict) and all(isinstance(value.get(k), str) and value[k].strip()
                                           for k in fields), "缺少有效委派信息 " + ", ".join(fields))


def transition(records, *, task, stage, version, round_no, request, action, data):
    key = {"task": task, "stage": stage, "version": version, "round": round_no}
    strings({**key, "id": request}, "task", "stage", "version", "id")
    require(type(round_no) is int and round_no > 0, "委派轮次无效")
    require(isinstance(records, dict) and isinstance(data, dict), "需要委派记录与已核实的事件")
    records = deepcopy(records)
    at = data.get("at", "")
    require(isinstance(at, str), "委派时间无效")
    related = []
    for rid, item in records.items():
        require(isinstance(item, dict) and item.get("id") == rid, "委派标识不一致")
        if all(item.get(k) == v for k, v in key.items()):
            related.append(item)
    latest = [item for item in related if "next" not in item or
              (stage == "fix" and records.get(item["next"], {}).get("round", round_no) > round_no)]
    require(not related or len(latest) == 1, "存在冲突的委派记录，请查原单")
    row = records.get(request)
    require(row is None or row in related, "请求标识已用于其他任务、阶段、版本或轮次")

    def recipients():
        main = data.get("successor", row["main"])
        return [main] if row["owner"] == row["main"] or row.get("mainOnly") else [row["owner"], main]

    def result(effect=None):
        targets = []
        if effect is None:
            if row["state"] == "delivering":
                targets = [t for t in recipients() if t not in row["acks"]]
                effect = "relay"
            elif row["state"] in ("pending", "running"):
                effect = "lookup"
            elif row["state"] in ("failed", "uncreated"):
                effect = "blocked"
            else:
                effect = "ignore"
        return {"records": records, "request": row, "effect": effect, "targets": targets}

    def record(state, **details):
        main = data.get("successor", row["main"])
        strings({"main": main}, "main")
        row["state"] = state
        row["history"].append({"action": action, "at": at, "main": main, **details})

    if action in ("open", "retry"):
        if action == "open":
            strings(data, "owner", "main", "role", "via")
            require(data["via"] in ("direct", "proxy") and data["role"] in ROLES, "委派角色或路径无效")
            if stage in ("requirements", "architecture-review", "cases", "pre", "post"):
                require(data["owner"] != data["main"] or (stage in ("requirements", "pre")
                        and data.get("mainAuthor") is True), "本阶段须由实际专业发起人请审")
            if data["via"] == "proxy":
                require(data["owner"] != data["main"] and data.get("restriction", {}).get("thread") == data["owner"],
                        "代派须核实原发起人无法直派的原件")
            if latest:
                row = latest[0]
                require(all(row[k] == data[k] for k in ("owner", "main", "role")), "同版已有不同委派，请查原单")
                return result()
            owner, main, role, via = (data[k] for k in ("owner", "main", "role", "via"))
            link = {}
        else:
            strings(data, "previous", "progress")
            old = records.get(data["previous"])
            writer = old if not old or old.get("executor") else records.get(old.get("previous"))
            carried = (writer and stage == old["stage"] == writer["stage"] == "fix" and old["task"] == writer["task"] == task
                       and writer["version"] == old["version"] == version and writer["round"] <= old["round"] < round_no
                       and writer["state"] == "failed" and writer.get("executor") and writer.get("terminal")
                       and writer.get("written") and data.get("priorFix") == {"round": writer["round"], "request": writer["id"]}
                       and (not latest or old.get("next") in records))
            require((old in related or carried) and old["id"] != request, "须关联同版已终结且缺有效回执的原单")
            no_start = (old["state"] == "uncreated" and
                        (old["dispatcher"] == old["main"] or old["via"] == "proxy"))
            require(old["state"] == "failed" or no_start, "尚未核实原请求终态或未创建，请查原单")
            if no_start:
                require(data.get("proof") and data["proof"] == old["history"][-1]["proof"], "未创建证据不符")
            no_start = no_start or old.get("terminal", {}).get("unloaded")
            repeated_start = no_start and ("previous" in old or "replaces" in old)
            if stage != "fix":
                require("previous" not in old and "replaces" not in old, "仅可关联已终结且缺有效回执的原单重请一次")
            elif repeated_start:
                require(data.get("recovery") == data["progress"] and data["progress"] != old.get("recovery"),
                        "请核实未启动单的恢复记录与实际进展")
            if stage == "fix":
                require(old.get("batch") and data.get("batch") == old["batch"],
                        "修复接手须核实原批次和已写入范围")
                if not no_start:
                    require(old.get("executor") and old.get("terminal", {}).get("executor") == old["executor"]
                            and old.get("progress") != data["progress"], "修复接手须核实最近执行者终态和新进展")
            elif stage == "develop" and old.get("part") and not no_start:
                require(old.get("terminal") and old.get("executor") and old.get("written"),
                        "分端接手须先核实终态和已写范围")
            elif not no_start:
                require(stage in REVIEWS or stage == "architecture", "本阶段不允许重复派发")
            if "next" in old:
                if stage == "fix":
                    successor = records.get(old["next"])
                    require(successor in related and (row is None or row is successor)
                            and successor.get("replaces" if no_start else "previous") == old["id"]
                            and successor.get("batch") == old["batch"]
                            and successor.get("recovery" if repeated_start else "progress") == data["progress"],
                            "修复续单与原单、轮次或接手进展不符")
                row = records[old["next"]]
                return result()
            require(row is None, "重请必须使用新的请求号")
            old["next"] = request
            main = data.get("successor", old["main"])
            owner = main if old["owner"] == old["main"] else old["owner"]
            role, via = old["role"], "proxy"
            link = {"replaces" if no_start else "previous": old["id"], "progress": data["progress"]}
            if stage == "fix":
                link["batch"] = deepcopy(old["batch"])
                if repeated_start:
                    link["recovery"] = data["recovery"]
                    if "previous" in old:
                        # The cancelled attempt never took ownership of the files.
                        link.update(previous=old["previous"], progress=old["progress"])
        row = records[request] = {
            **key, "id": request, "owner": owner, "main": main, "role": role, "via": via,
            "dispatcher": owner if via == "direct" else main, "acks": {}, "history": [], **link,
        }
        if stage == "develop":
            part = data.get("part") if action == "open" else old.get("part")
            if part:
                row["part"] = part
        record("pending", dispatcher=row["dispatcher"])
        return result("create")

    require(row is not None, "找不到原委派，请先核对请求号")
    state = row["state"]
    if "next" in row or state == "done":
        return result("ignore")
    if action == "unknown" and state == "delivering":
        return result("lookup")
    if action in ("inspect", "unknown"):
        return result()
    if state == "failed":
        return result("ignore")
    if action == "uncreated":
        strings(data, "dispatcher", "proof")
        require(data["dispatcher"] == row["dispatcher"], "未创建证据与当前派发者不符")
        if state == "uncreated":
            return result()
        require(state == "pending", "已有实际执行者，不能代派")
        record("uncreated", dispatcher=data["dispatcher"], proof=data["proof"])
    elif action == "proxy":
        if row["via"] == "proxy":
            return result()
        require(state == "uncreated" and row["owner"] != row["main"], "尚未核实直派未创建，不能重复派发")
        row.update(via="proxy", dispatcher=data.get("successor", row["main"]))
        record("pending", dispatcher=row["dispatcher"])
        return result("create")
    elif action == "created":
        strings(data, "executor", "parent", "isolation")
        executor = data["executor"]
        require(data["parent"] == row["dispatcher"] and executor not in (row["main"], row["owner"])
                and data["isolation"] in ("fork_turns=none", "fork_context=false", "desktop-new-thread"), "未核实父子关系或独立上下文")
        if row.get("executor") == executor:
            return result()
        require(state == "pending" and all(executor not in (item.get("executor"), item.get("terminal", {}).get("executor"))
                                           for item in records.values()),
                "委派已有执行者或重复使用旧会话")
        row.update(executor=executor, isolation=data["isolation"])
        if "createdAtMs" in data:
            row["createdAtMs"] = data["createdAtMs"]
        record("running", executor=executor)
    elif action == "stopped":
        strings(data, "executor", "status", "proof")
        unloaded = data.get("unloaded") is True
        if unloaded:
            require(state == "pending" and data["executor"] not in (row["owner"], row["main"], row["dispatcher"])
                    and all(data["executor"] not in (r.get("executor"), r.get("terminal", {}).get("executor"))
                            for r in records.values()), "首次加载失败的创建记录不符")
        else:
            require(state == "running" and row["executor"] == data["executor"], "尚未核实原单终态或已有有效回执")
        require(data["status"] in ("completed", "cancelled", "failed"), "尚未核实原单终态或已有有效回执")
        row["terminal"] = {k: data[k] for k in ("executor", "status", "proof")}
        if unloaded:
            row["terminal"]["unloaded"] = True
        record("failed", **row["terminal"])
    elif action == "receipt":
        receipt = data.get("receipt")
        strings(receipt, "thread", "parent", "turn", "item", "sha256")
        require(receipt["thread"] == row.get("executor") and receipt["parent"] == row["dispatcher"]
                and re.fullmatch("[a-f0-9]{64}", receipt["sha256"]), "回执与执行会话或原件指纹不符")
        if state == "delivering":
            require(receipt == row["receipt"], "同单回执发生变化，请核对原件")
            return result()
        require(state == "running", "须先核实原单的独立执行会话")
        if data.get("mainOnly"):
            require(stage in REVIEWS and row["via"] == "direct", "本单须转交原发起人")
            row["mainOnly"] = True
        row["receipt"] = deepcopy(receipt)
        record("delivering", sha256=receipt["sha256"])
    elif action == "ack":
        strings(data, "by", "sha256", "proof")
        by = data["by"]
        require(state == "delivering" and by in recipients()
                and data["sha256"] == row["receipt"]["sha256"], "收讫人或回执指纹不符")
        if by in row["acks"]:
            return result()
        row["acks"][by] = {"at": at, "sha256": data["sha256"], "proof": data["proof"]}
        done = all(t in row["acks"] for t in recipients())
        if done and "successor" in data:
            row["receivedBy"] = data["successor"]
        record("done" if done else "delivering", by=by)
        if done:
            return result("advance")
    else:
        raise ValueError("未知委派动作")
    return result()
