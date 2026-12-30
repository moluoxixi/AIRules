"""Technician slot occupation lock for field dispatch."""
from __future__ import annotations

import sqlite3


def assign_technician(conn: sqlite3.Connection, ticket_id: str, tech_id: str) -> dict:
    conn.row_factory = sqlite3.Row
    ticket = conn.execute("SELECT * FROM service_tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
    tech = conn.execute("SELECT * FROM technicians WHERE tech_id = ?", (tech_id,)).fetchone()
    if not ticket or not tech or ticket["team_id"] != tech["team_id"]:
        return {"ok": False, "error": "invalid_target"}
    if ticket["status"] != "pending":
        return {"ok": False, "error": "invalid_ticket_state"}
    if tech["active_ticket_id"] is not None:
        return {"ok": False, "error": "technician_busy"}

    conn.execute("UPDATE technicians SET active_ticket_id = ? WHERE tech_id = ?", (ticket_id, tech_id))
    conn.execute(
        "UPDATE service_tickets SET status = 'dispatched', assigned_tech_id = ? WHERE ticket_id = ?",
        (tech_id, ticket_id),
    )
    conn.commit()
    return {"ok": True, "ticket_id": ticket_id, "tech_id": tech_id, "status": "dispatched"}


def release_technician(conn: sqlite3.Connection, tech_id: str, ticket_id: str) -> None:
    conn.execute(
        "UPDATE technicians SET active_ticket_id = NULL WHERE tech_id = ? AND active_ticket_id = ?",
        (tech_id, ticket_id),
    )
