"""Downstream Finance ERP daily feed exporter (v1 two-decimal yuan contract)."""
from __future__ import annotations


def export_erp_rows(app, order_ids: list[str]) -> list[dict]:
    rows = []
    for oid in order_ids:
        summary = app.get_order_summary(oid)
        net_yuan = float(summary["payable_yuan"]) - float(summary["refunded_yuan"])
        rows.append(
            {
                "order_id": summary["order_id"],
                "gross": f"{float(summary['gross_yuan']):.2f}",
                "discount": f"{float(summary['discount_yuan']):.2f}",
                "payable": f"{float(summary['payable_yuan']):.2f}",
                "refunded": f"{float(summary['refunded_yuan']):.2f}",
                "net_settled": f"{net_yuan:.2f}",
            }
        )
    return rows
