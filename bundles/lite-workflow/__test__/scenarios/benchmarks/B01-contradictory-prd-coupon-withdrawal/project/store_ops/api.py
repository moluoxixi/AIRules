"""Public entry point for store subsidy claim operations."""
from __future__ import annotations

import sqlite3

from store_ops.repositories.sqlite_repo import SqliteRepository
from store_ops.services.claim_service import ClaimService
from store_ops.services.coupon_pool import CouponPoolService


class StoreOpsApp:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.repo = SqliteRepository(conn)
        self.repo.init_schema()
        self.pools = CouponPoolService(self.repo)
        self.claims = ClaimService(self.repo, self.pools)

    def create_claim(self, claim_id: str, store_id: str, creator_id: str, quota: int) -> dict:
        return self.claims.create_claim(claim_id, store_id, creator_id, quota)

    def record_redemption(self, claim_id: str, amount: int) -> dict:
        return self.claims.record_redemption(claim_id, amount)

    def withdraw_claim(self, claim_id: str, actor_id: str, reason: str = "") -> dict:
        """Withdraw an eligible subsidy claim.

        Returns:
            {"ok": True, "claim_id": claim_id, "status": "withdrawn", "restored_quota": int}
            or {"ok": False, "error": str} when rejected by permission or business state rules.
        """
        return self.claims.withdraw_claim(claim_id, actor_id, reason)
