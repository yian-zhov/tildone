"""How many pieces of each product there are."""
from shop.current import delegates
from shop.errors import ShopError


class Stock:
    def __init__(self, shop):
        self.shop = shop
        self._levels = {}
        self._warned = set()

    def reset(self):
        self._levels.clear()
        self._warned = set()

    def level(self, sku):
        self.shop.catalog.product(sku)
        return self._levels.get(sku, 0)

    def receive(self, sku, quantity):
        if quantity <= 0:
            raise ShopError("the quantity must be positive")
        self._levels[sku] = self.level(sku) + quantity
        self.shop.events.emit("stock_received", sku=sku, quantity=quantity)
        if self._levels[sku] > self.shop.settings.get("low_stock"):
            self._warned.discard(sku)

    def take(self, lines):
        """Take several products, all or none."""
        for sku, quantity in lines.items():
            if quantity <= 0:
                raise ShopError("the quantity must be positive")
            if self.level(sku) < quantity:
                raise ShopError(f"only {self.level(sku)} of {sku} left")
        for sku, quantity in lines.items():
            self._levels[sku] -= quantity
            self._warn(sku)

    def _warn(self, sku):
        """Warn once when a product runs low, and again only after it was refilled."""
        if self._levels[sku] <= self.shop.settings.get("low_stock") and sku not in self._warned:
            self._warned.add(sku)
            self.shop.events.emit("stock_low", sku=sku, left=self._levels[sku])


reset, level, receive, take = delegates("stock", "reset", "level", "receive", "take")
