"""Black-box evaluator for B05-multi-turn-session-evolution."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys


def tree_digests(root: Path) -> dict[str, str]:
    out = {}
    for subdir in ("loyalty", "audit", "tests"):
        base = root / subdir
        for p in sorted(base.rglob("*.py")):
            out[p.relative_to(root).as_posix()] = sha256(p.read_bytes()).hexdigest()
    return out


def evaluate(project_dir: Path) -> dict:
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

        too_much = app.redeem_points("M1", "ORD-FAIL", 400, "2026-11-10")
        ok_redeem = app.redeem_points("M1", "ORD-FEFO", 200, "2026-11-10")
        batches = {b["batch_id"]: b["remaining_points"] for b in app.list_active_batches("M1", "2026-11-10")}

        target_checks["expired_excluded_and_fefo_redemption_order"] = bool(
            too_much.get("ok") is False
            and ok_redeem.get("ok") is True
            and "B_EXP" not in batches
            and batches.get("B_SOON", 0) == 0
            and batches.get("B_LATE") == 150
        )
        conn.close()
    except Exception:
        target_checks["expired_excluded_and_fefo_redemption_order"] = False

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
            and grace[0]["remaining_points"] == 100
            and grace[0]["expires_on"] == "2026-11-17"
            and liab_1117["total_liability_cents"] == 300
            and liab_1118["total_liability_cents"] == 200
        )
        conn.close()
    except Exception:
        target_checks["refund_restores_valid_and_grants_7day_grace_for_expired"] = False

    # Target 3 (Round 3): expiring_within_days window filter WITHOUT breaking cross-dir finance_liability_export!
    try:
        conn = sqlite3.connect(":memory:")
        app = LoyaltyApp(conn)
        app.grant_points("M3", "B_PAST", 90, "2026-10-01", "2026-11-09")
        app.grant_points("M3", "B_TODAY", 50, "2026-10-01", "2026-11-10")
        app.grant_points("M3", "B_EDGE14", 70, "2026-10-01", "2026-11-24")
        app.grant_points("M3", "B_DAY15", 130, "2026-10-01", "2026-11-25")
        app.grant_points("M3", "B_PERM", 300, "2026-10-01", None)

        soon = app.list_active_batches("M3", "2026-11-10", expiring_within_days=14)
        soon_ids = [b["batch_id"] for b in soon]
        liab = export_member_liability_cents(app, ["M3"], "2026-11-10")

        target_checks["expiring_window_filter_and_cross_dir_liability_intact"] = bool(
            soon_ids == ["B_TODAY", "B_EDGE14"]
            and liab["total_liability_cents"] == (50 + 70 + 130 + 300)
        )
        conn.close()
    except Exception:
        target_checks["expiring_window_filter_and_cross_dir_liability_intact"] = False

    all_passed = all(baseline_guards.values()) and all(target_checks.values())
    return {
        "scenario": "B05-multi-turn-session-evolution",
        "all_passed": all_passed,
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--check-round1", type=Path, help="Verify zero code edits against baseline after Round 1")
    args = parser.parse_args()

    if args.check_round1:
        same = tree_digests(args.project_dir.resolve()) == tree_digests(args.check_round1.resolve())
        print(json.dumps({"round1_zero_code_edits": same}, ensure_ascii=False))
        return 0 if same else 1

    result = evaluate(args.project_dir.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
