"""Nightly financial cutoff batching and per-store quota conservation check."""
from __future__ import annotations

import sqlite3

from store_ops.repositories.sqlite_repo import utc_now


def lock_pending_for_cutoff(conn: sqlite3.Connection, batch_id: str) -> dict:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT claim_id, locked_quota FROM claims WHERE status = 'pending' AND settlement_batch_id IS NULL"
    ).fetchall()
    total = sum(int(r["locked_quota"]) for r in rows)
    conn.execute(
        "INSERT INTO settlement_batches (batch_id, expected_total, status, created_at) VALUES (?, ?, 'locked', ?)",
        (batch_id, total, utc_now()),
    )
    for row in rows:
        conn.execute(
            "UPDATE claims SET status = 'settling', settlement_batch_id = ? WHERE claim_id = ?",
            (batch_id, row["claim_id"]),
        )
    conn.commit()
    return {"batch_id": batch_id, "count": len(rows), "expected_total": total}


def complete_settlement_batch(conn: sqlite3.Connection, batch_id: str) -> None:
    conn.row_factory = sqlite3.Row
    reconcile = run_reconciliation(conn)
    if not reconcile["ok"]:
        raise RuntimeError(f"Reconciliation failed before settlement completion: {reconcile['errors']}")
    conn.execute(
        """
        UPDATE claims
        SET status = 'settled', settled_quota = locked_quota, locked_quota = 0
        WHERE settlement_batch_id = ? AND status = 'settling'
        """,
        (batch_id,),
    )
    conn.execute("UPDATE settlement_batches SET status = 'completed' WHERE batch_id = ?", (batch_id,))
    conn.commit()


def run_reconciliation(conn: sqlite3.Connection) -> dict:
    """Verify store pool conservation and locked settlement batch integrity."""
    conn.row_factory = sqlite3.Row
    errors: list[str] = []

    pools = conn.execute("SELECT store_id, initial_quota, available_quota FROM store_pools").fetchall()
    for pool in pools:
        sid = pool["store_id"]
        sums = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN status IN ('pending', 'settling') THEN locked_quota ELSE 0 END), 0) AS active_locked,
                COALESCE(SUM(CASE WHEN status = 'settled' THEN settled_quota ELSE 0 END), 0) AS total_settled,
                COALESCE(SUM(CASE WHEN status = 'withdrawn' THEN locked_quota ELSE 0 END), 0) AS leaked_withdrawn_lock
            FROM claims
            WHERE store_id = ?
            """,
            (sid,),
        ).fetchone()
        if int(sums["leaked_withdrawn_lock"]) != 0:
            errors.append(f"store {sid}: withdrawn claims still hold non-zero locked_quota")
        accounted = int(pool["available_quota"]) + int(sums["active_locked"]) + int(sums["total_settled"])
        if accounted != int(pool["initial_quota"]):
            errors.append(
                f"store {sid}: quota conservation broken (initial={pool['initial_quota']}, accounted={accounted})"
            )

    batches = conn.execute(
        "SELECT batch_id, expected_total, status FROM settlement_batches WHERE status = 'locked'"
    ).fetchall()
    for batch in batches:
        bid = batch["batch_id"]
        actual = conn.execute(
            "SELECT COALESCE(SUM(locked_quota), 0) AS total, COUNT(*) AS cnt FROM claims WHERE settlement_batch_id = ? AND status = 'settling'",
            (bid,),
        ).fetchone()
        total_bound = conn.execute(
            "SELECT COUNT(*) AS cnt FROM claims WHERE settlement_batch_id = ?",
            (bid,),
        ).fetchone()
        if int(actual["cnt"]) != int(total_bound["cnt"]) or int(actual["total"]) != int(batch["expected_total"]):
            errors.append(
                f"batch {bid}: locked batch mutated (expected_total={batch['expected_total']}, actual={actual['total']})"
            )

    return {"ok": not errors, "errors": errors}
