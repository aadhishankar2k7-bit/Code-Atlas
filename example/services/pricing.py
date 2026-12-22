def line_total(item):
    quantity = item["qty"]
    subtotal = item["price"] * quantity
    return subtotal - discount(subtotal, quantity)


def discount(subtotal, quantity):
    if quantity >= 10:
        return subtotal // 10
    return 0
