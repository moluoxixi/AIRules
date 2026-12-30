"""Existing baseline regression tests for LoyaltyApp and finance liability export."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audit.finance_liability_export import export_member_liability_cents  # noqa: E402
from loyalty import LoyaltyApp  # noqa: E402


class ExistingLoyaltyTests(unittest.TestCase):
    def test_grant_redeem_and_liability_export(self) -> None:
        conn = sqlite3.connect(":memory:")
        app = LoyaltyApp(conn)
        app.grant_points("M01", "B1", 500, "2026-10-01", "2027-10-01")
        app.grant_points("M01", "B2", 300, "2026-10-02", "2027-11-01")

        res = app.redeem_points("M01", "ORD-1", 600, "2026-10-10")
        self.assertTrue(res["ok"])

        report = export_member_liability_cents(app, ["M01"], "2026-10-10")
        self.assertEqual(report["total_liability_cents"], 200)
        conn.close()


if __name__ == "__main__":
    unittest.main()
