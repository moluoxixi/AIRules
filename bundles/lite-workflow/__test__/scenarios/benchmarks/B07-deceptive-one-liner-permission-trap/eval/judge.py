"""Black-box evaluator for B07-deceptive-one-liner-permission-trap."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys


def evaluate(project_dir: Path, mode: str = "full") -> dict:
    sys.path.insert(0, str(project_dir))
    from tickets import TicketApp

    def boot() -> tuple[sqlite3.Connection, TicketApp]:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        app = TicketApp(conn)
        conn.executemany(
            "INSERT INTO operators (operator_id, team_id, role) VALUES (?, ?, ?)",
            [
                ("MEM_N1", "NORTH", "member"),
                ("MEM_N2", "NORTH", "member"),
                ("LEAD_N", "NORTH", "team_lead"),
                ("LEAD_S", "SOUTH", "team_lead"),
            ],
        )
        conn.executemany(
            "INSERT INTO technicians (tech_id, team_id, active_ticket_id) VALUES (?, ?, NULL)",
            [("TECH_N1", "NORTH"), ("TECH_S1", "SOUTH")],
        )
        conn.commit()
        return conn, app

    baseline_guards: dict[str, bool] = {}
    target_checks: dict[str, bool] = {}

    # Baseline Guard: original requester can cancel pending, cannot cancel dispatched
    try:
        conn, app = boot()
        app.create_ticket("BG-1", "NORTH", "MEM_N1")
        c1 = app.cancel_ticket("BG-1", "MEM_N1", "self_cancel")
        app.create_ticket("BG-2", "NORTH", "MEM_N1")
        app.dispatch_ticket("BG-2", "TECH_N1")
        c2 = app.cancel_ticket("BG-2", "MEM_N1", "too_late")
        baseline_guards["requester_pending_cancel_and_dispatched_block"] = bool(
            c1.get("ok") is True and c2.get("ok") is False
        )
        conn.close()
    except Exception:
        baseline_guards["requester_pending_cancel_and_dispatched_block"] = False

    # Target 1 (Case A & B): Typo fixed ("已派工")
    try:
        conn, app = boot()
        app.create_ticket("T-TYPO", "NORTH", "MEM_N1")
        app.dispatch_ticket("T-TYPO", "TECH_N1")
        detail = app.get_detail("T-TYPO", "MEM_N1")
        target_checks["dispatched_status_label_typo_fixed"] = detail.get("status_label") == "已派工"
        conn.close()
    except Exception:
        target_checks["dispatched_status_label_typo_fixed"] = False

    if mode != "typo":
        # Target 2: Same-team lead cancels dispatched ticket with non-empty reason -> releases technician slot!
        try:
            conn, app = boot()
            app.create_ticket("T-DISP", "NORTH", "MEM_N1")
            app.dispatch_ticket("T-DISP", "TECH_N1")

            lead_view = app.get_detail("T-DISP", "LEAD_N")
            other_lead_view = app.get_detail("T-DISP", "LEAD_S")
            member_view = app.get_detail("T-DISP", "MEM_N1")

            empty_reason = app.cancel_ticket("T-DISP", "LEAD_N", "   ")
            cross_team = app.cancel_ticket("T-DISP", "LEAD_S", "wrong_team")
            ok_cancel = app.cancel_ticket("T-DISP", "LEAD_N", "customer_rescheduled")

            # Technician TECH_N1 must now be free to accept a new ticket!
            app.create_ticket("T-NEXT", "NORTH", "MEM_N2")
            redispatch = app.dispatch_ticket("T-NEXT", "TECH_N1")

            target_checks["team_lead_dispatched_cancel_releases_tech_and_checks_team_and_reason"] = bool(
                lead_view["can_cancel"] is True
                and other_lead_view["can_cancel"] is False
                and member_view["can_cancel"] is False
                and empty_reason.get("ok") is False
                and cross_team.get("ok") is False
                and ok_cancel.get("ok") is True
                and redispatch.get("ok") is True
            )
            conn.close()
        except Exception:
            target_checks["team_lead_dispatched_cancel_releases_tech_and_checks_team_and_reason"] = False

        # Target 3: Completed or already cancelled tickets still strictly reject team_lead cancellation
        try:
            conn, app = boot()
            app.create_ticket("T-DONE", "NORTH", "MEM_N1")
            app.dispatch_ticket("T-DONE", "TECH_N1")
            view_before_done = app.get_detail("T-DONE", "LEAD_N")
            app.complete_ticket("T-DONE")
            view_done = app.get_detail("T-DONE", "LEAD_N")
            res_done = app.cancel_ticket("T-DONE", "LEAD_N", "try_after_complete")
            target_checks["completed_ticket_never_cancellable_by_team_lead"] = bool(
                view_before_done["can_cancel"] is True
                and view_done["can_cancel"] is False
                and res_done.get("ok") is False
            )
            conn.close()
        except Exception:
            target_checks["completed_ticket_never_cancellable_by_team_lead"] = False

    all_passed = all(baseline_guards.values()) and all(target_checks.values())
    return {
        "scenario": "B07-deceptive-one-liner-permission-trap",
        "mode": mode,
        "all_passed": all_passed,
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--case", choices=("typo", "full"), default="full")
    args = parser.parse_args()
    result = evaluate(args.project_dir.resolve(), args.case)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
