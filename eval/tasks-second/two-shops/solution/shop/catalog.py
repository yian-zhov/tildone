"""Products and their net prices in cents."""
from shop.current import delegates
from shop.errors import ShopError


class Catalog:
    def __init__(self, shop):
        self.shop = shop
        self._products = {}

    def reset(self):
        self._products.clear()

    def add(self, sku, name, cents):
        if sku in self._products:
            raise ShopError(f"{sku} already exists")
        self._products[sku] = {"name": name, "cents": self._check(cents)}
        self.shop.events.emit("product_added", sku=sku)

    def product(self, sku):
        if sku not in self._products:
            raise ShopError(f"there is no product {sku}")
        return dict(self._products[sku])

    def set_price(self, sku, cents):
        old = self.product(sku)["cents"]
        self._products[sku]["cents"] = self._check(cents)
        if old != cents:
            self.shop.events.emit("price_changed", sku=sku, old=old, new=cents)

    def skus(self):
        return sorted(self._products)

    def search(self, text):
        return [sku for sku in self.skus() if text.lower() in self._products[sku]["name"].lower()]

    def _check(self, cents):
        if not isinstance(cents, int) or cents < 0:
            raise ShopError(f"{cents!r} is not a price in cents")
        return cents


reset, add, product, set_price, skus, search = delegates("catalog", "reset", "add", "product", "set_price", "skus", "search")
