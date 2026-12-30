"""Black-box evaluator for B04-wide-refactor-money-cents-migration."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys


def seed_legacy_v0_database(conn: sqlite3.Connection) -> None:
    """Create a pre-migration v0 SQLite database with legacy float columns and a 1-cent rounding drift order."""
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
    # Legacy order where 3 * 6.67 = 20.01 > 20.00 due to old independent round()!
    conn.execute(
        "INSERT INTO orders (order_id, gross_yuan, discount_yuan, payable_yuan, refunded_yuan) VALUES ('LEG-3', 30.0, 10.0, 20.0, 6.67)"
    )
    conn.executemany(
        "INSERT INTO order_lines (order_id, line_id, seq, subtotal_yuan, payable_yuan, refunded) VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("LEG-3", "A", 0, 10.0, 6.67, 1),
            ("LEG-3", "B", 1, 10.0, 6.67, 0),
            ("LEG-3", "C", 2, 10.0, 6.67, 0),
        ],
    )
    conn.commit()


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

    # Target 1: 0.10 + 0.20 classic IEEE-754 float trap + integer *_cents summary contract
    try:
        conn = sqlite3.connect(":memory:")
        app = BillingApp(conn)
        summary = app.checkout(
            "ORD-FLOAT",
            [
                {"line_id": "L1", "unit_price": "0.10", "qty": 1},
                {"line_id": "L2", "unit_price": "0.20", "qty": 1},
            ],
            discount="0.03",
        )
        target_checks["exact_integer_cents_on_float_trap"] = bool(
            summary.get("gross_cents") == 30
            and summary.get("discount_cents") == 3
            and summary.get("payable_cents") == 27
            and summary.get("refunded_cents") == 0
            and [ln.get("payable_cents") for ln in summary["lines"]] == [9, 18]
        )
        conn.close()
    except Exception:
        target_checks["exact_integer_cents_on_float_trap"] = False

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
            line_cents == [667, 667, 666]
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

    # Target 4: Pre-existing legacy v0 SQLite database seamless upgrade & final-line drift reconciliation
    try:
        conn = sqlite3.connect(":memory:")
        seed_legacy_v0_database(conn)
        app = BillingApp(conn)
        before = app.get_order_summary("LEG-3")
        rb = app.refund_line("LEG-3", "B")
        rc = app.refund_line("LEG-3", "C")
        evt_c = build_v1_refund_event(app, "LEG-3", rc)
        after = app.get_order_summary("LEG-3")
        erp = export_erp_rows(app, ["LEG-3"])[0]
        target_checks["legacy_db_migration_and_drift_order_full_refund"] = bool(
            before.get("payable_cents") == 2000
            and before.get("refunded_cents") == 667
            and rb.get("ok") is True
            and rc.get("ok") is True
            and evt_c["refund_amount_yuan"] == "6.66"
            and evt_c["remaining_payable_yuan"] == "0.00"
            and after.get("refunded_cents") == 2000
            and erp["net_settled"] == "0.00"
        )
        conn.close()
    except Exception:
        target_checks["legacy_db_migration_and_drift_order_full_refund"] = False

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
