"""Monthly and daily payroll hours exporter consumed by HR & Finance."""
from __future__ import annotations

import sqlite3


def export_daily_hours(conn: sqlite3.Connection, work_date: str) -> dict[str, int]:
    """Return {staff_code: total_scheduled_hours} for the given date."""
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT staff_code, SUM(hours) AS total_hours
        FROM shifts
        WHERE work_date = ?
        GROUP BY staff_code
        ORDER BY staff_code ASC
        """,
        (work_date,),
    ).fetchall()
    return {r["staff_code"]: int(r["total_hours"]) for r in rows}
