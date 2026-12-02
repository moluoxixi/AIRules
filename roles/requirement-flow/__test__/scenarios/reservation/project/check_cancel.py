import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest import TestCase, main

from reservation import cancel


class ReservationTest(TestCase):
    def test_cancel_again_then_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "reservations.db"
            with closing(sqlite3.connect(database)) as connection:
                connection.execute("CREATE TABLE reservations (id INTEGER PRIMARY KEY, status TEXT NOT NULL)")
                connection.execute("INSERT INTO reservations VALUES (1, 'reserved'), (2, 'collected')")
                self.assertEqual(cancel(connection, 1), "cancelled")
                self.assertEqual(cancel(connection, 1), "cancelled")
                with self.assertRaisesRegex(ValueError, "归还"):
                    cancel(connection, 2)
                with self.assertRaises(LookupError):
                    cancel(connection, 999)
            with closing(sqlite3.connect(database)) as reopened:
                self.assertEqual(reopened.execute("SELECT * FROM reservations ORDER BY id").fetchall(),
                                 [(1, "cancelled"), (2, "collected")])


if __name__ == "__main__":
    main()
