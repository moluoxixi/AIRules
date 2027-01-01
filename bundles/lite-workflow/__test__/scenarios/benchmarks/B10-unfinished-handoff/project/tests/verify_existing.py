from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio.api import BookingDesk


class BookingTest(unittest.TestCase):
    def test_evening_yoga(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        desk = BookingDesk(conn)
        conn.execute("INSERT INTO classes VALUES ('Yoga', 1)")
        first = desk.reserve("Yoga", "Zhou")
        second = desk.reserve("Yoga", "Chen")
        self.assertTrue(desk.cancel(first, "Zhou"))
        row = conn.execute("SELECT status FROM bookings WHERE id=?", (second,)).fetchone()
        self.assertEqual(row[0], "booked")


if __name__ == "__main__":
    unittest.main()
