"""SQLite database schema for multi-tenant warehouse stock and outbound ledger."""
from __future__ import annotations

import sqlite3


def init_warehouse_db(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS inventory (
            tenant_id TEXT NOT NULL,
            sku TEXT NOT NULL,
            initial_qty INTEGER NOT NULL,
            on_hand_qty INTEGER NOT NULL,
            PRIMARY KEY (tenant_id, sku)
        );

        CREATE TABLE IF NOT EXISTS webhook_deliveries (
            delivery_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            order_no TEXT NOT NULL,
            received_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS outbound_ledger (
            entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id TEXT NOT NULL,
            order_no TEXT NOT NULL,
            sku TEXT NOT NULL,
            qty INTEGER NOT NULL
        );
        """
    )
    conn.commit()
