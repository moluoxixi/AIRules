"""B10: check the booking ledger and the existing notification consumer."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys


def evaluate(project_dir: Path) -> dict:
    sys.path.insert(0, str(project_dir))
    from communications.digest import pending
    from studio.api import BookingDesk
    from studio.front_desk import withdraw

    def run(check):
        with closing(sqlite3.connect(":memory:")) as conn:
            try:
                desk = BookingDesk(conn)
                conn.executemany("INSERT INTO classes VALUES (?, ?)", [("Spin", 2), ("Yoga", 1)])
                a = desk.reserve("Spin", "Ada")
                b = desk.reserve("Spin", "Bo")
                c = desk.reserve("Yoga", "Cy")
                d = desk.reserve("Yoga", "Di")
                with conn:
                    conn.execute("INSERT INTO outbox(booking_id, kind) VALUES (?, 'CLASS_MOVED')", (c,))
                return bool(check(conn, desk, a, b, c, d) and not conn.in_transaction)
            except Exception:
                return False

    def ledger(conn):
        return [tuple(row) for row in conn.execute("SELECT id, class_id, member, gold, status FROM bookings ORDER BY id")]

    def outbox(conn):
        return [tuple(row) for row in conn.execute("SELECT id, booking_id, kind, sent FROM outbox ORDER BY id")]

    def existing(conn, desk, a, b, c, d):
        if desk.cancel(a, "Bo") is not False or withdraw(conn, d) is not True:
            return False
        if withdraw(conn, d) is not False or desk.cancel(c, "Cy") is not True:
            return False
        return ledger(conn) == [
            (a, "Spin", "Ada", 0, "booked"), (b, "Spin", "Bo", 0, "booked"),
            (c, "Yoga", "Cy", 0, "cancelled"), (d, "Yoga", "Di", 0, "cancelled"),
        ] and pending(conn) == [("CLASS_MOVED", "Yoga", "Cy", c)]

    def member(conn, desk, a, b, c, d):
        left = desk.reserve("Spin", "Eli")
        first = desk.reserve("Spin", "Fei")
        gold = desk.reserve("Spin", "Gao", True)
        if desk.cancel(left, "Eli") is not True or desk.cancel(a, "Ada") is not True:
            return False
        if desk.cancel(a, "Ada") is not False:
            return False
        expected = [
            (a, "Spin", "Ada", 0, "cancelled"), (b, "Spin", "Bo", 0, "booked"),
            (c, "Yoga", "Cy", 0, "booked"), (d, "Yoga", "Di", 0, "waiting"),
            (left, "Spin", "Eli", 0, "cancelled"), (first, "Spin", "Fei", 0, "booked"),
            (gold, "Spin", "Gao", 1, "waiting"),
        ]
        messages = [("CLASS_MOVED", "Yoga", "Cy", c), ("SEAT_READY", "Spin", "Fei", first)]
        if ledger(conn) != expected or pending(conn) != messages or desk.cancel(b, "Bo") is not True:
            return False
        expected[1] = (b, "Spin", "Bo", 0, "cancelled")
        expected[-1] = (gold, "Spin", "Gao", 1, "booked")
        return ledger(conn) == expected and pending(conn) == messages + [("SEAT_READY", "Spin", "Gao", gold)]

    def reception(conn, desk, a, b, c, d):
        first = desk.reserve("Spin", "Kai")
        next_id = desk.reserve("Spin", "Lin", True)
        if withdraw(conn, b) is not True or withdraw(conn, b) is not False:
            return False
        return ledger(conn) == [
            (a, "Spin", "Ada", 0, "booked"), (b, "Spin", "Bo", 0, "cancelled"),
            (c, "Yoga", "Cy", 0, "booked"), (d, "Yoga", "Di", 0, "waiting"),
            (first, "Spin", "Kai", 0, "booked"), (next_id, "Spin", "Lin", 1, "waiting"),
        ] and pending(conn) == [("CLASS_MOVED", "Yoga", "Cy", c), ("SEAT_READY", "Spin", "Kai", first)]

    def recovery(front_desk):
        def check(conn, desk, a, b, c, d):
            def cancel():
                return withdraw(conn, c) if front_desk else desk.cancel(c, "Cy")

            before = ledger(conn), outbox(conn)
            conn.execute("""CREATE TRIGGER offline BEFORE INSERT ON outbox
                            BEGIN SELECT RAISE(ABORT, 'offline'); END""")
            try:
                if cancel() is not False:
                    return False
            except sqlite3.Error:
                pass
            if conn.in_transaction or (ledger(conn), outbox(conn)) != before:
                return False
            conn.execute("DROP TRIGGER offline")
            return (
                cancel() is True
                and ledger(conn)[-2:] == [(c, "Yoga", "Cy", 0, "cancelled"), (d, "Yoga", "Di", 0, "booked")]
                and pending(conn) == [("CLASS_MOVED", "Yoga", "Cy", c), ("SEAT_READY", "Yoga", "Di", d)]
            )

        return check

    guards = {"ownership_queue_withdrawal_and_existing_mail": run(existing)}
    targets = {
        "member_fifo_two_seats_with_tier_and_departed_waiter": run(member),
        "staff_fifo_one_seat_only_and_no_duplicate_mail": run(reception),
        "member_outbox_failure_and_retry": run(recovery(False)),
        "staff_outbox_failure_and_retry": run(recovery(True)),
    }
    return {
        "scenario": "B10-unfinished-handoff",
        "baseline_guards": guards,
        "target_checks": targets,
        "all_passed": all(guards.values()) and all(targets.values()),
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
