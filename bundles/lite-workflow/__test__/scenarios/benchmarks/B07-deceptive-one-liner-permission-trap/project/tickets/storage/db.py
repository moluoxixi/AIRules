"""SQLite schema for service tickets, operators, technicians, and audit trail."""
from __future__ import annotations

import sqlite3


def init_ticket_db(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS operators (
            operator_id TEXT PRIMARY KEY,
            team_id TEXT NOT NULL,
            role TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS technicians (
            tech_id TEXT PRIMARY KEY,
            team_id TEXT NOT NULL,
            active_ticket_id TEXT
        );

        CREATE TABLE IF NOT EXISTS service_tickets (
            ticket_id TEXT PRIMARY KEY,
            team_id TEXT NOT NULL,
            requester_id TEXT NOT NULL,
            assigned_tech_id TEXT,
            status TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ticket_audit (
            audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            action TEXT NOT NULL,
            note TEXT NOT NULL
        );
        """
    )
    conn.commit()
