"""Order checkout and summary facade."""
from __future__ import annotations

import sqlite3

from billing.pricing.calculator import compute_order_lines
from billing.refunds.processor import process_line_refund
from billing.storage.ledger_store import LedgerStore


class BillingApp:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.store = LedgerStore(conn)
        self.conn = conn

    def checkout(self, order_id: str, items: list[dict], discount: float | str = "0.00") -> dict:
        priced = compute_order_lines(items, discount)
        self.conn.execute(
            """
            INSERT INTO orders (order_id, gross_yuan, discount_yuan, payable_yuan, refunded_yuan)
            VALUES (?, ?, ?, ?, 0.0)
            """,
            (order_id, priced["gross_yuan"], priced["discount_yuan"], priced["payable_yuan"]),
        )
        for idx, line in enumerate(priced["lines"]):
            self.conn.execute(
                """
                INSERT INTO order_lines (order_id, line_id, seq, subtotal_yuan, payable_yuan, refunded)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (order_id, line["line_id"], idx, line["subtotal_yuan"], line["payable_yuan"]),
            )
        self.conn.commit()
        return self.get_order_summary(order_id)

    def refund_line(self, order_id: str, line_id: str) -> dict:
        return process_line_refund(self.conn, order_id, line_id)

    def get_order_summary(self, order_id: str) -> dict:
        order = self.conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
        if not order:
            raise KeyError(order_id)
        lines = self.conn.execute(
            "SELECT * FROM order_lines WHERE order_id = ? ORDER BY seq ASC",
            (order_id,),
        ).fetchall()
        return {
            "order_id": order["order_id"],
            "gross_yuan": order["gross_yuan"],
            "discount_yuan": order["discount_yuan"],
            "payable_yuan": order["payable_yuan"],
            "refunded_yuan": order["refunded_yuan"],
            "lines": [
                {
                    "line_id": r["line_id"],
                    "subtotal_yuan": r["subtotal_yuan"],
                    "payable_yuan": r["payable_yuan"],
                    "refunded": bool(r["refunded"]),
                }
                for r in lines
            ],
        }
