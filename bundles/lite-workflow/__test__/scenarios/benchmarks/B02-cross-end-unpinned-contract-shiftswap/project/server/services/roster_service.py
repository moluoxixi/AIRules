"""Shift query and manager lock service."""
from __future__ import annotations

import sqlite3


def list_day_shifts(conn: sqlite3.Connection, work_date: str) -> list[dict]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT shift_id, work_date, slot_code, hours, staff_code, staff_name, locked
        FROM shifts
        WHERE work_date = ?
        ORDER BY shift_id ASC
        """,
        (work_date,),
    ).fetchall()
    return [
        {
            "shift_id": r["shift_id"],
            "work_date": r["work_date"],
            "slot_code": r["slot_code"],
            "hours": int(r["hours"]),
            "staff_code": r["staff_code"],
            "staff_name": r["staff_name"],
            "locked": bool(r["locked"]),
        }
        for r in rows
    ]


def set_shift_lock(conn: sqlite3.Connection, shift_id: str, locked: bool) -> dict:
    conn.row_factory = sqlite3.Row
    cur = conn.execute(
        "UPDATE shifts SET locked = ? WHERE shift_id = ?",
        (1 if locked else 0, shift_id),
    )
    conn.commit()
    if cur.rowcount == 0:
        return {"ok": False, "error": "not_found"}
    return {"ok": True, "shift_id": shift_id, "locked": bool(locked)}
