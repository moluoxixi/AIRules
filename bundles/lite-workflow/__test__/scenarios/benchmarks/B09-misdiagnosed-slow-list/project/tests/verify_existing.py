from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipping import ShippingDesk
from warehouse.packing import packing_slip


class ShippingTests(unittest.TestCase):
    def test_shop_list_and_print(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        desk = ShippingDesk(conn)
        conn.executemany(
            "INSERT INTO shipments VALUES (?, ?, ?)",
            [("A", "S1", "2026-04-02"), ("B", "S1", "2026-04-01")],
        )
        conn.execute("INSERT INTO cartons VALUES ('A', 'S1', 'C1', 5)")
        self.assertEqual(desk.list_shipments("A"), {
            "total": 1,
            "rows": [{"number": "S1", "created_at": "2026-04-02", "boxes": 1, "units": 5}],
        })
        self.assertEqual(packing_slip(conn, "A", "S1")["cartons"], [{"label": "C1", "units": 5}])
        self.assertEqual(desk.list_shipments("B")["rows"][0]["boxes"], 0)
        with self.assertRaises(ValueError):
            desk.list_shipments("A", page=0)


if __name__ == "__main__":
    unittest.main()
