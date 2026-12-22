def receipt(order):
    return {
        "items": order.item_count(),
        "total": format_price(order.total),
    }


def format_price(cents):
    return f"${cents // 100}.{cents % 100:02d}"
