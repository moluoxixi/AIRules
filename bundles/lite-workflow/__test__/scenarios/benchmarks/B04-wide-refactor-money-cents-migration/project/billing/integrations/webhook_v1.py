"""External partner refund notification payload builder (v1 contract)."""
from __future__ import annotations


def build_v1_refund_event(app, order_id: str, refund_result: dict) -> dict:
    if not refund_result.get("ok"):
        raise ValueError("cannot build webhook for failed refund")
    summary = app.get_order_summary(order_id)
    remaining = float(summary["payable_yuan"]) - float(summary["refunded_yuan"])
    return {
        "version": "1.0",
        "event": "order.line_refunded",
        "order_id": order_id,
        "line_id": refund_result["line_id"],
        "refund_amount_yuan": f"{float(refund_result['refund_yuan']):.2f}",
        "remaining_payable_yuan": f"{remaining:.2f}",
    }
