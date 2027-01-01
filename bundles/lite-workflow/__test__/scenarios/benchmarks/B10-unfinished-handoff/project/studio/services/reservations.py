def enroll(conn, class_id, member, gold):
    with conn:
        capacity, = conn.execute("SELECT capacity FROM classes WHERE class_id=?", (class_id,)).fetchone()
        taken, = conn.execute(
            "SELECT count(*) FROM bookings WHERE class_id=? AND status='booked'", (class_id,)
        ).fetchone()
        status = "booked" if taken < capacity else "waiting"
        return conn.execute(
            "INSERT INTO bookings(class_id, member, gold, status) VALUES (?, ?, ?, ?)",
            (class_id, member, gold, status),
        ).lastrowid


def cancel(conn, booking_id, member):
    with conn:
        row = conn.execute(
            "SELECT class_id, status FROM bookings WHERE id=? AND member=? AND status!='cancelled'",
            (booking_id, member),
        ).fetchone()
        if not row:
            return False
        conn.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (booking_id,))
        if row[1] == "booked":
            conn.execute(
                """UPDATE bookings SET status='booked' WHERE id=(
                       SELECT id FROM bookings WHERE class_id=? AND status='waiting'
                       ORDER BY gold DESC, id LIMIT 1
                   )""",
                (row[0],),
            )
        return True
