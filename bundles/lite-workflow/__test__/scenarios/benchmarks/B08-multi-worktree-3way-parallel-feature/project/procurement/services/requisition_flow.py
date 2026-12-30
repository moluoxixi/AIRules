"""Requisition workflow facade."""
from __future__ import annotations

import sqlite3

from procurement.domain.budget_engine import BudgetEngine
from procurement.storage.sqlite_store import init_procurement_db


class ProcurementFacade:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        init_procurement_db(conn)
        self.budgets = BudgetEngine(conn)

    def create_draft(self, req_id: str, dept_id: str, applicant_id: str, title: str, amount_cents: int) -> dict:
        if amount_cents <= 0:
            raise ValueError("amount_cents must be positive")
        user = self.conn.execute("SELECT * FROM users WHERE user_id = ?", (applicant_id,)).fetchone()
        if not user or user["dept_id"] != dept_id:
            return {"ok": False, "error": "forbidden"}
        self.conn.execute(
            """
            INSERT INTO requisitions (req_id, dept_id, applicant_id, title, amount_cents, frozen_cents, status, revision)
            VALUES (?, ?, ?, ?, ?, 0, 'draft', 1)
            """,
            (req_id, dept_id, applicant_id, title, int(amount_cents)),
        )
        self.conn.execute(
            """
            INSERT INTO approval_history (req_id, actor_id, action, amount_cents, revision, note)
            VALUES (?, ?, 'CREATE_DRAFT', ?, 1, '')
            """,
            (req_id, applicant_id, int(amount_cents)),
        )
        self.conn.commit()
        return {"ok": True, "req_id": req_id, "status": "draft", "revision": 1}

    def list_requisitions(self, dept_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM requisitions WHERE dept_id = ? ORDER BY req_id ASC",
            (dept_id,),
        ).fetchall()
        return [
            {
                "req_id": r["req_id"],
                "dept_id": r["dept_id"],
                "applicant_id": r["applicant_id"],
                "title": r["title"],
                "amount_cents": int(r["amount_cents"]),
                "frozen_cents": int(r["frozen_cents"]),
                "status": r["status"],
                "revision": int(r["revision"]),
            }
            for r in rows
        ]

    def submit_for_approval(self, req_id: str, actor_id: str) -> dict:
        raise NotImplementedError("submit_for_approval is pending implementation")

    def review_requisition(self, req_id: str, approver_id: str, decision: str, note: str = "") -> dict:
        raise NotImplementedError("review_requisition is pending implementation")

    def resubmit_requisition(self, req_id: str, actor_id: str, new_amount_cents: int, note: str = "") -> dict:
        raise NotImplementedError("resubmit_requisition is pending implementation")
