from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from console import Operations


class OperationsTests(unittest.TestCase):
    def test_order_list_and_directory(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        ops = Operations(conn)
        conn.executescript("""
            INSERT INTO staff VALUES ('Lin', 1), ('Zhu', 0);
            INSERT INTO stores VALUES ('A', '东店'), ('B', '西店');
            INSERT INTO assignments VALUES ('Lin', 'A'), ('Zhu', 'A');
            INSERT INTO orders VALUES ('01', 'A', '2026-01-01', 'paid', 300, '001', 30);
            INSERT INTO orders VALUES ('02', 'B', '2026-01-02', 'paid', 120, '002', 10);
        """)
        self.assertEqual([r["order_id"] for r in ops.list_orders("Lin", status="paid")], ["01"])
        with self.assertRaises(PermissionError):
            ops.list_orders("Lin", store_id="B")
        with self.assertRaises(PermissionError):
            ops.download_stores("Zhu")
        self.assertEqual(ops.download_stores("Lin").decode("utf-8-sig"), "store_id,name\r\nA,东店\r\n")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM download_log").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
