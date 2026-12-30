"""Existing baseline checks for simple even-split orders and v1 integrations."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from billing import BillingApp  # noqa: E402
from billing.integrations.legacy_erp_feed import export_erp_rows  # noqa: E402
from billing.integrations.webhook_v1 import build_v1_refund_event  # noqa: E402


class ExistingBillingTests(unittest.TestCase):
    def test_even_discount_and_downstream_v1_feeds(self) -> None:
        conn = sqlite3.connect(":memory:")
        app = BillingApp(conn)
        app.checkout(
            "ORD-EVEN",
            [
                {"line_id": "L1", "unit_price": "15.00", "qty": 1},
                {"line_id": "L2", "unit_price": "25.00", "qty": 1},
            ],
            discount="4.00",
        )
        res = app.refund_line("ORD-EVEN", "L1")
        self.assertTrue(res["ok"])

        evt = build_v1_refund_event(app, "ORD-EVEN", res)
        self.assertEqual(evt["refund_amount_yuan"], "13.50")
        self.assertEqual(evt["remaining_payable_yuan"], "22.50")

        erp = export_erp_rows(app, ["ORD-EVEN"])
        self.assertEqual(erp[0]["net_settled"], "22.50")
        conn.close()


if __name__ == "__main__":
    unittest.main()
