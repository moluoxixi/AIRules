"""Baseline points grant and FIFO non-expiring redemption service."""
from __future__ import annotations

import sqlite3


class PointsService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def grant_points(
        self,
        member_id: str,
        batch_id: str,
        points: int,
        granted_on: str,
        expires_on: str | None = None,
    ) -> dict:
        if points <= 0:
            raise ValueError("points must be positive")
        self.conn.execute(
            """
            INSERT INTO point_batches (batch_id, member_id, initial_points, remaining_points, granted_on, expires_on)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (batch_id, member_id, points, points, granted_on, expires_on),
        )
        self.conn.commit()
        return {"ok": True, "batch_id": batch_id, "remaining_points": points}

    def redeem_points(self, member_id: str, order_id: str, points: int, as_of_date: str) -> dict:
        if points <= 0:
            raise ValueError("points must be positive")
        rows = self.conn.execute(
            "SELECT batch_id, remaining_points FROM point_batches WHERE member_id = ? AND remaining_points > 0 ORDER BY seq ASC",
            (member_id,),
        ).fetchall()
        available = sum(int(r["remaining_points"]) for r in rows)
        if available < points:
            return {"ok": False, "error": "insufficient_points"}

        needed = points
        allocations: list[tuple[str, int]] = []
        for row in rows:
            if needed == 0:
                break
            take = min(int(row["remaining_points"]), needed)
            self.conn.execute(
                "UPDATE point_batches SET remaining_points = remaining_points - ? WHERE batch_id = ?",
                (take, row["batch_id"]),
            )
            allocations.append((row["batch_id"], take))
            needed -= take

        self.conn.execute(
            "INSERT INTO redemptions (order_id, member_id, total_points, redeemed_on, refunded) VALUES (?, ?, ?, ?, 0)",
            (order_id, member_id, points, as_of_date),
        )
        self.conn.executemany(
            "INSERT INTO redemption_allocations (order_id, batch_id, points) VALUES (?, ?, ?)",
            [(order_id, bid, pts) for bid, pts in allocations],
        )
        self.conn.commit()
        return {"ok": True, "order_id": order_id, "allocations": dict(allocations)}

    def refund_redemption(self, order_id: str, as_of_date: str) -> dict:
        raise NotImplementedError("refund_redemption is pending implementation")
