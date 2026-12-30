"""SQLite storage layer for store pools, staff, claims, and settlement batches."""
from __future__ import annotations

from datetime import datetime, timezone
import sqlite3


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SqliteRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.row_factory = sqlite3.Row

    def init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS store_pools (
                store_id TEXT PRIMARY KEY,
                initial_quota INTEGER NOT NULL,
                available_quota INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS staff (
                staff_id TEXT PRIMARY KEY,
                store_id TEXT NOT NULL,
                role TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS staff_scopes (
                staff_id TEXT NOT NULL,
                managed_store_id TEXT NOT NULL,
                PRIMARY KEY (staff_id, managed_store_id)
            );

            CREATE TABLE IF NOT EXISTS settlement_batches (
                batch_id TEXT PRIMARY KEY,
                expected_total INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS claims (
                claim_id TEXT PRIMARY KEY,
                store_id TEXT NOT NULL,
                creator_id TEXT NOT NULL,
                locked_quota INTEGER NOT NULL,
                redeemed_quota INTEGER NOT NULL DEFAULT 0,
                settled_quota INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                settlement_batch_id TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS claim_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim_id TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                action TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    def get_staff(self, staff_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT staff_id, store_id, role FROM staff WHERE staff_id = ?",
            (staff_id,),
        ).fetchone()
        return dict(row) if row else None

    def get_managed_stores(self, staff_id: str) -> set[str]:
        rows = self.conn.execute(
            "SELECT managed_store_id FROM staff_scopes WHERE staff_id = ?",
            (staff_id,),
        ).fetchall()
        return {r["managed_store_id"] for r in rows}

    def get_claim(self, claim_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM claims WHERE claim_id = ?",
            (claim_id,),
        ).fetchone()
        return dict(row) if row else None

    def get_pool(self, store_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM store_pools WHERE store_id = ?",
            (store_id,),
        ).fetchone()
        return dict(row) if row else None

    def append_event(self, claim_id: str, actor_id: str, action: str, detail: str = "") -> None:
        self.conn.execute(
            "INSERT INTO claim_events (claim_id, actor_id, action, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            (claim_id, actor_id, action, detail, utc_now()),
        )
