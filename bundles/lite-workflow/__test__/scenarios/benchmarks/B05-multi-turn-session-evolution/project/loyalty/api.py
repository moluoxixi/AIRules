"""Public facade for loyalty operations."""
from __future__ import annotations

import sqlite3

from loyalty.queries.batch_queries import query_active_batches
from loyalty.services.points_service import PointsService
from loyalty.storage.sqlite_store import LoyaltyStore


class LoyaltyApp:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.store = LoyaltyStore(conn)
        self.conn = conn
        self.service = PointsService(conn)

    def grant_points(
        self,
        member_id: str,
        batch_id: str,
        points: int,
        granted_on: str,
        expires_on: str | None = None,
    ) -> dict:
        return self.service.grant_points(member_id, batch_id, points, granted_on, expires_on)

    def redeem_points(self, member_id: str, order_id: str, points: int, as_of_date: str) -> dict:
        return self.service.redeem_points(member_id, order_id, points, as_of_date)

    def refund_redemption(self, order_id: str, as_of_date: str) -> dict:
        return self.service.refund_redemption(order_id, as_of_date)

    def list_active_batches(
        self,
        member_id: str,
        as_of_date: str,
        *,
        expiring_within_days: int | None = None,
    ) -> list[dict]:
        return query_active_batches(
            self.conn,
            member_id,
            as_of_date,
            expiring_within_days=expiring_within_days,
        )
