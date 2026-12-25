"""Gross prices. They are looked up often, so they are remembered until something changes."""
from shop.current import delegates


class Pricing:
    def __init__(self, shop):
        self.shop = shop
        self._gross = {}
        self._computed = 0
        shop.events.built_in("price_changed")(self._price_changed)
        shop.events.built_in("setting_changed")(self._setting_changed)

    def reset(self):
        self._gross.clear()
        self._computed = 0

    def gross(self, sku):
        """The price with tax in cents, rounded half up."""
        if sku not in self._gross:
            self._computed += 1
            net, vat = self.shop.catalog.product(sku)["cents"], self.shop.settings.get("vat")
            self._gross[sku] = (net * (100 + vat) + 50) // 100
        return self._gross[sku]

    def computed(self):
        """How often a gross price had to be computed."""
        return self._computed

    def label(self, sku):
        cents = self.gross(sku)
        name, currency = self.shop.catalog.product(sku)["name"], self.shop.settings.get("currency")
        return f"{name}: {cents // 100}.{cents % 100:02} {currency}"

    def _price_changed(self, event, data):
        self._gross.pop(data["sku"], None)

    def _setting_changed(self, event, data):
        if data["name"] == "vat":
            self._gross.clear()


reset, gross, computed, label = delegates("pricing", "reset", "gross", "computed", "label")
