"""Shops: products, stock, prices, discounts, orders and reports.

A Shop holds everything that belongs to one shop. Each module defines one part of it. The parts tell each other
about changes through the events of their shop. The functions of the modules use `default`.
"""
from shop import (
    settings, events, catalog, pricing, discounts, stock, customers, orders, reports, audit, snapshot,
)
from shop.errors import ShopError
from shop.shops import Shop

__all__ = ["Shop", "ShopError", "default", "reset"]

default = Shop()


def reset():
    """Bring the default shop back to its initial state: no products, no orders, no listeners, default settings."""
    default.reset()
