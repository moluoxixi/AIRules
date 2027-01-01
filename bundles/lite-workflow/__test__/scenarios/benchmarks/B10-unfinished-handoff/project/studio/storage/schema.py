import sqlite3


def initialize(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS classes (
            class_id TEXT PRIMARY KEY, capacity INTEGER NOT NULL CHECK (capacity > 0)
        );
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY, class_id TEXT NOT NULL, member TEXT NOT NULL,
            gold INTEGER NOT NULL, status TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS active_member
            ON bookings(class_id, member) WHERE status != 'cancelled';
        CREATE TABLE IF NOT EXISTS outbox (
            id INTEGER PRIMARY KEY, booking_id INTEGER NOT NULL,
            kind TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0
        );
    """)
