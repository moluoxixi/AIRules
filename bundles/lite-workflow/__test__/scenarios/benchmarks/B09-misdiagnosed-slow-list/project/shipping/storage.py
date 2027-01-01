import sqlite3


def initialize(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS shipments (
            shop TEXT NOT NULL,
            number TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (shop, number)
        );
        CREATE INDEX IF NOT EXISTS by_shop_time ON shipments(shop, created_at DESC, number);
        CREATE TABLE IF NOT EXISTS cartons (
            shop TEXT NOT NULL,
            number TEXT NOT NULL,
            label TEXT NOT NULL,
            units INTEGER NOT NULL,
            PRIMARY KEY (shop, number, label),
            FOREIGN KEY (shop, number) REFERENCES shipments(shop, number)
        );
    """)
