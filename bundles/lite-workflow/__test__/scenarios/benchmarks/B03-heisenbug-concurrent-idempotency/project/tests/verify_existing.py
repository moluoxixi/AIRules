"""Existing smoke tests for WarehouseApp."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from warehouse import WarehouseApp  # noqa: E402


class ExistingWarehouseTests(unittest.TestCase):
    def test_single_outbound_and_reconcile(self) -> None:
        conn = sqlite3.connect(":memory:")
        app = WarehouseApp(conn)
        app.seed_stock("T1", "SKU-1", 20)

        res = app.handle_webhook(
            {"delivery_id": "D-1", "tenant_id": "T1", "order_no": "O-100", "sku": "SKU-1", "qty": 5}
        )
        self.assertTrue(res["ok"])
        self.assertFalse(res["duplicate"])

        same_delivery = app.handle_webhook(
            {"delivery_id": "D-1", "tenant_id": "T1", "order_no": "O-100", "sku": "SKU-1", "qty": 5}
        )
        self.assertTrue(same_delivery["duplicate"])

        audit_log = json.dumps(
            {"delivery_id": "D-1", "tenant_id": "T1", "order_no": "O-100", "sku": "SKU-1", "qty": 5, "accepted": True}
        )
        report = app.reconcile(audit_log)
        self.assertEqual(len(report), 1)
        self.assertTrue(report[0]["balanced"])
        self.assertEqual(report[0]["on_hand_qty"], 15)
        conn.close()


if __name__ == "__main__":
    unittest.main()
