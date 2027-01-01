import sqlite3


def initialize(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS staff (actor_id TEXT PRIMARY KEY, can_download INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS stores (store_id TEXT PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS assignments (
            actor_id TEXT NOT NULL, store_id TEXT NOT NULL,
            PRIMARY KEY (actor_id, store_id)
        );
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            store_id TEXT NOT NULL,
            ordered_on TEXT NOT NULL,
            status TEXT NOT NULL,
            amount_cents INTEGER NOT NULL,
            buyer_phone TEXT NOT NULL,
            margin_cents INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS download_log (
            id INTEGER PRIMARY KEY,
            actor_id TEXT NOT NULL,
            category TEXT NOT NULL,
            row_count INTEGER NOT NULL,
            downloaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
    """)
