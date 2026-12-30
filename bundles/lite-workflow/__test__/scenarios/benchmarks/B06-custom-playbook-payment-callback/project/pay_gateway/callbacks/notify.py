"""Payment gateway order creation and webhook notification facade."""
from __future__ import annotations

import sqlite3

from pay_gateway.ledger.books import LedgerBook
from pay_gateway.services.voucher_grant import VoucherService


class PaymentGatewayApp:
    def __init__(self, conn: sqlite3.Connection, webhook_secret: str) -> None:
        self.conn = conn
        self.webhook_secret = webhook_secret
        self.books = LedgerBook(conn)
        self.vouchers = VoucherService(conn)

    def create_order(self, order_id: str, member_id: str, amount_cents: int) -> dict:
        if amount_cents <= 0:
            raise ValueError("amount_cents must be positive")
        self.conn.execute(
            "INSERT INTO orders (order_id, member_id, amount_cents, status) VALUES (?, ?, ?, 'unpaid')",
            (order_id, member_id, int(amount_cents)),
        )
        self.conn.commit()
        return {"order_id": order_id, "status": "unpaid", "amount_cents": int(amount_cents)}

    def handle_callback(self, payload: dict) -> dict:
        """Process channel webhook payload:
            {
                "event_id": str,
                "order_id": str,
                "event_type": "PAY_SUCCEEDED" | "REFUND_SUCCEEDED",
                "amount_cents": int,
                "signature": str,
            }
        Returns:
            {"accepted": True, "order_id": str, "status": str}
            or {"accepted": False, "error": str}
        """
        raise NotImplementedError("handle_callback is pending implementation")
