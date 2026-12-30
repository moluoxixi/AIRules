"""SQLite schema and demo seed for store shift roster."""
from __future__ import annotations

import sqlite3


def init_db(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS staff_directory (
            staff_code TEXT PRIMARY KEY,
            staff_name TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS shifts (
            shift_id TEXT PRIMARY KEY,
            work_date TEXT NOT NULL,
            slot_code TEXT NOT NULL,
            hours INTEGER NOT NULL,
            staff_code TEXT NOT NULL,
            staff_name TEXT NOT NULL,
            locked INTEGER NOT NULL DEFAULT 0
        );
        """
    )
    conn.commit()


def seed_demo_shifts(conn: sqlite3.Connection) -> None:
    init_db(conn)
    conn.executemany(
        "INSERT OR REPLACE INTO staff_directory (staff_code, staff_name) VALUES (?, ?)",
        [("E01", "林晓"), ("E02", "周凯"), ("E03", "陈楠")],
    )
    conn.executemany(
        """
        INSERT OR REPLACE INTO shifts (shift_id, work_date, slot_code, hours, staff_code, staff_name, locked)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("SH-101", "2026-12-30", "MORNING", 4, "E01", "林晓", 0),
            ("SH-102", "2026-12-30", "EVENING", 6, "E02", "周凯", 0),
            ("SH-103", "2026-12-30", "CLOSING", 5, "E03", "陈楠", 0),
            ("SH-201", "2026-12-31", "MORNING", 4, "E03", "陈楠", 1),
            ("SH-202", "2026-12-31", "EVENING", 6, "E01", "林晓", 0),
        ],
    )
    conn.commit()
