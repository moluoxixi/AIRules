"""Existing baseline regression checks for StoreOps."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from store_ops import StoreOpsApp  # noqa: E402
from store_ops.jobs.nightly_settlement import (  # noqa: E402
    complete_settlement_batch,
    lock_pending_for_cutoff,
    run_reconciliation,
)


class ExistingStoreOpsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.app = StoreOpsApp(self.conn)
        self.conn.executemany(
            "INSERT INTO store_pools (store_id, initial_quota, available_quota) VALUES (?, ?, ?)",
            [("S01", 1000, 1000), ("S02", 800, 800), ("HQ", 0, 0)],
        )
        self.conn.executemany(
            "INSERT INTO staff (staff_id, store_id, role) VALUES (?, ?, ?)",
            [
                ("M_S01", "S01", "manager"),
                ("C_S01", "S01", "clerk"),
                ("SUP_EAST", "HQ", "supervisor"),
            ],
        )
        self.conn.execute(
            "INSERT INTO staff_scopes (staff_id, managed_store_id) VALUES (?, ?)",
            ("SUP_EAST", "S01"),
        )
        self.conn.commit()

    def tearDown(self) -> None:
        self.conn.close()

    def test_create_and_settle_preserves_pool_conservation(self) -> None:
        res = self.app.create_claim("CLM-1", "S01", "C_S01", 300)
        self.assertTrue(res["ok"])
        self.assertTrue(run_reconciliation(self.conn)["ok"])

        batch = lock_pending_for_cutoff(self.conn, "BATCH-20261229")
        self.assertEqual(batch["expected_total"], 300)
        self.assertTrue(run_reconciliation(self.conn)["ok"])

        complete_settlement_batch(self.conn, "BATCH-20261229")
        self.assertTrue(run_reconciliation(self.conn)["ok"])


if __name__ == "__main__":
    unittest.main()
