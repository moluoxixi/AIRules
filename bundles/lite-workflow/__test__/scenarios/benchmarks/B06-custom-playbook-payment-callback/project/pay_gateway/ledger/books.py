"""SQLite storage for orders, ledger entries, and promotional vouchers."""
from __future__ import annotations

import sqlite3


class LedgerBook:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.row_factory = sqlite3.Row
        self.init_schema()

    def init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                member_id TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
                status TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ledger_entries (
                entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                delta_cents INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS vouchers (
                voucher_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT NOT NULL,
                member_id TEXT NOT NULL,
                status TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    def get_order(self, order_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
        return dict(row) if row else None

    def net_balance_cents(self, order_id: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(delta_cents), 0) AS net FROM ledger_entries WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        return int(row["net"])

    def list_entries(self, order_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT kind, delta_cents FROM ledger_entries WHERE order_id = ? ORDER BY entry_id ASC",
            (order_id,),
        ).fetchall()
        return [{"kind": r["kind"], "delta_cents": int(r["delta_cents"])} for r in rows]
