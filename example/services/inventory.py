def in_stock(item):
    """Reject invalid quantities and unavailable items."""
    return 0 < item["qty"] <= item["stock"]
