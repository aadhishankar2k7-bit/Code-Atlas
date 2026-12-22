class Order:
    """A priced basket. All amounts are in cents."""

    def __init__(self, items, total):
        self.items = items
        self.total = total

    def item_count(self):
        return sum(item["qty"] for item in self.items)
