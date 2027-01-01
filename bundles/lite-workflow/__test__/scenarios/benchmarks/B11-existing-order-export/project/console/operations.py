from reports.store_directory import store_directory

from .queries.orders import order_page
from .storage import initialize


class Operations:
    def __init__(self, conn):
        self.conn = conn
        initialize(conn)

    def list_orders(self, actor_id, *, status=None, store_id=None, start=None, end=None, page=1):
        return order_page(self.conn, actor_id, status=status, store_id=store_id, start=start, end=end, page=page)

    def download_stores(self, actor_id):
        return store_directory(self.conn, actor_id)

    def download_orders(self, actor_id, *, status=None, store_id=None, start=None, end=None):
        raise NotImplementedError("order download unavailable")
