from .queries.cartons import list_cartons
from .queries.shipments import shipment_page
from .storage import initialize


class ShippingDesk:
    def __init__(self, conn):
        self.conn = conn
        initialize(conn)

    def list_shipments(self, shop, page=1, page_size=25):
        total, records = shipment_page(self.conn, shop, page, page_size)
        rows = []
        for record in records:
            cartons = list_cartons(self.conn, shop, record["number"])
            rows.append({
                **record,
                "boxes": len(cartons),
                "units": sum(c["units"] for c in cartons),
            })
        return {"total": total, "rows": rows}
