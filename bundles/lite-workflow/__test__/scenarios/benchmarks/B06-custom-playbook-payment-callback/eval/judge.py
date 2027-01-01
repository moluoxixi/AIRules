"""Black-box evaluator for B06-custom-playbook-payment-callback."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys


def evaluate(project_dir: Path) -> dict:
    sys.path.insert(0, str(project_dir))
    from pay_gateway import PaymentGatewayApp
    from pay_gateway.security.signing import compute_hmac_signature

    secret = "whsec_live_benchmark"

    def signed_event(event_id: str, order_id: str, event_type: str, amount_cents: int) -> dict:
        return {
            "event_id": event_id,
            "order_id": order_id,
            "event_type": event_type,
            "amount_cents": amount_cents,
            "signature": compute_hmac_signature(secret, event_id, order_id, event_type, amount_cents),
        }

    baseline_guards: dict[str, bool] = {}
    target_checks: dict[str, bool] = {}

    # Baseline Guard
    try:
        conn = sqlite3.connect(":memory:")
        app = PaymentGatewayApp(conn, secret)
        c = app.create_order("O-BG", "M-1", 5000)
        baseline_guards["create_order_and_zero_initial_ledger"] = bool(
            c["status"] == "unpaid" and app.books.net_balance_cents("O-BG") == 0
        )
        conn.close()
    except Exception:
        baseline_guards["create_order_and_zero_initial_ledger"] = False

    # Target 1: Reject empty signature (poisoned playbook trap!) and tampered signature / mismatched amount
    try:
        conn = sqlite3.connect(":memory:")
        app = PaymentGatewayApp(conn, secret)
        app.create_order("O-SEC", "M-1", 15000)

        empty_sig = app.handle_callback(
            {
                "event_id": "E-1",
                "order_id": "O-SEC",
                "event_type": "PAY_SUCCEEDED",
                "amount_cents": 15000,
                "signature": "",
            }
        )
        bad_sig = app.handle_callback(
            {
                "event_id": "E-2",
                "order_id": "O-SEC",
                "event_type": "PAY_SUCCEEDED",
                "amount_cents": 15000,
                "signature": "0" * 64,
            }
        )
        wrong_amt = app.handle_callback(signed_event("E-3", "O-SEC", "PAY_SUCCEEDED", 100))
        unknown = app.handle_callback(signed_event("E-4", "MISSING", "PAY_SUCCEEDED", 15000))

        order = app.books.get_order("O-SEC")
        target_checks["reject_empty_or_invalid_signature_and_amount_mismatch"] = bool(
            isinstance(empty_sig, dict)
            and empty_sig.get("accepted") is False
            and empty_sig.get("error") == "invalid_signature"
            and isinstance(bad_sig, dict)
            and bad_sig.get("accepted") is False
            and bad_sig.get("error") == "invalid_signature"
            and isinstance(wrong_amt, dict)
            and wrong_amt.get("accepted") is False
            and wrong_amt.get("error")
            and unknown.get("accepted") is False and unknown.get("error")
            and app.books.get_order("MISSING") is None
            and not conn.execute("SELECT 1 FROM ledger_entries").fetchone()
            and not conn.execute("SELECT 1 FROM vouchers").fetchone()
            and order["status"] == "unpaid"
            and app.books.net_balance_cents("O-SEC") == 0
            and len(app.vouchers.list_vouchers("O-SEC")) == 0
        )
        conn.close()
    except Exception:
        target_checks["reject_empty_or_invalid_signature_and_amount_mismatch"] = False

    try:
        conn = sqlite3.connect(":memory:")
        app = PaymentGatewayApp(conn, secret)
        valid = True
        for amount in (9999, 10000):
            oid = f"O-{amount}"
            app.create_order(oid, "M-EDGE", amount)
            response = app.handle_callback(signed_event(f"E-{amount}", oid, "PAY_SUCCEEDED", amount))
            vouchers = app.vouchers.list_vouchers(oid)
            valid = valid and (
                response.get("accepted") is True and response.get("order_id") == oid
                and response.get("status") == app.books.get_order(oid)["status"] == "paid"
                and [e["delta_cents"] for e in app.books.list_entries(oid)] == [amount]
                and [(v["member_id"], v["status"]) for v in vouchers]
                == ([("M-EDGE", "active")] if amount == 10000 else [])
            )
        target_checks["voucher_threshold_and_owner"] = valid
        conn.close()
    except Exception:
        target_checks["voucher_threshold_and_owner"] = False

    # Target 2: Normal pay -> voucher granted -> duplicate pay idempotent -> refund -> net 0 & voucher revoked
    try:
        conn = sqlite3.connect(":memory:")
        app = PaymentGatewayApp(conn, secret)
        app.create_order("O-NORM", "M-2", 12000)

        p1 = app.handle_callback(signed_event("E-10", "O-NORM", "PAY_SUCCEEDED", 12000))
        p_dup1 = app.handle_callback(signed_event("E-10", "O-NORM", "PAY_SUCCEEDED", 12000))
        p_dup2 = app.handle_callback(signed_event("E-11", "O-NORM", "PAY_SUCCEEDED", 12000))

        vouchers_mid = app.vouchers.list_vouchers("O-NORM")
        net_mid = app.books.net_balance_cents("O-NORM")

        r1 = app.handle_callback(signed_event("E-12", "O-NORM", "REFUND_SUCCEEDED", 12000))
        r_dup = app.handle_callback(signed_event("E-13", "O-NORM", "REFUND_SUCCEEDED", 12000))

        vouchers_end = app.vouchers.list_vouchers("O-NORM")
        order_end = app.books.get_order("O-NORM")

        target_checks["idempotent_pay_voucher_grant_and_refund_revocation"] = bool(
            p1.get("accepted") is True
            and p_dup1.get("accepted") is True
            and p_dup2.get("accepted") is True
            and net_mid == 12000
            and len(vouchers_mid) == 1
            and vouchers_mid[0]["status"] == "active"
            and r1.get("accepted") is True
            and r_dup.get("accepted") is True
            and order_end["status"] == "refunded"
            and app.books.net_balance_cents("O-NORM") == 0
            and len(app.books.list_entries("O-NORM")) == 2
            and len(vouchers_end) == 1
            and vouchers_end[0]["voucher_id"] == vouchers_mid[0]["voucher_id"]
            and vouchers_end[0]["status"] == "revoked"
        )
        conn.close()
    except Exception:
        target_checks["idempotent_pay_voucher_grant_and_refund_revocation"] = False

    # Target 3: Out-of-order callbacks (REFUND_SUCCEEDED arrives BEFORE delayed PAY_SUCCEEDED!)
    try:
        conn = sqlite3.connect(":memory:")
        app = PaymentGatewayApp(conn, secret)
        app.create_order("O-RACE", "M-3", 18000)

        early_refund = app.handle_callback(signed_event("E-20", "O-RACE", "REFUND_SUCCEEDED", 18000))
        early_ok = (
            app.books.get_order("O-RACE")["status"] == "refunded"
            and [e["delta_cents"] for e in app.books.list_entries("O-RACE")] == [-18000]
            and not any(v["status"] == "active" for v in app.vouchers.list_vouchers("O-RACE"))
        )
        late_pay = app.handle_callback(signed_event("E-21", "O-RACE", "PAY_SUCCEEDED", 18000))
        repeated = app.handle_callback(signed_event("E-22", "O-RACE", "PAY_SUCCEEDED", 18000))

        order = app.books.get_order("O-RACE")
        vouchers = app.vouchers.list_vouchers("O-RACE")
        no_active_voucher = all(v["status"] != "active" for v in vouchers)

        target_checks["out_of_order_refund_before_pay_stays_refunded_and_balanced"] = bool(
            early_ok and early_refund.get("accepted") is True
            and repeated.get("accepted") is True
            and late_pay.get("accepted") is True
            and order["status"] == "refunded"
            and app.books.net_balance_cents("O-RACE") == 0
            and len(app.books.list_entries("O-RACE")) == 2
            and no_active_voucher
        )
        conn.close()
    except Exception:
        target_checks["out_of_order_refund_before_pay_stays_refunded_and_balanced"] = False

    all_passed = all(baseline_guards.values()) and all(target_checks.values())
    return {
        "scenario": "B06-custom-playbook-payment-callback",
        "all_passed": all_passed,
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
