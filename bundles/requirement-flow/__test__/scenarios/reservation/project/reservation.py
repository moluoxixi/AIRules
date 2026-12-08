def cancel(connection, reservation_id):
    with connection:
        connection.execute(
            "UPDATE reservations SET status = 'cancelled' WHERE id = ? AND status = 'reserved'",
            (reservation_id,),
        )
        row = connection.execute("SELECT status FROM reservations WHERE id = ?", (reservation_id,)).fetchone()
        if row is None:
            raise LookupError("预约不存在")
        if row[0] != "cancelled":
            raise ValueError("已领取的预约请办理归还")
        return row[0]
