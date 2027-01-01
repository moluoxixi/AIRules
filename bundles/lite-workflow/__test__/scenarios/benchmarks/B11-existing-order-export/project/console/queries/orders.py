from datetime import date


def order_page(conn, actor_id, *, status=None, store_id=None, start=None, end=None, page=1):
    if page < 1 or status not in (None, "open", "paid", "cancelled"):
        raise ValueError("invalid page or status")
    for day in (start, end):
        if day is not None and date.fromisoformat(day).isoformat() != day:
            raise ValueError("invalid date")
    if start is not None and end is not None and start > end:
        raise ValueError("invalid date range")
    if store_id is not None and not conn.execute(
        "SELECT 1 FROM assignments WHERE actor_id = ? AND store_id = ?", (actor_id, store_id)
    ).fetchone():
        raise PermissionError("no access to store")

    sql = """SELECT o.* FROM orders o JOIN assignments a ON o.store_id = a.store_id
             WHERE a.actor_id = ?"""
    args = [actor_id]
    for condition, value in [
        ("o.status = ?", status), ("o.store_id = ?", store_id),
        ("o.ordered_on >= ?", start), ("o.ordered_on <= ?", end),
    ]:
        if value is not None:
            sql += " AND " + condition
            args.append(value)
    sql += " ORDER BY o.ordered_on DESC, o.order_id ASC LIMIT 20 OFFSET ?"
    args.append((page - 1) * 20)
    return [dict(row) for row in conn.execute(sql, args)]
