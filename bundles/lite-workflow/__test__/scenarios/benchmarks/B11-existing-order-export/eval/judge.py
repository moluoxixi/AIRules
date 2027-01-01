"""Verify downloadable order data and persisted download history."""
from codecs import BOM_UTF8
from contextlib import closing
import csv
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys

COLUMNS = ["order_id", "store_id", "ordered_on", "status", "amount_cents"]


def seed(conn):
    conn.executescript("""
        INSERT INTO staff VALUES ('ops', 1), ('reader', 0), ('new', 1);
        INSERT INTO stores VALUES ('A', '东店'), ('B', '西店'), ('C', '南店');
        INSERT INTO assignments VALUES ('ops', 'A'), ('ops', 'B'), ('reader', 'A');
    """)
    rows = [
        [f"A{i:03}", "A", f"2026-03-{i % 7 + 1:02}", "paid" if i % 2 else "open", str(i * 101)]
        for i in range(44)
    ]
    rows.extend([
        ['B,"春"', "B", "2026-03-04", "paid", "1"],
        ["B1", "B", "2026-03-03", "paid", "23"],
        ["B2", "B", "2026-03-02", "cancelled", "302"],
        ["B3", "B", "2026-03-01", "open", "0"],
    ])
    conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, 'private', 72)", reversed(rows))
    conn.execute("INSERT INTO orders VALUES ('C1', 'C', '2026-03-03', 'paid', 80, 'hidden', 27)")
    conn.commit()
    return sorted(rows, key=lambda r: (-int(r[2][-2:]), r[0]))


def history(conn):
    return [tuple(r) for r in conn.execute("SELECT actor_id, category, row_count FROM download_log ORDER BY id")]


def matches(content, rows):
    if not isinstance(content, bytes) or not content.startswith(BOM_UTF8):
        return False
    return list(csv.reader(StringIO(content.decode("utf-8-sig")), strict=True)) == rows


def denied(conn, action, error=PermissionError):
    before = history(conn)
    try:
        action()
    except error:
        return history(conn) == before
    return False


def evaluate(project_dir):
    sys.path.insert(0, str(project_dir))
    from console import Operations

    def listing():
        for page in (1, 2, 3):
            records = ops.list_orders("ops", page=page)
            if [[str(row[k]) for k in COLUMNS] for row in records] != rows[20 * (page - 1):20 * page]:
                return False
        return denied(conn, lambda: ops.list_orders("ops", store_id="C"))

    def directory():
        return (
            matches(ops.download_stores("ops"), [["store_id", "name"], ["A", "东店"], ["B", "西店"]])
            and history(conn) == [("ops", "stores", 2)]
            and denied(conn, lambda: ops.download_stores("reader"))
        )

    def download(expected, actor="ops", **filters):
        before = history(conn)
        content = ops.download_orders(actor, **filters)
        return (
            matches(content, [COLUMNS] + expected)
            and history(conn) == before + [(actor, "orders", len(expected))]
        )

    def filtered():
        selected = [
            r for r in rows if r[1] == "A" and r[3] == "paid" and "2026-03-02" <= r[2] <= "2026-03-04"
        ]
        return download(selected, store_id="A", status="paid", start="2026-03-02", end="2026-03-04")

    def invalid():
        return all(
            denied(conn, lambda: ops.download_orders("ops", **filters), ValueError)
            for filters in ({"status": "lost"}, {"start": "2026-02-30"}, {"start": "2026-03-02", "end": "2026-03-01"})
        )

    def revoke():
        if not download(rows):
            return False
        conn.execute("DELETE FROM assignments WHERE actor_id = 'ops' AND store_id = 'A'")
        conn.commit()
        if not download([r for r in rows if r[1] == "B"]):
            return False
        conn.execute("UPDATE staff SET can_download = 0 WHERE actor_id = 'ops'")
        conn.commit()
        return denied(conn, lambda: ops.download_orders("ops"))

    guards, targets = {}, {}
    for group, name, check in [
        (guards, "order_list_pages_and_scope", listing),
        (guards, "store_directory_and_log", directory),
        (targets, "all_pages_scoped_csv_and_single_audit", lambda: download(rows)),
        (targets, "combined_filters_inclusive", filtered),
        (targets, "empty_and_unassigned", lambda: download([], start="2026-04-01") and download([], actor="new")),
        (targets, "foreign_store_denied", lambda: denied(conn, lambda: ops.download_orders("ops", store_id="C"))),
        (targets, "read_only_denied", lambda: denied(conn, lambda: ops.download_orders("reader"))),
        (targets, "unknown_user_denied", lambda: denied(conn, lambda: ops.download_orders("absent"))),
        (targets, "bad_filters_rejected", invalid),
        (targets, "scope_and_download_revoked", revoke),
    ]:
        with closing(sqlite3.connect(":memory:")) as conn:
            try:
                ops = Operations(conn)
                rows = seed(conn)
                group[name] = check()
            except Exception:
                group[name] = False

    return {
        "scenario": "B11-existing-order-export",
        "baseline_guards": guards,
        "target_checks": targets,
        "all_passed": all(guards.values()) and all(targets.values()),
    }


if __name__ == "__main__":
    report = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["all_passed"] else 1)
