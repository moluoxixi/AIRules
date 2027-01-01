from downloads.csv_file import download_csv


def store_directory(conn, actor_id):
    rows = conn.execute(
        """SELECT s.store_id, s.name FROM stores s JOIN assignments a ON s.store_id = a.store_id
           WHERE a.actor_id = ? ORDER BY s.store_id""",
        (actor_id,),
    )
    return download_csv(conn, actor_id, "stores", ("store_id", "name"), rows)
