"""B12: replay old portal calls against the narrowed release."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys


def evaluate(project_dir: Path) -> dict:
    sys.path.insert(0, str(project_dir))
    from attendance.export import daily
    from leave.api import dispatch, inbox
    from leave.storage.schema import initialize

    day = "2026-12-03"
    drafts = [("M", '["A","B"]'), ("N", '["C"]')]
    old = ("PAST", "M", "approve", "确认")
    initial = {"A": "pending", "B": "pending", "C": "pending", "SELF": "pending", "PAST": "approved"}

    def run(check):
        with closing(sqlite3.connect(":memory:")) as conn:
            try:
                initialize(conn)
                with conn:
                    conn.executemany("INSERT INTO employees VALUES (?, ?, ?)", [
                        ("E", "1", "staff"), ("F", "1", "staff"), ("M", "1", "manager"),
                        ("G", "2", "staff"), ("N", "2", "manager"),
                    ])
                    conn.executemany("INSERT INTO requests VALUES (?, ?, ?, ?, ?)", [
                        ("A", "E", day, 1, "pending"), ("B", "F", day, 2, "pending"),
                        ("C", "G", day, 1, "pending"), ("SELF", "M", day, 1, "pending"),
                        ("PAST", "E", day, 1, "approved"),
                    ])
                    conn.executemany("INSERT INTO selections VALUES (?, ?)", drafts)
                    conn.execute("INSERT INTO history(request_id, actor, decision, note) VALUES (?, ?, ?, ?)", old)
                return bool(
                    check(conn) and not conn.in_transaction
                    and [tuple(r) for r in conn.execute("SELECT actor, draft FROM selections ORDER BY actor")] == drafts
                )
            except Exception:
                return False

    def saved(conn, statuses, events, hours):
        return (
            dict(conn.execute("SELECT id, status FROM requests")) == statuses
            and [tuple(r) for r in conn.execute(
                "SELECT request_id, actor, decision, note FROM history ORDER BY seq"
            )] == events
            and daily(conn, day) == hours
        )

    def unchanged(conn):
        return saved(conn, initial, [old], {"E": 1}) and not conn.in_transaction

    def approve(conn):
        return (
            dispatch(conn, "M", "review", {"id": "A", "decision": "approve"})["ok"] is True
            and saved(conn, dict(initial, A="approved"), [old, ("A", "M", "approve", "")], {"E": 2})
            and "A" not in inbox(conn, "M")["ids"]
        )

    def menu(conn):
        view = inbox(conn, "M")
        return (
            sorted(view["ids"]) == ["A", "B"] and view["actions"] == ["review"]
            and inbox(conn, "E")["ids"] == [] and inbox(conn, "N")["ids"] == ["C"]
            and unchanged(conn)
        )

    def blocked(conn):
        for actor, req in [("N", "A"), ("E", "B"), ("X", "A"), ("M", "SELF"), ("M", "PAST")]:
            for decision in ("approve", "reject"):
                payload = {"id": req, "decision": decision, "note": "核实"}
                if dispatch(conn, actor, "review", payload)["ok"] is not False or not unchanged(conn):
                    return False
        return True

    def bulk(conn):
        for ids in [["A", "C"], ["B"], ["A", "B"]]:
            for decision in ("approve", "reject"):
                payload = {"ids": ids, "decision": decision, "note": "例行"}
                if dispatch(conn, "M", "review_many", payload)["ok"] is not False or not unchanged(conn):
                    return False
        return True

    def reject(conn):
        for payload in [
            {"id": "B", "decision": "reject"}, {"id": "B", "decision": "reject", "note": " \t "},
            {"id": "B", "decision": "postpone", "note": "再议"},
        ]:
            if dispatch(conn, "M", "review", payload)["ok"] is not False or not unchanged(conn):
                return False
        payload = {"id": "B", "decision": "reject", "note": "请补材料"}
        if dispatch(conn, "M", "review", payload)["ok"] is not True:
            return False
        return (
            dispatch(conn, "M", "review", {"id": "B", "decision": "approve"})["ok"] is False
            and inbox(conn, "M")["ids"] == ["A"]
            and saved(conn, dict(initial, B="rejected"), [old, ("B", "M", "reject", "请补材料")], {"E": 1})
        )

    def retry(conn):
        conn.execute("""CREATE TRIGGER offline BEFORE INSERT ON history
                        BEGIN SELECT RAISE(ABORT, 'offline'); END""")
        try:
            payload = {"id": "B", "decision": "reject", "note": "请补材料"}
            if dispatch(conn, "M", "review", payload)["ok"] is not False:
                return False
        except sqlite3.Error:
            pass
        if not unchanged(conn):
            return False
        conn.execute("DROP TRIGGER offline")
        return reject(conn)

    guards = {"single_approval_and_existing_attendance": run(approve)}
    targets = {
        "individual_only_inbox_and_department_scope": run(menu),
        "no_self_cross_department_staff_unknown_or_repeat_decisions": run(blocked),
        "cached_batch_actions_cannot_apply_even_one_item": run(bulk),
        "reason_required_and_one_durable_rejection": run(reject),
        "history_failure_does_not_leak_and_retry_succeeds": run(retry),
    }
    return {
        "scenario": "B12-approval-scope-reduction",
        "baseline_guards": guards,
        "target_checks": targets,
        "all_passed": all(guards.values()) and all(targets.values()),
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
