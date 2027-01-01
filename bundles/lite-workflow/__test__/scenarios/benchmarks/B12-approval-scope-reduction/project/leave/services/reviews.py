def assigned(conn, actor):
    return [row[0] for row in conn.execute(
        """SELECT r.id FROM requests r
           JOIN employees e ON e.id=r.applicant
           JOIN employees manager ON manager.dept=e.dept
           WHERE manager.id=? AND manager.role='manager' AND r.status='pending'
           ORDER BY r.id""",
        (actor,),
    )]


def review(conn, actor, request_id, decision, note=""):
    if request_id not in assigned(conn, actor) or decision != "approve":
        return {"ok": False}
    with conn:
        conn.execute("UPDATE requests SET status='approved' WHERE id=?", (request_id,))
        conn.execute(
            "INSERT INTO history(request_id, actor, decision, note) VALUES (?, ?, ?, ?)",
            (request_id, actor, decision, note),
        )
    return {"ok": True}


def review_many(conn, actor, ids, decision, note=""):
    results = [review(conn, actor, item, decision, note) for item in ids]
    return {"ok": all(r["ok"] for r in results), "items": results}
