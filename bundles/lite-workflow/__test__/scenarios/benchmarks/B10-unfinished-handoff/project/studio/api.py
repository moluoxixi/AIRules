from studio.services.reservations import cancel, enroll
from studio.storage.schema import initialize


class BookingDesk:
    def __init__(self, conn):
        self.conn = conn
        initialize(conn)

    def reserve(self, class_id: str, member: str, gold: bool = False) -> int:
        return enroll(self.conn, class_id, member, gold)

    def cancel(self, booking_id: int, member: str) -> bool:
        return cancel(self.conn, booking_id, member)
