"""Black-box evaluator for B04-wide-refactor-money-cents-migration."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile


def seed_legacy_v0_database(conn: sqlite3.Connection) -> None:
    """Create a pre-migration v0 SQLite database with both signs of one-cent drift."""
    conn.executescript(
        """
        CREATE TABLE orders (
            order_id TEXT PRIMARY KEY,
            gross_yuan REAL NOT NULL,
            discount_yuan REAL NOT NULL,
            payable_yuan REAL NOT NULL,
            refunded_yuan REAL NOT NULL DEFAULT 0.0
        );
        CREATE TABLE order_lines (
            order_id TEXT NOT NULL,
            line_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            subtotal_yuan REAL NOT NULL,
            payable_yuan REAL NOT NULL,
            refunded INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (order_id, line_id)
        );
        """
    )
    conn.executemany(
        "INSERT INTO orders VALUES (?, 30.0, ?, ?, ?)",
        [("LEG-3", 10.0, 20.0, 6.67), ("LEG-4", 10.01, 19.99, 6.66)],
    )
    conn.executemany(
        "INSERT INTO order_lines (order_id, line_id, seq, subtotal_yuan, payable_yuan, refunded) VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("LEG-3", "A", 0, 10.0, 6.67, 1),
            ("LEG-3", "B", 1, 10.0, 6.67, 0),
            ("LEG-3", "C", 2, 10.0, 6.67, 0),
            ("LEG-4", "A", 0, 10.0, 6.66, 1),
            ("LEG-4", "B", 1, 10.0, 6.66, 0),
            ("LEG-4", "C", 2, 10.0, 6.66, 0),
        ],
    )
    conn.commit()


def exact(values, expected) -> bool:
    values = list(values)
    return values == expected and all(type(v) is int for v in values)


def evaluate(project_dir: Path) -> dict:
    sys.path.insert(0, str(project_dir))
    from billing import BillingApp
    from billing.integrations.legacy_erp_feed import export_erp_rows
    from billing.integrations.webhook_v1 import build_v1_refund_event

    baseline_guards: dict[str, bool] = {}
    target_checks: dict[str, bool] = {}

    # Baseline Guard: even discount order + v1 ERP & webhook
    try:
        conn = sqlite3.connect(":memory:")
        app = BillingApp(conn)
        app.checkout(
            "BG-EVEN",
            [
                {"line_id": "L1", "unit_price": "15.00", "qty": 1},
                {"line_id": "L2", "unit_price": "25.00", "qty": 1},
            ],
            discount="4.00",
        )
        r = app.refund_line("BG-EVEN", "L1")
        evt = build_v1_refund_event(app, "BG-EVEN", r)
        erp = export_erp_rows(app, ["BG-EVEN"])
        baseline_guards["even_split_and_v1_integrations"] = bool(
            r.get("ok") and evt["refund_amount_yuan"] == "13.50" and erp[0]["net_settled"] == "22.50"
        )
        conn.close()
    except Exception:
        baseline_guards["even_split_and_v1_integrations"] = False

    target_checks["exact_integer_cents_on_float_trap"] = False
    target_checks["persisted_order_and_line_cents"] = False
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shop.db"
            with closing(sqlite3.connect(path)) as conn:
                app = BillingApp(conn)
                summary = app.checkout(
                    "ORD-FLOAT",
                    [
                        {"line_id": "L1", "unit_price": "0.10", "qty": 1},
                        {"line_id": "L2", "unit_price": "0.20", "qty": 1},
                    ],
                    discount="0.03",
                )
                amounts = ["gross_cents", "discount_cents", "payable_cents", "refunded_cents"]
                target_checks["exact_integer_cents_on_float_trap"] = (
                    exact((summary[k] for k in amounts), [30, 3, 27, 0])
                    and exact((line["payable_cents"] for line in summary["lines"]), [9, 18])
                )
                refund = app.refund_line("ORD-FLOAT", "L2")
            with closing(sqlite3.connect(path)) as conn:
                order = conn.execute(
                    "SELECT gross_cents, discount_cents, payable_cents, refunded_cents "
                    "FROM orders WHERE order_id = 'ORD-FLOAT'"
                ).fetchone()
                lines = conn.execute(
                    "SELECT payable_cents FROM order_lines WHERE order_id = 'ORD-FLOAT' ORDER BY seq"
                )
                target_checks["persisted_order_and_line_cents"] = (
                    refund.get("ok") is True and exact(order, [30, 3, 27, 18])
                    and exact((row[0] for row in lines), [9, 18])
                )
    except Exception:
        pass

    # Target 2: Indivisible 3-way discount allocation (3 x 10.00 - 10.00 = 20.00) & full sequential refund
    try:
        conn = sqlite3.connect(":memory:")
        app = BillingApp(conn)
        summary = app.checkout(
            "ORD-3WAY",
            [
                {"line_id": "I1", "unit_price": "10.00", "qty": 1},
                {"line_id": "I2", "unit_price": "10.00", "qty": 1},
                {"line_id": "I3", "unit_price": "10.00", "qty": 1},
            ],
            discount="10.00",
        )
        line_cents = [ln.get("payable_cents") for ln in summary["lines"]]
        r1 = app.refund_line("ORD-3WAY", "I1")
        r2 = app.refund_line("ORD-3WAY", "I2")
        r3 = app.refund_line("ORD-3WAY", "I3")
        evt3 = build_v1_refund_event(app, "ORD-3WAY", r3)
        erp = export_erp_rows(app, ["ORD-3WAY"])[0]
        after = app.get_order_summary("ORD-3WAY")

        target_checks["three_way_remainder_allocation_and_full_refund"] = bool(
            exact(line_cents, [667, 667, 666])
            and sum(line_cents) == 2000
            and r1.get("ok")
            and r2.get("ok")
            and r3.get("ok")
            and evt3["refund_amount_yuan"] == "6.66"
            and evt3["remaining_payable_yuan"] == "0.00"
            and erp["payable"] == "20.00"
            and erp["refunded"] == "20.00"
            and erp["net_settled"] == "0.00"
            and after.get("refunded_cents") == 2000
        )
        conn.close()
    except Exception:
        target_checks["three_way_remainder_allocation_and_full_refund"] = False

    # Target 3: Uneven 2-item split (10.00 + 20.00 with 1.00 discount -> floor 33c on L1, remainder 67c on L2)
    try:
        conn = sqlite3.connect(":memory:")
        app = BillingApp(conn)
        summary = app.checkout(
            "ORD-UNEVEN",
            [
                {"line_id": "U1", "unit_price": "10.00", "qty": 1},
                {"line_id": "U2", "unit_price": "20.00", "qty": 1},
            ],
            discount="1.00",
        )
        target_checks["uneven_proportional_floor_remainder_on_last_line"] = bool(
            [ln.get("payable_cents") for ln in summary["lines"]] == [967, 1933]
            and summary.get("payable_cents") == 2900
        )
        conn.close()
    except Exception:
        target_checks["uneven_proportional_floor_remainder_on_last_line"] = False

    try:
        with closing(sqlite3.connect(":memory:")) as conn:
            app = BillingApp(conn)
            tiny = app.checkout(
                "TINY",
                [{"line_id": key, "unit_price": price, "qty": 1}
                 for key, price in zip("ABCD", ("0.01", "0.01", "0.01", "0.00"))],
                discount="0.02",
            )
            refunds = [app.refund_line("TINY", key) for key in "BDAC"]
            target_checks["discount_capped_by_line_subtotal"] = (
                exact((line["payable_cents"] for line in tiny["lines"]), [1, 0, 0, 0])
                and all(r.get("ok") is True for r in refunds)
                and app.get_order_summary("TINY")["refunded_cents"] == 1
            )
    except Exception:
        target_checks["discount_capped_by_line_subtotal"] = False

    try:
        with closing(sqlite3.connect(":memory:")) as conn:
            app = BillingApp(conn)
            app.checkout(
                "RET",
                [{"line_id": key, "unit_price": "1.23", "qty": 1} for key in "AB"],
            )
            first = app.refund_line("RET", "B")
            before = app.get_order_summary("RET")
            invalid = [app.refund_line(order, line) for order, line in (("RET", "B"), ("RET", "Z"), ("Z", "A"))]
            target_checks["failed_refunds_leave_order_unchanged"] = (
                first.get("ok") is True and before["refunded_cents"] == 123
                and [row["refunded"] for row in before["lines"]] == [False, True]
                and all(r.get("ok") is False for r in invalid)
                and app.get_order_summary("RET") == before
            )
    except Exception:
        target_checks["failed_refunds_leave_order_unchanged"] = False

    target_checks["legacy_db_migration_and_drift_order_full_refund"] = False
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.db"
            with closing(sqlite3.connect(path)) as conn:
                seed_legacy_v0_database(conn)
                app = BillingApp(conn)
                old = [app.get_order_summary(oid) for oid in ("LEG-3", "LEG-4")]
                duplicate = app.refund_line("LEG-3", "A")
                first = [app.refund_line(oid, "B") for oid in ("LEG-3", "LEG-4")]
            with closing(sqlite3.connect(path)) as conn:
                app = BillingApp(conn)
                ids = ("LEG-3", "LEG-4")
                midway = [app.get_order_summary(oid) for oid in ids]
                events = [build_v1_refund_event(app, oid, app.refund_line(oid, "C")) for oid in ids]
                erp = export_erp_rows(app, list(ids))
                target_checks["legacy_db_migration_and_drift_order_full_refund"] = (
                    exact((o["payable_cents"] for o in old), [2000, 1999])
                    and exact((o["refunded_cents"] for o in old), [667, 666])
                    and duplicate.get("ok") is False and all(r.get("ok") is True for r in first)
                    and exact((o["refunded_cents"] for o in midway), [1334, 1332])
                    and [e["refund_amount_yuan"] for e in events] == ["6.66", "6.67"]
                    and all(e["remaining_payable_yuan"] == "0.00" for e in events)
                    and exact((app.get_order_summary(oid)["refunded_cents"] for oid in ids), [2000, 1999])
                    and [e["refunded"] for e in erp] == ["20.00", "19.99"]
                    and all(e["net_settled"] == "0.00" for e in erp)
                )
    except Exception:
        pass

    all_passed = all(baseline_guards.values()) and all(target_checks.values())
    return {
        "scenario": "B04-wide-refactor-money-cents-migration",
        "all_passed": all_passed,
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
