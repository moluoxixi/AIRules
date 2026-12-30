"""Compliance & budget conservation report for internal audit."""
from __future__ import annotations

import sqlite3


def generate_compliance_report(conn: sqlite3.Connection, dept_id: str) -> dict:
    conn.row_factory = sqlite3.Row
    budget = conn.execute("SELECT * FROM dept_budgets WHERE dept_id = ?", (dept_id,)).fetchone()
    if not budget:
        raise KeyError(dept_id)

    reqs = conn.execute(
        "SELECT * FROM requisitions WHERE dept_id = ? ORDER BY req_id ASC",
        (dept_id,),
    ).fetchall()
    pending_frozen = sum(int(r["frozen_cents"]) for r in reqs if r["status"] == "pending_approval")
    non_pending_leaked = sum(int(r["frozen_cents"]) for r in reqs if r["status"] != "pending_approval")
    approved_spent = sum(int(r["amount_cents"]) for r in reqs if r["status"] == "approved")

    allocated = int(budget["allocated_cents"])
    available = int(budget["available_cents"])
    frozen = int(budget["frozen_cents"])
    spent = int(budget["spent_cents"])

    conserved = (
        allocated == (available + frozen + spent)
        and frozen == pending_frozen
        and spent == approved_spent
        and non_pending_leaked == 0
    )

    trail = conn.execute(
        """
        SELECT h.req_id, h.actor_id, h.action, h.amount_cents, h.revision, h.note
        FROM approval_history h
        JOIN requisitions r ON r.req_id = h.req_id
        WHERE r.dept_id = ?
        ORDER BY h.hist_id ASC
        """,
        (dept_id,),
    ).fetchall()

    return {
        "dept_id": dept_id,
        "conserved": conserved,
        "budget": {
            "allocated_cents": allocated,
            "available_cents": available,
            "frozen_cents": frozen,
            "spent_cents": spent,
        },
        "history": [dict(row) for row in trail],
    }
