"""Legacy SQLite store persisting float yuan columns."""
from __future__ import annotations

import sqlite3


class LedgerStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.row_factory = sqlite3.Row
        self.init_schema()

    def init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                gross_yuan REAL NOT NULL,
                discount_yuan REAL NOT NULL,
                payable_yuan REAL NOT NULL,
                refunded_yuan REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS order_lines (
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
        self.conn.commit()
