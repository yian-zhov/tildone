"""A shop: products, stock, prices, discounts, orders and reports.

Each module holds one part of the state and the functions that work on it. The parts tell each other about changes
through shop.events.
"""
from shop import (
    settings, events, catalog, pricing, discounts, stock, customers, orders, reports, audit, snapshot,
)
from shop.errors import ShopError

__all__ = ["ShopError", "reset"]


def reset():
    """Bring back the initial state: no products, no orders, no listeners, default settings."""
    settings.reset()
    events.reset()
    catalog.reset()
    pricing.reset()
    discounts.reset()
    stock.reset()
    customers.reset()
    orders.reset()
    reports.reset()
    audit.reset()
