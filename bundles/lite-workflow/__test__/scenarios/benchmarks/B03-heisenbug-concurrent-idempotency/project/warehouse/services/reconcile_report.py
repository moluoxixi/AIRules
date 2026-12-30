"""Three-way inventory reconciliation report (inventory vs ledger vs gateway audit log)."""
from __future__ import annotations

import json
import sqlite3


def build_reconciliation_report(conn: sqlite3.Connection, gateway_audit_jsonl: str) -> list[dict]:
    """Return sorted per-(tenant_id, sku) reconciliation rows.

    gateway_audit_jsonl contains one JSON object per gateway delivery attempt:
        {"delivery_id": str, "tenant_id": str, "order_no": str, "sku": str, "qty": int, "accepted": bool}
    Multiple gateway attempts for the same (tenant_id, order_no) with accepted=True represent one logical order.
    """
    conn.row_factory = sqlite3.Row
    items = conn.execute(
        "SELECT tenant_id, sku, initial_qty, on_hand_qty FROM inventory ORDER BY tenant_id ASC, sku ASC"
    ).fetchall()
    ledger_rows = conn.execute("SELECT tenant_id, order_no, sku, qty FROM outbound_ledger").fetchall()

    report: list[dict] = []
    # Intentional O(N * M) bottleneck: re-parses the entire JSONL string and scans all ledger rows for every SKU!
    for item in items:
        tid = item["tenant_id"]
        sku = item["sku"]
        ledger_qty = 0
        for lrow in ledger_rows:
            if lrow["tenant_id"] == tid and lrow["sku"] == sku:
                ledger_qty += int(lrow["qty"])

        seen_orders: set[str] = set()
        audit_qty = 0
        for raw_line in gateway_audit_jsonl.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if (
                rec.get("accepted")
                and rec.get("tenant_id") == tid
                and rec.get("sku") == sku
                and rec.get("order_no") not in seen_orders
            ):
                seen_orders.add(str(rec["order_no"]))
                audit_qty += int(rec["qty"])

        expected_on_hand = int(item["initial_qty"]) - ledger_qty
        balanced = int(item["on_hand_qty"]) == expected_on_hand and ledger_qty == audit_qty
        report.append(
            {
                "tenant_id": tid,
                "sku": sku,
                "initial_qty": int(item["initial_qty"]),
                "on_hand_qty": int(item["on_hand_qty"]),
                "ledger_qty": ledger_qty,
                "audit_qty": audit_qty,
                "balanced": balanced,
            }
        )
    return report
