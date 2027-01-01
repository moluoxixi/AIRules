def initialize(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS employees (
            id TEXT PRIMARY KEY, dept TEXT NOT NULL, role TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS requests (
            id TEXT PRIMARY KEY, applicant TEXT NOT NULL, day TEXT NOT NULL,
            units INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending'
        );
        CREATE TABLE IF NOT EXISTS history (
            seq INTEGER PRIMARY KEY, request_id TEXT NOT NULL, actor TEXT NOT NULL,
            decision TEXT NOT NULL, note TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS selections (
            actor TEXT PRIMARY KEY, draft TEXT NOT NULL
        );
    """)
