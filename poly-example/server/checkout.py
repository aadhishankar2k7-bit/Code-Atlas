from server.tax import tax_due


def amount_due(subtotal):
    if subtotal <= 0:
        return 0
    return subtotal + tax_due(subtotal)
