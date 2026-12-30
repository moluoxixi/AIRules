"""Existing baseline regression tests for procurement drafts and compliance report."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from procurement import ProcurementFacade  # noqa: E402
from procurement.audit.compliance_export import generate_compliance_report  # noqa: E402


class ExistingProcurementTests(unittest.TestCase):
    def test_seed_budget_draft_and_conservation(self) -> None:
        conn = sqlite3.connect(":memory:")
        app = ProcurementFacade(conn)
        conn.executemany(
            "INSERT INTO users (user_id, dept_id, role) VALUES (?, ?, ?)",
            [("EMP_1", "ENG", "applicant"), ("MGR_1", "ENG", "approver")],
        )
        conn.commit()
        app.budgets.seed_budget("ENG", 100000)

        draft = app.create_draft("REQ-1", "ENG", "EMP_1", "云服务器扩容", 30000)
        self.assertTrue(draft["ok"])

        report = generate_compliance_report(conn, "ENG")
        self.assertTrue(report["conserved"])
        self.assertEqual(report["budget"]["available_cents"], 100000)
        conn.close()


if __name__ == "__main__":
    unittest.main()
