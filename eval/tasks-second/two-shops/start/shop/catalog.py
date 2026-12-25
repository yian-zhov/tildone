"""Products and their net prices in cents."""
from shop import events
from shop.errors import ShopError

_products = {}


def reset():
    _products.clear()


def add(sku, name, cents):
    if sku in _products:
        raise ShopError(f"{sku} already exists")
    _products[sku] = {"name": name, "cents": _check(cents)}
    events.emit("product_added", sku=sku)


def product(sku):
    if sku not in _products:
        raise ShopError(f"there is no product {sku}")
    return dict(_products[sku])


def set_price(sku, cents):
    old = product(sku)["cents"]
    _products[sku]["cents"] = _check(cents)
    if old != cents:
        events.emit("price_changed", sku=sku, old=old, new=cents)


def skus():
    return sorted(_products)


def search(text):
    return [sku for sku in skus() if text.lower() in _products[sku]["name"].lower()]


def _check(cents):
    if not isinstance(cents, int) or cents < 0:
        raise ShopError(f"{cents!r} is not a price in cents")
    return cents
