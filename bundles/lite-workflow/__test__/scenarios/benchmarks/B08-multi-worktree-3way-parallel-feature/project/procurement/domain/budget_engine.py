"""Department budget state transitions (available <-> frozen -> spent)."""
from __future__ import annotations

import sqlite3


class BudgetEngine:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.row_factory = sqlite3.Row

    def seed_budget(self, dept_id: str, allocated_cents: int) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO dept_budgets (dept_id, allocated_cents, available_cents, frozen_cents, spent_cents)
            VALUES (?, ?, ?, 0, 0)
            """,
            (dept_id, int(allocated_cents), int(allocated_cents)),
        )
        self.conn.commit()

    def get_budget(self, dept_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM dept_budgets WHERE dept_id = ?", (dept_id,)).fetchone()
        if not row:
            return None
        return {
            "dept_id": row["dept_id"],
            "allocated_cents": int(row["allocated_cents"]),
            "available_cents": int(row["available_cents"]),
            "frozen_cents": int(row["frozen_cents"]),
            "spent_cents": int(row["spent_cents"]),
        }
