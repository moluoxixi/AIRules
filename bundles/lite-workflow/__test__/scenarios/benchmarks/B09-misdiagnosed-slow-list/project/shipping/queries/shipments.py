def shipment_page(conn, shop, page, page_size):
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("invalid page or page size")
    total = conn.execute("SELECT COUNT(*) FROM shipments WHERE shop = ?", (shop,)).fetchone()[0]
    rows = conn.execute(
        """SELECT number, created_at FROM shipments WHERE shop = ?
           ORDER BY created_at DESC, number ASC LIMIT ? OFFSET ?""",
        (shop, page_size, (page - 1) * page_size),
    ).fetchall()
    return total, rows
