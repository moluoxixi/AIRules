"""Outbound SMS / event notifier double for local & production adapters."""
from __future__ import annotations


class OutboundNotifier:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def notify_shipped(self, tenant_id: str, order_no: str, sku: str, qty: int) -> None:
        self.sent.append(
            {
                "tenant_id": tenant_id,
                "order_no": order_no,
                "sku": sku,
                "qty": qty,
            }
        )
