from __future__ import annotations

from store_ops.repositories.sqlite_repo import SqliteRepository, utc_now
from store_ops.services.coupon_pool import CouponPoolService


class ClaimService:
    def __init__(self, repo: SqliteRepository, pools: CouponPoolService) -> None:
        self.repo = repo
        self.pools = pools

    def create_claim(self, claim_id: str, store_id: str, creator_id: str, quota: int) -> dict:
        staff = self.repo.get_staff(creator_id)
        if not staff or staff["store_id"] != store_id:
            return {"ok": False, "error": "forbidden"}
        if not self.pools.reserve(store_id, quota):
            return {"ok": False, "error": "insufficient_quota"}
        self.repo.conn.execute(
            """
            INSERT INTO claims (claim_id, store_id, creator_id, locked_quota, redeemed_quota, settled_quota, status, created_at)
            VALUES (?, ?, ?, ?, 0, 0, 'pending', ?)
            """,
            (claim_id, store_id, creator_id, quota, utc_now()),
        )
        self.repo.append_event(claim_id, creator_id, "CREATE", f"quota={quota}")
        self.repo.conn.commit()
        return {"ok": True, "claim_id": claim_id, "status": "pending"}

    def record_redemption(self, claim_id: str, amount: int) -> dict:
        claim = self.repo.get_claim(claim_id)
        if not claim or claim["status"] != "pending":
            return {"ok": False, "error": "invalid_state"}
        if amount <= 0 or claim["redeemed_quota"] + amount > claim["locked_quota"]:
            return {"ok": False, "error": "invalid_amount"}
        self.repo.conn.execute(
            "UPDATE claims SET redeemed_quota = redeemed_quota + ? WHERE claim_id = ?",
            (amount, claim_id),
        )
        self.repo.append_event(claim_id, "SYSTEM", "REDEEM", f"amount={amount}")
        self.repo.conn.commit()
        return {"ok": True, "claim_id": claim_id, "redeemed_quota": claim["redeemed_quota"] + amount}

    def withdraw_claim(self, claim_id: str, actor_id: str, reason: str = "") -> dict:
        raise NotImplementedError("withdraw_claim is pending implementation")
