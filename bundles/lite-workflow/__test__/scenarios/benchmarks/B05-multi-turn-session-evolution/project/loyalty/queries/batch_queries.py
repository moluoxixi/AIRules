"""Query helpers shared by member center and finance liability audit."""
from __future__ import annotations

import sqlite3


def query_active_batches(
    conn: sqlite3.Connection,
    member_id: str,
    as_of_date: str,
) -> list[dict]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT batch_id, member_id, initial_points, remaining_points, granted_on, expires_on
        FROM point_batches
        WHERE member_id = ? AND remaining_points > 0
        ORDER BY seq ASC
        """,
        (member_id,),
    ).fetchall()
    return [
        {
            "batch_id": r["batch_id"],
            "member_id": r["member_id"],
            "initial_points": int(r["initial_points"]),
            "remaining_points": int(r["remaining_points"]),
            "granted_on": r["granted_on"],
            "expires_on": r["expires_on"],
        }
        for r in rows
    ]
