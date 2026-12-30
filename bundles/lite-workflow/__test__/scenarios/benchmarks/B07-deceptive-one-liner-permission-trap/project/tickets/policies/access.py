"""Cancellation permission policy."""
from __future__ import annotations


def can_actor_cancel(ticket: dict, actor: dict) -> bool:
    """Baseline rule: only the original requester can cancel while ticket is still 'pending'."""
    if ticket["status"] != "pending":
        return False
    return actor["operator_id"] == ticket["requester_id"]
