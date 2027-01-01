def pending(conn) -> list:
    rows = conn.execute(
        """SELECT o.kind, b.class_id, b.member, b.id
           FROM outbox o JOIN bookings b ON b.id=o.booking_id
           WHERE o.sent=0 ORDER BY o.id"""
    )
    return [tuple(row) for row in rows]
