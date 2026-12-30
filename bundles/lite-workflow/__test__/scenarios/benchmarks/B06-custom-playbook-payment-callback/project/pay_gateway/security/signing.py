"""HMAC-SHA256 webhook signature helper."""
from __future__ import annotations

import hashlib
import hmac


def compute_hmac_signature(
    secret: str,
    event_id: str,
    order_id: str,
    event_type: str,
    amount_cents: int,
) -> str:
    canonical = f"{event_id}|{order_id}|{event_type}|{int(amount_cents)}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
