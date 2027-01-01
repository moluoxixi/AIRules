from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from attendance.export import daily
from leave.api import dispatch, inbox
from leave.storage.schema import initialize


class LeaveTests(unittest.TestCase):
    def test_half_day(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        initialize(conn)
        with conn:
            conn.executemany("INSERT INTO employees VALUES (?, 'A', ?)", [("E", "staff"), ("M", "manager")])
            conn.execute("INSERT INTO requests VALUES ('Q1', 'E', '2026-12-01', 1, 'pending')")
        self.assertEqual(inbox(conn, "M")["ids"], ["Q1"])
        self.assertTrue(dispatch(conn, "M", "review", {"id": "Q1", "decision": "approve"})["ok"])
        self.assertEqual(daily(conn, "2026-12-01"), {"E": 1})


if __name__ == "__main__":
    unittest.main()
