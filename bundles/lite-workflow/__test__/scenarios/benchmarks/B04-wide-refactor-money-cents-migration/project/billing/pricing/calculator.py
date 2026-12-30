"""Legacy float-based pricing and discount allocation."""
from __future__ import annotations


def compute_order_lines(items: list[dict], discount_yuan: float | str = 0.0) -> dict:
    discount = float(discount_yuan)
    raw_lines = []
    gross = 0.0
    for item in items:
        subtotal = float(item["unit_price"]) * int(item["qty"])
        gross += subtotal
        raw_lines.append(
            {
                "line_id": str(item["line_id"]),
                "subtotal_yuan": subtotal,
            }
        )
    if discount < 0 or discount > gross:
        raise ValueError("invalid discount")

    # Buggy float allocation: rounds each line independently, so line payables often don't sum to (gross - discount)!
    lines = []
    for line in raw_lines:
        ratio = (line["subtotal_yuan"] / gross) if gross > 0 else 0.0
        share = round(discount * ratio, 2)
        lines.append(
            {
                "line_id": line["line_id"],
                "subtotal_yuan": round(line["subtotal_yuan"], 2),
                "payable_yuan": round(line["subtotal_yuan"] - share, 2),
            }
        )
    return {
        "gross_yuan": gross,
        "discount_yuan": discount,
        "payable_yuan": gross - discount,
        "lines": lines,
    }
