"""Existing regression checks for requester pending cancellation and technician dispatch."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tickets import TicketApp  # noqa: E402


class ExistingTicketTests(unittest.TestCase):
    def test_requester_pending_cancel_and_dispatch_complete(self) -> None:
        conn = sqlite3.connect(":memory:")
        app = TicketApp(conn)
        conn.executemany(
            "INSERT INTO operators (operator_id, team_id, role) VALUES (?, ?, ?)",
            [("OP_1", "NORTH", "member"), ("LEAD_N", "NORTH", "team_lead")],
        )
        conn.execute("INSERT INTO technicians (tech_id, team_id, active_ticket_id) VALUES ('TECH_1', 'NORTH', NULL)")
        conn.commit()

        app.create_ticket("TK-1", "NORTH", "OP_1")
        self.assertTrue(app.get_detail("TK-1", "OP_1")["can_cancel"])
        self.assertTrue(app.cancel_ticket("TK-1", "OP_1", "duplicate")["ok"])

        app.create_ticket("TK-2", "NORTH", "OP_1")
        self.assertTrue(app.dispatch_ticket("TK-2", "TECH_1")["ok"])
        self.assertFalse(app.get_detail("TK-2", "OP_1")["can_cancel"])
        self.assertTrue(app.complete_ticket("TK-2")["ok"])
        conn.close()


if __name__ == "__main__":
    unittest.main()
