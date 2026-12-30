"""SQLite schema for department budgets, requisitions, and approval history."""
from __future__ import annotations

import sqlite3


def init_procurement_db(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            dept_id TEXT NOT NULL,
            role TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS dept_budgets (
            dept_id TEXT PRIMARY KEY,
            allocated_cents INTEGER NOT NULL,
            available_cents INTEGER NOT NULL,
            frozen_cents INTEGER NOT NULL DEFAULT 0,
            spent_cents INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS requisitions (
            req_id TEXT PRIMARY KEY,
            dept_id TEXT NOT NULL,
            applicant_id TEXT NOT NULL,
            title TEXT NOT NULL,
            amount_cents INTEGER NOT NULL,
            frozen_cents INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL,
            revision INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS approval_history (
            hist_id INTEGER PRIMARY KEY AUTOINCREMENT,
            req_id TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            action TEXT NOT NULL,
            amount_cents INTEGER NOT NULL,
            revision INTEGER NOT NULL,
            note TEXT NOT NULL
        );
        """
    )
    conn.commit()
