"""Existing regression tests for B02 roster server and payroll export."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reports.payroll_export import export_daily_hours  # noqa: E402
from server.db.schema import seed_demo_shifts  # noqa: E402
from server.http_app import create_server  # noqa: E402


class ExistingRosterTests(unittest.TestCase):
    def test_roster_endpoint_and_payroll_hours(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "roster.sqlite")
            with sqlite3.connect(db_path) as conn:
                seed_demo_shifts(conn)
                hours = export_daily_hours(conn, "2026-12-30")
            self.assertEqual(hours, {"E01": 4, "E02": 6, "E03": 5})

            httpd = create_server(db_path)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                port = httpd.server_address[1]
                with urlopen(f"http://127.0.0.1:{port}/api/roster?date=2026-12-30&viewer=E01") as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(payload["shifts"]), 3)
                self.assertEqual(payload["shifts"][0]["shift_id"], "SH-101")
            finally:
                httpd.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
