"""Public entry points for the Storefront example."""

from collections.abc import Iterable, Sequence
from typing import Any

from checkout import process_order


def checkout(items: Sequence[dict[str, Any]]):
    """Place a single order."""
    return process_order(items)


def batch_checkout(carts: Iterable[Sequence[dict[str, Any]]]):
    """Place multiple orders, skipping empty carts."""
    receipts = []
    for items in carts:
        if not items:
            continue
        receipts.append(process_order(items))
    return receipts
