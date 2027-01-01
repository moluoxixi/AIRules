def list_cartons(conn, shop, number):
    rows = conn.execute(
        "SELECT label, units FROM cartons WHERE shop = ? AND number = ? ORDER BY label",
        (shop, number),
    )
    return [dict(row) for row in rows]
