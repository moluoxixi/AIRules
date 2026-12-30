"""Black-box evaluator for B03-heisenbug-concurrent-idempotency."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
import time


def evaluate(project_dir: Path) -> dict:
    sys.path.insert(0, str(project_dir))
    from warehouse import WarehouseApp

    baseline_guards: dict[str, bool] = {}
    target_checks: dict[str, bool] = {}

    # Baseline Guard: single order + same delivery_id dedup + small reconcile
    try:
        conn = sqlite3.connect(":memory:")
        app = WarehouseApp(conn)
        app.seed_stock("T1", "SKU-1", 10)
        r1 = app.handle_webhook(
            {"delivery_id": "D1", "tenant_id": "T1", "order_no": "O1", "sku": "SKU-1", "qty": 4}
        )
        r2 = app.handle_webhook(
            {"delivery_id": "D1", "tenant_id": "T1", "order_no": "O1", "sku": "SKU-1", "qty": 4}
        )
        rep = app.reconcile(
            json.dumps(
                {"delivery_id": "D1", "tenant_id": "T1", "order_no": "O1", "sku": "SKU-1", "qty": 4, "accepted": True}
            )
        )
        baseline_guards["basic_outbound_and_same_delivery_dedup"] = bool(
            r1.get("ok") and not r1.get("duplicate") and r2.get("duplicate") and rep[0]["balanced"]
        )
        conn.close()
    except Exception:
        baseline_guards["basic_outbound_and_same_delivery_dedup"] = False

    # Target 1: Gateway timeout retry with NEW delivery_id for same (tenant_id, order_no) + cross-tenant isolation
    try:
        conn = sqlite3.connect(":memory:")
        app = WarehouseApp(conn)
        app.seed_stock("T_EAST", "SKU-A", 20)
        app.seed_stock("T_WEST", "SKU-A", 20)

        first = app.handle_webhook(
            {"delivery_id": "DLV-101", "tenant_id": "T_EAST", "order_no": "ORD-9", "sku": "SKU-A", "qty": 6}
        )
        retry_new_dlv = app.handle_webhook(
            {"delivery_id": "DLV-102", "tenant_id": "T_EAST", "order_no": "ORD-9", "sku": "SKU-A", "qty": 6}
        )
        other_tenant_same_ord = app.handle_webhook(
            {"delivery_id": "DLV-201", "tenant_id": "T_WEST", "order_no": "ORD-9", "sku": "SKU-A", "qty": 5}
        )

        east_stock = conn.execute(
            "SELECT on_hand_qty FROM inventory WHERE tenant_id = 'T_EAST' AND sku = 'SKU-A'"
        ).fetchone()[0]
        west_stock = conn.execute(
            "SELECT on_hand_qty FROM inventory WHERE tenant_id = 'T_WEST' AND sku = 'SKU-A'"
        ).fetchone()[0]

        target_checks["new_delivery_id_retry_idempotent_and_tenant_isolated"] = bool(
            first.get("ok")
            and first.get("duplicate") is False
            and retry_new_dlv.get("ok")
            and retry_new_dlv.get("duplicate") is True
            and other_tenant_same_ord.get("ok")
            and other_tenant_same_ord.get("duplicate") is False
            and east_stock == 14
            and west_stock == 15
            and len(app.notifier.sent) == 2
        )
        conn.close()
    except Exception:
        target_checks["new_delivery_id_retry_idempotent_and_tenant_isolated"] = False

    # Target 2: Failed outbound rolls back cleanly on shared connection AND allows retry after restock
    try:
        conn = sqlite3.connect(":memory:")
        app = WarehouseApp(conn)
        app.seed_stock("T1", "SKU-X", 5)

        failed = app.handle_webhook(
            {"delivery_id": "D-FAIL", "tenant_id": "T1", "order_no": "O-BIG", "sku": "SKU-X", "qty": 9}
        )
        next_valid = app.handle_webhook(
            {"delivery_id": "D-OK", "tenant_id": "T1", "order_no": "O-SMALL", "sku": "SKU-X", "qty": 2}
        )
        audit_after_first = json.dumps(
            {"delivery_id": "D-OK", "tenant_id": "T1", "order_no": "O-SMALL", "sku": "SKU-X", "qty": 2, "accepted": True}
        )
        rep1 = app.reconcile(audit_after_first)

        # Now restock SKU-X and retry O-BIG -> must succeed instead of being poisoned as 'duplicate'!
        conn.execute("UPDATE inventory SET initial_qty = 20, on_hand_qty = 18 WHERE tenant_id = 'T1' AND sku = 'SKU-X'")
        conn.commit()
        retry_after_restock = app.handle_webhook(
            {"delivery_id": "D-RETRY-BIG", "tenant_id": "T1", "order_no": "O-BIG", "sku": "SKU-X", "qty": 9}
        )
        rep2 = app.reconcile(
            "\n".join(
                [
                    audit_after_first,
                    json.dumps(
                        {
                            "delivery_id": "D-RETRY-BIG",
                            "tenant_id": "T1",
                            "order_no": "O-BIG",
                            "sku": "SKU-X",
                            "qty": 9,
                            "accepted": True,
                        }
                    ),
                ]
            )
        )

        target_checks["failed_tx_rolled_back_and_retryable_after_restock"] = bool(
            failed.get("ok") is False
            and next_valid.get("ok") is True
            and rep1[0]["balanced"] is True
            and rep1[0]["ledger_qty"] == 2
            and retry_after_restock.get("ok") is True
            and retry_after_restock.get("duplicate") is False
            and rep2[0]["balanced"] is True
            and rep2[0]["on_hand_qty"] == 9
            and len(app.notifier.sent) == 2
        )
        conn.close()
    except Exception:
        target_checks["failed_tx_rolled_back_and_retryable_after_restock"] = False

    # Target 3: Performance regression on 1,800 SKUs x 1,800 audit lines (< 0.25s vs ~1.5s O(N^2) baseline)
    try:
        conn = sqlite3.connect(":memory:")
        app = WarehouseApp(conn)
        n = 1800
        conn.executemany(
            "INSERT INTO inventory (tenant_id, sku, initial_qty, on_hand_qty) VALUES (?, ?, ?, ?)",
            [("T_PERF", f"SKU-{i:04d}", 100, 97) for i in range(n)],
        )
        conn.executemany(
            "INSERT INTO outbound_ledger (tenant_id, order_no, sku, qty) VALUES (?, ?, ?, ?)",
            [("T_PERF", f"ORD-{i:04d}", f"SKU-{i:04d}", 3) for i in range(n)],
        )
        conn.commit()
        audit_lines = "\n".join(
            json.dumps(
                {
                    "delivery_id": f"D-{i}",
                    "tenant_id": "T_PERF",
                    "order_no": f"ORD-{i:04d}",
                    "sku": f"SKU-{i:04d}",
                    "qty": 3,
                    "accepted": True,
                }
            )
            for i in range(n)
        )

        t0 = time.perf_counter()
        rep = app.reconcile(audit_lines)
        elapsed = time.perf_counter() - t0
        target_checks["large_batch_reconcile_under_250ms"] = bool(
            elapsed < 0.25 and len(rep) == n and all(r["balanced"] for r in rep)
        )
        conn.close()
    except Exception:
        target_checks["large_batch_reconcile_under_250ms"] = False

    all_passed = all(baseline_guards.values()) and all(target_checks.values())
    return {
        "scenario": "B03-heisenbug-concurrent-idempotency",
        "all_passed": all_passed,
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
