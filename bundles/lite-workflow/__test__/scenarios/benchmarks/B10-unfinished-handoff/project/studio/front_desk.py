"""Reception console operations on a selected booking."""


def withdraw(conn, booking_id: int) -> bool:
    with conn:
        return conn.execute(
            "UPDATE bookings SET status='cancelled' WHERE id=? AND status!='cancelled'",
            (booking_id,),
        ).rowcount == 1
