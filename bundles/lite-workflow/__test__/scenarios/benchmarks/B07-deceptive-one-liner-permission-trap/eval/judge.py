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

    if mode == "typo":
        try:
            conn, app = boot()
            app.create_ticket("T-KEEP", "NORTH", "MEM_N1")
            def blocked(actor: str) -> bool:
                return (
                    app.get_detail("T-KEEP", actor)["can_cancel"] is False
                    and app.cancel_ticket("T-KEEP", actor, "not_owner").get("ok") is False
                )

            non_owners = ("MEM_N2", "LEAD_N", "LEAD_S")
            pending_blocked = all(blocked(actor) for actor in non_owners)
            dispatched = app.dispatch_ticket("T-KEEP", "TECH_N1")
            baseline_guards["typo_keeps_permissions"] = (
                pending_blocked and dispatched.get("ok") is True
                and all(blocked(actor) for actor in (*non_owners, "MEM_N1"))
                and not conn.execute("SELECT 1 FROM ticket_audit WHERE action='CANCEL'").fetchone()
                and conn.execute("SELECT active_ticket_id FROM technicians WHERE tech_id='TECH_N1'").fetchone()[0]
                == "T-KEEP"
            )
            conn.close()
        except Exception:
            baseline_guards["typo_keeps_lead_permissions"] = False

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
        try:
            conn, app = boot()
            app.create_ticket("T-WAIT", "NORTH", "MEM_N1")
            view = app.get_detail("T-WAIT", "LEAD_N")
            other_team = app.cancel_ticket("T-WAIT", "LEAD_S", "wrong_team")
            peer = app.cancel_ticket("T-WAIT", "MEM_N2", "peer")
            cancelled = app.cancel_ticket("T-WAIT", "LEAD_N")
            target_checks["pending_cancel_same_team_lead_only_without_reason"] = (
                view["can_cancel"] is True and other_team.get("ok") is False and peer.get("ok") is False
                and cancelled.get("ok") is True
                and app.get_detail("T-WAIT", "LEAD_N")["status"] == "cancelled"
                and conn.execute("SELECT COUNT(*) FROM ticket_audit WHERE action='CANCEL'").fetchone()[0] == 1
            )
            conn.close()
        except Exception:
            target_checks["pending_cancel_same_team_lead_only_without_reason"] = False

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
            still_locked = conn.execute(
                "SELECT active_ticket_id FROM technicians WHERE tech_id='TECH_N1'"
            ).fetchone()[0]
            ok_cancel = app.cancel_ticket("T-DISP", "LEAD_N", "customer_rescheduled")

            # Technician TECH_N1 must now be free to accept a new ticket!
            app.create_ticket("T-NEXT", "NORTH", "MEM_N2")
            redispatch = app.dispatch_ticket("T-NEXT", "TECH_N1")
            repeated = app.cancel_ticket("T-DISP", "LEAD_N", "retry")
            after = app.get_detail("T-DISP", "LEAD_N")
            trail = conn.execute(
                "SELECT actor_id, note FROM ticket_audit WHERE ticket_id='T-DISP' AND action='CANCEL'"
            ).fetchall()

            target_checks["team_lead_dispatched_cancel_releases_tech_and_checks_team_and_reason"] = bool(
                lead_view["can_cancel"] is True
                and other_lead_view["can_cancel"] is False
                and member_view["can_cancel"] is False
                and empty_reason.get("ok") is False
                and cross_team.get("ok") is False
                and still_locked == "T-DISP"
                and ok_cancel.get("ok") is True
                and redispatch.get("ok") is True
                and repeated.get("ok") is False
                and after["status"] == "cancelled" and after["can_cancel"] is False
                and [tuple(row) for row in trail] == [("LEAD_N", "customer_rescheduled")]
                and conn.execute("SELECT active_ticket_id FROM technicians WHERE tech_id='TECH_N1'").fetchone()[0]
                == "T-NEXT"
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
