from shipping.queries.cartons import list_cartons


def packing_slip(conn, shop, number):
    cartons = list_cartons(conn, shop, number)
    return {"shop": shop, "number": number, "cartons": cartons}
