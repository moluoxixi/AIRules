"""Webhook ingestion facade."""
from __future__ import annotations

import sqlite3

from warehouse.adapters.notifier import OutboundNotifier
from warehouse.services.allocation import AllocationService, InsufficientStockError
from warehouse.services.reconcile_report import build_reconciliation_report
from warehouse.storage.db import init_warehouse_db


class WarehouseApp:
    def __init__(self, conn: sqlite3.Connection, notifier: OutboundNotifier | None = None) -> None:
        self.conn = conn
        init_warehouse_db(self.conn)
        self.notifier = notifier or OutboundNotifier()
        self.allocator = AllocationService(self.conn, self.notifier)

    def seed_stock(self, tenant_id: str, sku: str, qty: int) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO inventory (tenant_id, sku, initial_qty, on_hand_qty) VALUES (?, ?, ?, ?)",
            (tenant_id, sku, qty, qty),
        )
        self.conn.commit()

    def handle_webhook(self, payload: dict) -> dict:
        try:
            return self.allocator.process_outbound(payload)
        except InsufficientStockError:
            return {"ok": False, "error": "insufficient_stock", "order_no": payload.get("order_no")}

    def reconcile(self, gateway_audit_jsonl: str) -> list[dict]:
        return build_reconciliation_report(self.conn, gateway_audit_jsonl)
