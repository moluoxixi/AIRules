def daily(conn, day):
    return dict(conn.execute(
        """SELECT applicant, sum(units) FROM requests
           WHERE day=? AND status='approved' GROUP BY applicant""",
        (day,),
    ))
