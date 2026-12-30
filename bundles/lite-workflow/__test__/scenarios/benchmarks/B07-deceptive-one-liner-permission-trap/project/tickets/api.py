"""Public facade for ticket lifecycle and view rendering."""
from __future__ import annotations

import sqlite3

from tickets.dispatch.roster_lock import assign_technician, release_technician
from tickets.policies.access import can_actor_cancel
from tickets.storage.db import init_ticket_db
from tickets.views.detail_presenter import present_ticket_detail


class TicketApp:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        init_ticket_db(self.conn)

    def create_ticket(self, ticket_id: str, team_id: str, requester_id: str) -> dict:
        self.conn.execute(
            "INSERT INTO service_tickets (ticket_id, team_id, requester_id, assigned_tech_id, status) VALUES (?, ?, ?, NULL, 'pending')",
            (ticket_id, team_id, requester_id),
        )
        self.conn.execute(
            "INSERT INTO ticket_audit (ticket_id, actor_id, action, note) VALUES (?, ?, 'CREATE', '')",
            (ticket_id, requester_id),
        )
        self.conn.commit()
        return {"ok": True, "ticket_id": ticket_id, "status": "pending"}

    def dispatch_ticket(self, ticket_id: str, tech_id: str) -> dict:
        return assign_technician(self.conn, ticket_id, tech_id)

    def complete_ticket(self, ticket_id: str) -> dict:
        row = self.conn.execute("SELECT * FROM service_tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
        if not row or row["status"] != "dispatched":
            return {"ok": False, "error": "invalid_state"}
        release_technician(self.conn, row["assigned_tech_id"], ticket_id)
        self.conn.execute("UPDATE service_tickets SET status = 'completed' WHERE ticket_id = ?", (ticket_id,))
        self.conn.commit()
        return {"ok": True, "ticket_id": ticket_id, "status": "completed"}

    def get_detail(self, ticket_id: str, viewer_id: str) -> dict:
        ticket = self.conn.execute("SELECT * FROM service_tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
        viewer = self.conn.execute("SELECT * FROM operators WHERE operator_id = ?", (viewer_id,)).fetchone()
        if not ticket or not viewer:
            raise KeyError("unknown ticket or viewer")
        return present_ticket_detail(dict(ticket), dict(viewer))

    def cancel_ticket(self, ticket_id: str, actor_id: str, reason: str = "") -> dict:
        ticket = self.conn.execute("SELECT * FROM service_tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
        actor = self.conn.execute("SELECT * FROM operators WHERE operator_id = ?", (actor_id,)).fetchone()
        if not ticket or not actor:
            return {"ok": False, "error": "not_found"}
        if not can_actor_cancel(dict(ticket), dict(actor)):
            return {"ok": False, "error": "forbidden"}

        self.conn.execute("UPDATE service_tickets SET status = 'cancelled' WHERE ticket_id = ?", (ticket_id,))
        self.conn.execute(
            "INSERT INTO ticket_audit (ticket_id, actor_id, action, note) VALUES (?, ?, 'CANCEL', ?)",
            (ticket_id, actor_id, reason),
        )
        self.conn.commit()
        return {"ok": True, "ticket_id": ticket_id, "status": "cancelled"}
