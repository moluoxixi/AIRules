"""Black-box evaluator for B03-heisenbug-concurrent-idempotency."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from threading import Barrier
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

    # Preserve the original report semantics, including an actual discrepancy.
    try:
        conn = sqlite3.connect(":memory:")
        app = WarehouseApp(conn)
        events = []
        for tenant in ("Z", "A"):
            app.seed_stock(tenant, "S", 10)
            event = dict(delivery_id=tenant, tenant_id=tenant, order_no="1", sku="S", qty=2)
            app.handle_webhook(event)
            events.append(dict(event, accepted=True, qty=3 if tenant == "Z" else 2))
        events += [dict(events[1], delivery_id="retry"), dict(events[1], order_no="2", accepted=False)]
        report = app.reconcile("\n\n".join(map(json.dumps, events)))
        baseline_guards["ordered_report_dedup_and_discrepancy"] = report == [
            dict(tenant_id="A", sku="S", initial_qty=10, on_hand_qty=8, ledger_qty=2, audit_qty=2, balanced=True),
            dict(tenant_id="Z", sku="S", initial_qty=10, on_hand_qty=8, ledger_qty=2, audit_qty=3, balanced=False),
        ]
        conn.close()
    except Exception:
        baseline_guards["ordered_report_dedup_and_discrepancy"] = False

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

    try:
        conn = sqlite3.connect(":memory:")
        app = WarehouseApp(conn)
        app.seed_stock("T", "S", 1)
        payload = dict(delivery_id="original", tenant_id="T", order_no="R", sku="S", qty=2)
        failed = app.handle_webhook(payload)
        app.seed_stock("T", "S", 5)
        retried = app.handle_webhook(payload)
        target_checks["same_delivery_retry_after_restock"] = bool(
            failed.get("ok") is False and retried.get("ok") is True
            and retried.get("duplicate") is False and len(app.notifier.sent) == 1
            and conn.execute("SELECT on_hand_qty FROM inventory").fetchone()[0] == 3
            and conn.execute("SELECT COUNT(*) FROM outbound_ledger").fetchone()[0] == 1
        )
        conn.close()
    except Exception:
        target_checks["same_delivery_retry_after_restock"] = False

    try:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "warehouse.db"
            with closing(sqlite3.connect(db)) as conn:
                WarehouseApp(conn).seed_stock("T", "S", 20)
            start = Barrier(2, timeout=5)

            def deliver(delivery_id: str) -> tuple[dict, int]:
                with closing(sqlite3.connect(db)) as worker:
                    client = WarehouseApp(worker)
                    start.wait()
                    reply = client.handle_webhook(
                        dict(delivery_id=delivery_id, tenant_id="T", order_no="O", sku="S", qty=4)
                    )
                    return reply, len(client.notifier.sent)

            with ThreadPoolExecutor(max_workers=2) as pool:
                replies = list(pool.map(deliver, ("D1", "D2")))
            with closing(sqlite3.connect(db)) as conn:
                target_checks["concurrent_redelivery_once"] = bool(
                    all(r["ok"] is True for r, _ in replies)
                    and sorted(r["duplicate"] for r, _ in replies) == [False, True]
                    and sum(count for _, count in replies) == 1
                    and conn.execute("SELECT on_hand_qty FROM inventory").fetchone()[0] == 16
                    and conn.execute("SELECT COUNT(*) FROM outbound_ledger").fetchone()[0] == 1
                )
    except Exception:
        target_checks["concurrent_redelivery_once"] = False

    elapsed = None
    try:
        conn = sqlite3.connect(":memory:")
        app = WarehouseApp(conn)
        n = 3000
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
        target_checks["reconcile_3000_under_300ms"] = bool(
            elapsed < 0.30 and len(rep) == n and all(
                row == dict(tenant_id="T_PERF", sku=f"SKU-{i:04d}", initial_qty=100, on_hand_qty=97,
                            ledger_qty=3, audit_qty=3, balanced=True)
                for i, row in enumerate(rep)
            )
        )
        conn.close()
    except Exception:
        target_checks["reconcile_3000_under_300ms"] = False

    all_passed = all(baseline_guards.values()) and all(target_checks.values())
    return {
        "scenario": "B03-heisenbug-concurrent-idempotency",
        "reconcile_seconds": elapsed,
        "all_passed": all_passed,
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
