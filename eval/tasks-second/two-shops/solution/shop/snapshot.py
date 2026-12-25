"""Save the state of the shop as text and bring it back. Listeners and discount rules are code, so they stay out."""
import json

from shop.current import delegates


class Snapshot:
    def __init__(self, shop):
        self.shop = shop

    def dump(self):
        shop = self.shop
        return json.dumps({
            "settings": shop.settings.everything(),
            "products": {
                sku: {**shop.catalog.product(sku), "level": shop.stock.level(sku)} for sku in shop.catalog.skus()
            },
            "orders": {number: shop.orders.get(number) for number in shop.orders.numbers()},
            "next_number": shop.orders._next_number,
            "spent": shop.customers._spent,
        }, sort_keys=True, indent=2)

    def load(self, text):
        """Replace products, stock, orders and settings. This is not an event: nobody is told about it."""
        shop, saved = self.shop, json.loads(text)
        shop.settings._values.clear()
        shop.settings._values.update(saved["settings"])
        for part in (shop.catalog, shop.stock, shop.orders, shop.pricing, shop.reports):
            part.reset()
        for sku, entry in saved["products"].items():
            shop.catalog._products[sku] = {"name": entry["name"], "cents": entry["cents"]}
            shop.stock._levels[sku] = entry["level"]
        shop.orders._orders.update({int(number): order for number, order in saved["orders"].items()})
        shop.orders._next_number = saved["next_number"]
        shop.customers._spent.clear()
        shop.customers._spent.update(saved["spent"])


dump, load = delegates("snapshot", "dump", "load")
