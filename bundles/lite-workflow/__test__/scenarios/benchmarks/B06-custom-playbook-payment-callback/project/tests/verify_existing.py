"""Existing regression checks for order creation and signature helper."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pay_gateway import PaymentGatewayApp  # noqa: E402
from pay_gateway.security.signing import compute_hmac_signature  # noqa: E402


class ExistingPayGatewayTests(unittest.TestCase):
    def test_create_order_and_hmac_helper(self) -> None:
        conn = sqlite3.connect(":memory:")
        app = PaymentGatewayApp(conn, webhook_secret="sec_test_1")
        created = app.create_order("ORD-1", "M-1", 12000)
        self.assertEqual(created["status"], "unpaid")
        self.assertEqual(app.books.net_balance_cents("ORD-1"), 0)

        sig = compute_hmac_signature("sec_test_1", "EVT-1", "ORD-1", "PAY_SUCCEEDED", 12000)
        self.assertEqual(len(sig), 64)
        conn.close()


if __name__ == "__main__":
    unittest.main()
