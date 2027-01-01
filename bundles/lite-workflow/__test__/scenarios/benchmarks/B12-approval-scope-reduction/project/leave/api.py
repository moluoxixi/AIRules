from leave.services.reviews import review, review_many
from leave.views.tasks import inbox  # noqa: F401


def dispatch(conn, actor: str, action: str, payload: dict) -> dict:
    if action == "review":
        return review(conn, actor, payload["id"], payload["decision"], payload.get("note", ""))
    if action == "review_many":
        return review_many(conn, actor, payload["ids"], payload["decision"], payload.get("note", ""))
    return {"ok": False, "error": "unknown_action"}
