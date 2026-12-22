from models.order import Order
from services.inventory import in_stock
from services.pricing import line_total
from services.receipts import receipt


def process_order(items):
    """Validate and price an order."""
    total = 0
    for item in items:
        if not in_stock(item):
            return None
        total += line_total(item)

    order = Order(items, total)
    return receipt(order)
