import csv
from io import StringIO


def download_csv(conn, actor_id, category, columns, rows):
    staff = conn.execute("SELECT can_download FROM staff WHERE actor_id = ?", (actor_id,)).fetchone()
    if not staff or not staff["can_download"]:
        raise PermissionError("downloads unavailable")

    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(columns)
    count = 0
    for row in rows:
        writer.writerow([row[column] for column in columns])
        count += 1
    content = output.getvalue().encode("utf-8-sig")
    with conn:
        conn.execute(
            "INSERT INTO download_log (actor_id, category, row_count) VALUES (?, ?, ?)",
            (actor_id, category, count),
        )
    return content
