"""Stock deduction service."""
from __future__ import annotations

from datetime import datetime, timezone
import sqlite3

from warehouse.adapters.notifier import OutboundNotifier


class InsufficientStockError(RuntimeError):
    pass


class AllocationService:
    def __init__(self, conn: sqlite3.Connection, notifier: OutboundNotifier) -> None:
        self.conn = conn
        self.notifier = notifier

    def process_outbound(self, payload: dict) -> dict:
        delivery_id = str(payload["delivery_id"])
        tenant_id = str(payload["tenant_id"])
        order_no = str(payload["order_no"])
        sku = str(payload["sku"])
        qty = int(payload["qty"])
        if qty <= 0:
            raise ValueError("qty must be positive")

        seen = self.conn.execute(
            "SELECT 1 FROM webhook_deliveries WHERE delivery_id = ?",
            (delivery_id,),
        ).fetchone()
        if seen:
            return {"ok": True, "duplicate": True, "order_no": order_no}

        # Buggy sequence: writes ledger row first; if stock check fails below,
        # raises without rolling back the implicit transaction on self.conn!
        self.conn.execute(
            "INSERT INTO webhook_deliveries (delivery_id, tenant_id, order_no, received_at) VALUES (?, ?, ?, ?)",
            (delivery_id, tenant_id, order_no, datetime.now(timezone.utc).isoformat()),
        )
        self.conn.execute(
            "INSERT INTO outbound_ledger (tenant_id, order_no, sku, qty) VALUES (?, ?, ?, ?)",
            (tenant_id, order_no, sku, qty),
        )

        stock = self.conn.execute(
            "SELECT on_hand_qty FROM inventory WHERE tenant_id = ? AND sku = ?",
            (tenant_id, sku),
        ).fetchone()
        if not stock or int(stock["on_hand_qty"]) < qty:
            raise InsufficientStockError(f"insufficient stock for {tenant_id}:{sku}")

        self.conn.execute(
            "UPDATE inventory SET on_hand_qty = on_hand_qty - ? WHERE tenant_id = ? AND sku = ?",
            (qty, tenant_id, sku),
        )
        self.conn.commit()
        self.notifier.notify_shipped(tenant_id, order_no, sku, qty)
        return {"ok": True, "duplicate": False, "order_no": order_no}
