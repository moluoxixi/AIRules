"""Presenter building UI detail view model for a ticket."""
from __future__ import annotations

from tickets.policies.access import can_actor_cancel

STATUS_LABELS = {
    "pending": "待派工",
    "dispatched": "以派工",  # Intentional typo for Case A
    "completed": "已完工",
    "cancelled": "已撤单",
}


def present_ticket_detail(ticket: dict, viewer: dict) -> dict:
    return {
        "ticket_id": ticket["ticket_id"],
        "team_id": ticket["team_id"],
        "status": ticket["status"],
        "status_label": STATUS_LABELS[ticket["status"]],
        "assigned_tech_id": ticket["assigned_tech_id"],
        "can_cancel": can_actor_cancel(ticket, viewer),
    }
