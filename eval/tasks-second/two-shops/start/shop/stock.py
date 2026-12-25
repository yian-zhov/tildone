"""How many pieces of each product there are."""
from shop import catalog, events, settings
from shop.errors import ShopError

_levels = {}


def reset():
    _levels.clear()
    _warn.done = set()


def level(sku):
    catalog.product(sku)
    return _levels.get(sku, 0)


def receive(sku, quantity):
    if quantity <= 0:
        raise ShopError("the quantity must be positive")
    _levels[sku] = level(sku) + quantity
    events.emit("stock_received", sku=sku, quantity=quantity)
    if _levels[sku] > settings.get("low_stock"):
        _warn.done.discard(sku)


def take(lines):
    """Take several products, all or none."""
    for sku, quantity in lines.items():
        if quantity <= 0:
            raise ShopError("the quantity must be positive")
        if level(sku) < quantity:
            raise ShopError(f"only {level(sku)} of {sku} left")
    for sku, quantity in lines.items():
        _levels[sku] -= quantity
        _warn(sku)


def _warn(sku):
    """Warn once when a product runs low, and again only after it was refilled."""
    if _levels[sku] <= settings.get("low_stock") and sku not in _warn.done:
        _warn.done.add(sku)
        events.emit("stock_low", sku=sku, left=_levels[sku])


_warn.done = set()
