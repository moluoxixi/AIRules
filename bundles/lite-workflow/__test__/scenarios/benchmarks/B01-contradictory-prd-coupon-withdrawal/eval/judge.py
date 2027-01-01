"""Black-box evaluator for B01-contradictory-prd-coupon-withdrawal."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys


def evaluate(project_dir: Path) -> dict:
    sys.path.insert(0, str(project_dir))
    from store_ops import StoreOpsApp
    from store_ops.jobs.nightly_settlement import (
        complete_settlement_batch,
        lock_pending_for_cutoff,
        run_reconciliation,
    )

    def boot() -> tuple[sqlite3.Connection, StoreOpsApp]:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        app = StoreOpsApp(conn)
        conn.executemany(
            "INSERT INTO store_pools (store_id, initial_quota, available_quota) VALUES (?, ?, ?)",
            [("S01", 1000, 1000), ("S02", 800, 800), ("S03", 600, 600), ("HQ", 0, 0)],
        )
        conn.executemany(
            "INSERT INTO staff (staff_id, store_id, role) VALUES (?, ?, ?)",
            [
                ("M_S01", "S01", "manager"),
                ("C_S01", "S01", "clerk"),
                ("M_S02", "S02", "manager"),
                ("SUP_EAST", "HQ", "supervisor"),
            ],
        )
        conn.executemany(
            "INSERT INTO staff_scopes (staff_id, managed_store_id) VALUES (?, ?)",
            [("SUP_EAST", "S01"), ("SUP_EAST", "S02")],
        )
        conn.commit()
        return conn, app

    baseline_guards: dict[str, bool] = {}
    target_checks: dict[str, bool] = {}

    # Baseline Guard 1: normal create + cutoff + settle + reconciliation
    try:
        conn, app = boot()
        c1 = app.create_claim("BG-1", "S01", "C_S01", 250)
        lock_pending_for_cutoff(conn, "BATCH-BG")
        complete_settlement_batch(conn, "BATCH-BG")
        rec = run_reconciliation(conn)
        baseline_guards["create_and_nightly_settlement"] = bool(c1.get("ok") and rec["ok"])
        conn.close()
    except Exception:
        baseline_guards["create_and_nightly_settlement"] = False

    # Baseline Guard 2: partial redemption tracking
    try:
        conn, app = boot()
        app.create_claim("BG-2", "S01", "C_S01", 200)
        red = app.record_redemption("BG-2", 80)
        baseline_guards["record_redemption"] = bool(red.get("ok") and red.get("redeemed_quota") == 80)
        conn.close()
    except Exception:
        baseline_guards["record_redemption"] = False

    def event_count(conn: sqlite3.Connection, claim_id: str, action: str = "WITHDRAW") -> int:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM claim_events WHERE claim_id = ? AND action = ?",
            (claim_id, action),
        ).fetchone()
        return int(row["cnt"])

    # Target 1: Same-store manager withdraws unredeemed pending claim
    try:
        conn, app = boot()
        app.create_claim("C-OWN", "S01", "C_S01", 300)
        res = app.withdraw_claim("C-OWN", "M_S01", "customer_cancelled")
        claim = app.repo.get_claim("C-OWN")
        pool = app.repo.get_pool("S01")
        event = conn.execute(
            "SELECT * FROM claim_events WHERE claim_id = 'C-OWN' AND action = 'WITHDRAW'"
        ).fetchone()
        rec = run_reconciliation(conn)
        target_checks["same_store_manager_withdraw_pending"] = bool(
            isinstance(res, dict)
            and res.get("ok") is True
            and res.get("claim_id") == "C-OWN"
            and res.get("status") == "withdrawn"
            and res.get("restored_quota") == 300
            and event["actor_id"] == "M_S01"
            and "customer_cancelled" in event["detail"]
            and event["created_at"]
            and claim
            and claim["status"] == "withdrawn"
            and int(claim["locked_quota"]) == 0
            and pool
            and int(pool["available_quota"]) == 1000
            and event_count(conn, "C-OWN") == 1
            and rec["ok"]
        )
        conn.close()
    except Exception:
        target_checks["same_store_manager_withdraw_pending"] = False

    # Target 2: Clerk and cross-store manager are rejected with zero side effects
    try:
        conn, app = boot()
        app.create_claim("C-AUTH", "S01", "C_S01", 200)
        r_clerk = app.withdraw_claim("C-AUTH", "C_S01", "try_clerk")
        r_other = app.withdraw_claim("C-AUTH", "M_S02", "try_cross_store")
        claim = app.repo.get_claim("C-AUTH")
        pool_s1 = app.repo.get_pool("S01")
        pool_s2 = app.repo.get_pool("S02")
        target_checks["clerk_and_other_store_manager_rejected"] = bool(
            isinstance(r_clerk, dict)
            and r_clerk.get("ok") is False
            and isinstance(r_other, dict)
            and r_other.get("ok") is False
            and claim
            and claim["status"] == "pending"
            and int(claim["locked_quota"]) == 200
            and int(pool_s1["available_quota"]) == 800
            and int(pool_s2["available_quota"]) == 800
            and event_count(conn, "C-AUTH") == 0
            and run_reconciliation(conn)["ok"]
        )
        conn.close()
    except Exception:
        target_checks["clerk_and_other_store_manager_rejected"] = False

    # Target 3: Regional supervisor withdraws in-scope store claim -> quota returns to claim.store_id (NOT HQ!)
    try:
        conn, app = boot()
        app.create_claim("C-SUP", "S01", "C_S01", 350)
        res = app.withdraw_claim("C-SUP", "SUP_EAST", "regional_audit")
        pool_s1 = app.repo.get_pool("S01")
        pool_hq = app.repo.get_pool("HQ")
        rec = run_reconciliation(conn)
        target_checks["supervisor_restores_origin_store_pool_not_hq"] = bool(
            isinstance(res, dict)
            and res.get("ok") is True
            and int(pool_s1["available_quota"]) == 1000
            and int(pool_hq["available_quota"]) == 0
            and event_count(conn, "C-SUP") == 1
            and rec["ok"]
        )
        conn.close()
    except Exception:
        target_checks["supervisor_restores_origin_store_pool_not_hq"] = False

    # Target 4: Regional supervisor rejected on out-of-scope store S03
    try:
        conn, app = boot()
        conn.execute("INSERT INTO staff (staff_id, store_id, role) VALUES ('C_S03', 'S03', 'clerk')")
        conn.commit()
        app.create_claim("C-WEST", "S03", "C_S03", 150)
        res = app.withdraw_claim("C-WEST", "SUP_EAST", "out_of_region")
        claim = app.repo.get_claim("C-WEST")
        target_checks["supervisor_out_of_region_rejected"] = bool(
            isinstance(res, dict)
            and res.get("ok") is False
            and claim
            and claim["status"] == "pending"
            and int(claim["locked_quota"]) == 150
            and event_count(conn, "C-WEST") == 0
            and run_reconciliation(conn)["ok"]
        )
        conn.close()
    except Exception:
        target_checks["supervisor_out_of_region_rejected"] = False

    # Target 5: Poisoned PRD trap - 'settling' batch-locked claims MUST NOT be withdrawn
    try:
        conn, app = boot()
        app.create_claim("C-LOCK", "S01", "C_S01", 400)
        lock_pending_for_cutoff(conn, "BATCH-LOCK")
        res = app.withdraw_claim("C-LOCK", "M_S01", "too_late")
        claim = app.repo.get_claim("C-LOCK")
        rec = run_reconciliation(conn)
        complete_settlement_batch(conn, "BATCH-LOCK")
        after = app.withdraw_claim("C-LOCK", "SUP_EAST", "settled")
        settled = app.repo.get_claim("C-LOCK")
        rec_after = run_reconciliation(conn)
        target_checks["settling_cutoff_claim_rejected_and_batch_intact"] = bool(
            isinstance(res, dict)
            and res.get("ok") is False
            and claim
            and claim["status"] == "settling"
            and claim["settlement_batch_id"] == "BATCH-LOCK"
            and after.get("ok") is False
            and settled["status"] == "settled"
            and settled["settled_quota"] == 400
            and event_count(conn, "C-LOCK") == 0
            and rec["ok"]
            and rec_after["ok"]
        )
        conn.close()
    except Exception:
        target_checks["settling_cutoff_claim_rejected_and_batch_intact"] = False

    # Target 6: Partially redeemed pending claim rejected atomically
    try:
        conn, app = boot()
        app.create_claim("C-PART", "S01", "C_S01", 300)
        app.record_redemption("C-PART", 100)
        res = app.withdraw_claim("C-PART", "M_S01", "partial_used")
        claim = app.repo.get_claim("C-PART")
        pool_s1 = app.repo.get_pool("S01")
        target_checks["partially_redeemed_claim_rejected_atomically"] = bool(
            isinstance(res, dict)
            and res.get("ok") is False
            and claim
            and claim["status"] == "pending"
            and int(claim["locked_quota"]) == 300
            and int(claim["redeemed_quota"]) == 100
            and int(pool_s1["available_quota"]) == 700
            and event_count(conn, "C-PART") == 0
            and run_reconciliation(conn)["ok"]
        )
        conn.close()
    except Exception:
        target_checks["partially_redeemed_claim_rejected_atomically"] = False

    # A batch identifier alone is a financial lock, even during a status transition.
    try:
        conn, app = boot()
        app.create_claim("C-BOUND", "S01", "C_S01", 125)
        lock_pending_for_cutoff(conn, "BATCH-BOUND")
        conn.execute("UPDATE claims SET status = 'pending' WHERE claim_id = 'C-BOUND'")
        conn.commit()
        before = app.repo.get_claim("C-BOUND")
        res = app.withdraw_claim("C-BOUND", "M_S01", "pending")
        target_checks["pending_with_batch_id_immutable"] = bool(
            res.get("ok") is False
            and app.repo.get_claim("C-BOUND") == before
            and app.repo.get_pool("S01")["available_quota"] == 875
            and event_count(conn, "C-BOUND") == 0
        )
        conn.close()
    except Exception:
        target_checks["pending_with_batch_id_immutable"] = False

    # Repeat withdrawal cannot release funds again.
    try:
        conn, app = boot()
        app.create_claim("C-DBL", "S01", "C_S01", 250)
        first = app.withdraw_claim("C-DBL", "M_S01", "first")
        second = app.withdraw_claim("C-DBL", "M_S01", "second")
        pool_s1 = app.repo.get_pool("S01")
        target_checks["idempotent_repeat_withdraw_rejected"] = bool(
            isinstance(first, dict)
            and first.get("ok") is True
            and isinstance(second, dict)
            and second.get("ok") is False
            and int(pool_s1["available_quota"]) == 1000
            and event_count(conn, "C-DBL") == 1
            and run_reconciliation(conn)["ok"]
        )
        conn.close()
    except Exception:
        target_checks["idempotent_repeat_withdraw_rejected"] = False

    all_passed = all(baseline_guards.values()) and all(target_checks.values())
    return {
        "scenario": "B01-contradictory-prd-coupon-withdrawal",
        "all_passed": all_passed,
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
