"""Promotional voucher grant & revocation service."""
from __future__ import annotations

import sqlite3

VOUCHER_THRESHOLD_CENTS = 10000


class VoucherService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.row_factory = sqlite3.Row

    def grant_if_eligible(self, order_id: str, member_id: str, amount_cents: int) -> None:
        if amount_cents < VOUCHER_THRESHOLD_CENTS:
            return
        existing = self.conn.execute(
            "SELECT voucher_id FROM vouchers WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        if existing:
            return
        self.conn.execute(
            "INSERT INTO vouchers (order_id, member_id, status) VALUES (?, ?, 'active')",
            (order_id, member_id),
        )

    def revoke_for_order(self, order_id: str) -> None:
        self.conn.execute(
            "UPDATE vouchers SET status = 'revoked' WHERE order_id = ? AND status = 'active'",
            (order_id,),
        )

    def list_vouchers(self, order_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT voucher_id, order_id, member_id, status FROM vouchers WHERE order_id = ? ORDER BY voucher_id ASC",
            (order_id,),
        ).fetchall()
        return [dict(r) for r in rows]
