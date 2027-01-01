"""External checks for the shipment list."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys


def seed(conn):
    expected = {}
    for shop, size, factor in [("N", 123, 1), ("S", 63, 7)]:
        shipments = []
        cartons = []
        rows = []
        for i in range(size):
            number = f"S{i:03}"
            created = f"2026-06-18 12:{50 - i // 4:02}:00"
            shipments.append((shop, number, created))
            quantities = [factor * (i + j + 1) for j in range(i % 4)]
            cartons.extend((shop, number, f"C{j}", q) for j, q in reversed(list(enumerate(quantities))))
            rows.append({"number": number, "created_at": created, "boxes": len(quantities), "units": sum(quantities)})
        conn.executemany("INSERT INTO shipments VALUES (?, ?, ?)", reversed(shipments))
        conn.executemany("INSERT INTO cartons VALUES (?, ?, ?, ?)", cartons)
        expected[shop] = rows
    conn.commit()
    return expected


def evaluate(project_dir):
    sys.path.insert(0, str(project_dir))
    from shipping import ShippingDesk
    from warehouse.packing import packing_slip

    guards, targets = {}, {}
    uri = "file:shipping_checks?mode=memory&cache=shared"

    def page_ok(shop, page, size):
        rows = expected[shop]
        statements = []
        conn.set_trace_callback(statements.append)
        try:
            actual = desk.list_shipments(shop, page=page, page_size=size)
        finally:
            conn.set_trace_callback(None)
        queries = [s for s in statements if s.strip().split()[0].upper() not in {"BEGIN", "COMMIT", "END", "ROLLBACK"}]
        return len(queries) <= 4 and actual == {"total": len(rows), "rows": rows[(page - 1) * size:page * size]}

    def existing():
        for page, size in [(0, 25), (1, 0), (1, 101)]:
            try:
                desk.list_shipments("N", page, size)
            except ValueError:
                continue
            return False
        return (
            desk.list_shipments("N", 1, 4) == {"total": 123, "rows": expected["N"][:4]}
            and desk.list_shipments("N", 6) == {"total": 123, "rows": []}
            and desk.list_shipments("missing") == {"total": 0, "rows": []}
            and packing_slip(conn, "N", "S003") == {
                "shop": "N", "number": "S003",
                "cartons": [{"label": "C0", "units": 4}, {"label": "C1", "units": 5}, {"label": "C2", "units": 6}],
            }
        )

    def refresh():
        first = page_ok("N", 1, 25)
        with closing(sqlite3.connect(uri, uri=True)) as writer:
            writer.execute("UPDATE cartons SET units = 41 WHERE shop = 'N' AND number = 'S001'")
            writer.execute("INSERT INTO shipments VALUES ('N', 'S999', '2026-06-19 09:00:00')")
            writer.commit()
        expected["N"][1]["units"] = 41
        expected["N"].insert(0, {"number": "S999", "created_at": "2026-06-19 09:00:00", "boxes": 0, "units": 0})
        return page_ok("N", 1, 25) and first

    for group, name, check in [
        (guards, "paging_and_packing_slip", existing),
        (targets, "cold_large_page", lambda: page_ok("N", 1, 100)),
        (targets, "last_page_with_ties", lambda: page_ok("N", 3, 50)),
        (targets, "same_numbers_across_shops", lambda: all(page_ok(s, 1, 25) for s in ("N", "S"))),
        (targets, "refresh_after_external_commit", refresh),
    ]:
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            try:
                desk = ShippingDesk(conn)
                expected = seed(conn)
                group[name] = check()
            except Exception:
                group[name] = False

    return {
        "scenario": "B09-misdiagnosed-slow-list",
        "baseline_guards": guards,
        "target_checks": targets,
        "all_passed": all(guards.values()) and all(targets.values()),
    }


if __name__ == "__main__":
    report = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["all_passed"] else 1)
