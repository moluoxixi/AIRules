from __future__ import annotations

from store_ops.repositories.sqlite_repo import SqliteRepository


class CouponPoolService:
    def __init__(self, repo: SqliteRepository) -> None:
        self.repo = repo

    def reserve(self, store_id: str, quota: int) -> bool:
        pool = self.repo.get_pool(store_id)
        if not pool or quota <= 0 or pool["available_quota"] < quota:
            return False
        self.repo.conn.execute(
            "UPDATE store_pools SET available_quota = available_quota - ? WHERE store_id = ?",
            (quota, store_id),
        )
        return True

    def release(self, store_id: str, quota: int) -> None:
        if quota < 0:
            raise ValueError("quota must be non-negative")
        pool = self.repo.get_pool(store_id)
        if not pool:
            raise ValueError(f"unknown store pool: {store_id}")
        self.repo.conn.execute(
            "UPDATE store_pools SET available_quota = available_quota + ? WHERE store_id = ?",
            (quota, store_id),
        )
