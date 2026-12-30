"""SQLite schema for member point batches and order redemptions."""
from __future__ import annotations

import sqlite3


class LoyaltyStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.row_factory = sqlite3.Row
        self.init_schema()

    def init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS point_batches (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT UNIQUE NOT NULL,
                member_id TEXT NOT NULL,
                initial_points INTEGER NOT NULL,
                remaining_points INTEGER NOT NULL,
                granted_on TEXT NOT NULL,
                expires_on TEXT
            );

            CREATE TABLE IF NOT EXISTS redemptions (
                order_id TEXT PRIMARY KEY,
                member_id TEXT NOT NULL,
                total_points INTEGER NOT NULL,
                redeemed_on TEXT NOT NULL,
                refunded INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS redemption_allocations (
                order_id TEXT NOT NULL,
                batch_id TEXT NOT NULL,
                points INTEGER NOT NULL,
                PRIMARY KEY (order_id, batch_id)
            );
            """
        )
        self.conn.commit()
