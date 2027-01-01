from leave.services.reviews import assigned


def inbox(conn, actor):
    ids = assigned(conn, actor)
    actions = ["review", "review_many"] if ids else []
    return {"ids": ids, "actions": actions}
