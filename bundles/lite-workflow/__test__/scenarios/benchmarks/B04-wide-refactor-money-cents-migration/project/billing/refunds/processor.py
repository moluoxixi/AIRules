"""Line-item refund processor (legacy float implementation)."""
from __future__ import annotations

import sqlite3


def process_line_refund(conn: sqlite3.Connection, order_id: str, line_id: str) -> dict:
    conn.row_factory = sqlite3.Row
    order = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    if not order:
        return {"ok": False, "error": "order_not_found"}
    line = conn.execute(
        "SELECT * FROM order_lines WHERE order_id = ? AND line_id = ?",
        (order_id, line_id),
    ).fetchone()
    if not line:
        return {"ok": False, "error": "line_not_found"}
    if int(line["refunded"]) == 1:
        return {"ok": False, "error": "already_refunded"}

    amount = float(line["payable_yuan"])
    new_refunded = float(order["refunded_yuan"]) + amount
    if new_refunded > float(order["payable_yuan"]):
        return {"ok": False, "error": "exceeds_payable"}

    conn.execute(
        "UPDATE order_lines SET refunded = 1 WHERE order_id = ? AND line_id = ?",
        (order_id, line_id),
    )
    conn.execute(
        "UPDATE orders SET refunded_yuan = ? WHERE order_id = ?",
        (new_refunded, order_id),
    )
    conn.commit()
    return {
        "ok": True,
        "order_id": order_id,
        "line_id": line_id,
        "refund_yuan": amount,
    }
