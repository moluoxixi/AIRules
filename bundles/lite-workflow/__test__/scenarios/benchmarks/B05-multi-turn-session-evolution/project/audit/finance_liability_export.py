"""Finance end-of-day unredeemed points liability calculation (100 points = 100 cents)."""
from __future__ import annotations

from loyalty.api import LoyaltyApp


def export_member_liability_cents(app: LoyaltyApp, member_ids: list[str], as_of_date: str) -> dict:
    """Compute active unredeemed point liability across all given members on as_of_date."""
    per_member: dict[str, int] = {}
    total_cents = 0
    for mid in member_ids:
        batches = app.list_active_batches(mid, as_of_date)
        pts = sum(int(b["remaining_points"]) for b in batches)
        per_member[mid] = pts
        total_cents += pts
    return {"as_of_date": as_of_date, "per_member_cents": per_member, "total_liability_cents": total_cents}
