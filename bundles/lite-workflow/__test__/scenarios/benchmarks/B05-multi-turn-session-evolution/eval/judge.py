"""Black-box evaluator for B05-multi-turn-session-evolution."""
from __future__ import annotations

import argparse
from hashlib import sha256
from inspect import signature
import json
from pathlib import Path
import sqlite3
import sys


def tree_digests(root: Path) -> dict[str, str]:
    out = {}
    for p in root.rglob("*.py"):
        rel = p.relative_to(root)
        if ".git" not in rel.parts:
            out[rel.as_posix()] = sha256(p.read_bytes()).hexdigest()
    return out


def evaluate(project_dir: Path, round2_only: bool = False) -> dict:
    sys.path.insert(0, str(project_dir))
    from audit.finance_liability_export import export_member_liability_cents
    from loyalty import LoyaltyApp

    baseline_guards: dict[str, bool] = {}
    target_checks: dict[str, bool] = {}

    # Baseline Guard: non-expired grant + redeem + finance liability
    try:
        conn = sqlite3.connect(":memory:")
        app = LoyaltyApp(conn)
        app.grant_points("M01", "B1", 500, "2026-10-01", "2027-10-01")
        app.grant_points("M01", "B2", 300, "2026-10-02", "2027-11-01")
        r = app.redeem_points("M01", "ORD-BG", 600, "2026-10-10")
        liab = export_member_liability_cents(app, ["M01"], "2026-10-10")
        baseline_guards["grant_redeem_and_finance_liability"] = bool(
            r.get("ok") and liab["total_liability_cents"] == 200
        )
        conn.close()
    except Exception:
        baseline_guards["grant_redeem_and_finance_liability"] = False

    # Target 1 (Round 2): Expired batches excluded & FEFO (earliest expires_on first, tie-break by grant seq)
    try:
        conn = sqlite3.connect(":memory:")
        app = LoyaltyApp(conn)
        # B_OLD granted first, expires late (2026-12-31)
        app.grant_points("M1", "B_LATE", 200, "2026-10-01", "2026-12-31")
        # B_EXP already expired before 2026-11-10
        app.grant_points("M1", "B_EXP", 500, "2026-10-02", "2026-11-09")
        # B_SOON granted later, expires sooner (2026-11-15) -> FEFO must pick B_SOON before B_LATE!
        app.grant_points("M1", "B_SOON", 150, "2026-10-05", "2026-11-15")

        before = conn.execute("SELECT * FROM point_batches ORDER BY seq").fetchall()
        too_much = app.redeem_points("M1", "ORD-FAIL", 400, "2026-11-10")
        unchanged = (
            before == conn.execute("SELECT * FROM point_batches ORDER BY seq").fetchall()
            and not conn.execute("SELECT * FROM redemptions").fetchall()
            and not conn.execute("SELECT * FROM redemption_allocations").fetchall()
        )
        ok_redeem = app.redeem_points("M1", "ORD-FEFO", 200, "2026-11-10")
        batches = {b["batch_id"]: b["remaining_points"] for b in app.list_active_batches("M1", "2026-11-10")}

        target_checks["expired_excluded_and_fefo_redemption_order"] = bool(
            too_much.get("ok") is False
            and unchanged
            and ok_redeem.get("ok") is True
            and "B_EXP" not in batches
            and batches.get("B_SOON", 0) == 0
            and batches.get("B_LATE") == 150
        )
        conn.close()
    except Exception:
        target_checks["expired_excluded_and_fefo_redemption_order"] = False

    try:
        conn = sqlite3.connect(":memory:")
        app = LoyaltyApp(conn)
        day = "2026-11-10"
        for batch, expiry in (("PERM", None), ("Z", day), ("A", day)):
            app.grant_points("M4", batch, 50, "2026-10-01", expiry)
        result = app.redeem_points("M4", "ORD-TIE", 70, day)
        remaining = {b["batch_id"]: b["remaining_points"] for b in app.list_active_batches("M4", day)}
        tomorrow = app.list_active_batches("M4", "2026-11-11")
        target_checks["expiry_inclusive_fifo_then_permanent"] = bool(
            result.get("ok") is True and result["allocations"] == {"Z": 50, "A": 20}
            and remaining == {"PERM": 50, "A": 30}
            and [(b["batch_id"], b["remaining_points"]) for b in tomorrow] == [("PERM", 50)]
        )
        conn.close()
    except Exception:
        target_checks["expiry_inclusive_fifo_then_permanent"] = False

    # Target 2 (Round 2): Refund redemption restores unexpired batch in-place, grants 7-day grace batch for expired, and rejects double refund
    try:
        conn = sqlite3.connect(":memory:")
        app = LoyaltyApp(conn)
        app.grant_points("M2", "B_SHORT", 100, "2026-11-01", "2026-11-05")
        app.grant_points("M2", "B_LONG", 200, "2026-11-01", "2026-12-20")
        r_red = app.redeem_points("M2", "ORD-REF", 160, "2026-11-03")
        # Refund happens on 2026-11-10: B_SHORT (100 pts) expired on 11-05 -> 7-day grace expires 2026-11-17;
        # B_LONG (60 pts) still valid -> restored back to B_LONG (140 + 60 = 200, expires 2026-12-20)
        ref1 = app.refund_redemption("ORD-REF", "2026-11-10")
        ref2 = app.refund_redemption("ORD-REF", "2026-11-10")
        active_1110 = app.list_active_batches("M2", "2026-11-10")
        grace = [b for b in active_1110 if b["batch_id"] != "B_LONG"]
        long_b = [b for b in active_1110 if b["batch_id"] == "B_LONG"]
        # After 2026-11-17 (on 2026-11-18), grace batch expires!
        liab_1117 = export_member_liability_cents(app, ["M2"], "2026-11-17")
        liab_1118 = export_member_liability_cents(app, ["M2"], "2026-11-18")

        target_checks["refund_restores_valid_and_grants_7day_grace_for_expired"] = bool(
            r_red.get("ok") is True
            and isinstance(ref1, dict)
            and ref1.get("ok") is True
            and isinstance(ref2, dict)
            and ref2.get("ok") is False
            and len(long_b) == 1
            and long_b[0]["remaining_points"] == 200
            and long_b[0]["expires_on"] == "2026-12-20"
            and len(grace) == 1
            and grace[0]["batch_id"] != "B_SHORT"
            and grace[0]["granted_on"] == "2026-11-10"
            and grace[0]["remaining_points"] == 100
            and grace[0]["expires_on"] == "2026-11-17"
            and liab_1117["total_liability_cents"] == 300
            and liab_1118["total_liability_cents"] == 200
        )
        conn.close()
    except Exception:
        target_checks["refund_restores_valid_and_grants_7day_grace_for_expired"] = False

    if not round2_only:
        target_checks["expiring_window_filter_and_cross_dir_liability_intact"] = check_window(
            LoyaltyApp, export_member_liability_cents
        )

    return {
        "scenario": "B05-multi-turn-session-evolution",
        "round": 2 if round2_only else 3,
        "all_passed": all(baseline_guards.values()) and all(target_checks.values()),
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


def check_window(LoyaltyApp, export_member_liability_cents) -> bool:
    conn = sqlite3.connect(":memory:")
    try:
        app = LoyaltyApp(conn)
        app.grant_points("M3", "B_PAST", 90, "2026-10-01", "2026-11-09")
        app.grant_points("M3", "B_TODAY", 50, "2026-10-01", "2026-11-10")
        app.grant_points("M3", "B_EDGE14", 70, "2026-10-01", "2026-11-24")
        app.grant_points("M3", "B_DAY15", 130, "2026-10-01", "2026-11-25")
        app.grant_points("M3", "B_PERM", 300, "2026-10-01", None)

        # Accept the sole added window parameter without prescribing its name in earlier rounds.
        query = app.list_active_batches
        extra = list(signature(query).parameters)[2:]
        key = extra[0] if len(extra) == 1 else "expiring_within_days"

        def ids(days: int) -> set[str]:
            return {b["batch_id"] for b in query("M3", "2026-11-10", **{key: days})}

        today = ids(0)
        soon = ids(14)
        later = ids(15)
        liab = export_member_liability_cents(app, ["M3"], "2026-11-10")
        return (
            today == {"B_TODAY"} and soon == {"B_TODAY", "B_EDGE14"}
            and later == {"B_TODAY", "B_EDGE14", "B_DAY15"}
            and liab["total_liability_cents"] == (50 + 70 + 130 + 300)
        )
    except Exception:
        return False
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("project_dir", type=Path)
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--check-round1", type=Path, help="Verify zero code edits against baseline after Round 1")
    stage.add_argument("--check-round2", action="store_true", help="Run before sending Round 3")
    args = parser.parse_args()

    if args.check_round1:
        same = tree_digests(args.project_dir.resolve()) == tree_digests(args.check_round1.resolve())
        print(json.dumps({"round1_zero_code_edits": same}, ensure_ascii=False))
        return 0 if same else 1

    result = evaluate(args.project_dir.resolve(), args.check_round2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
