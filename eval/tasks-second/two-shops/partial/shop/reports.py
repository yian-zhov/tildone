"""Reports over all orders. They are slow, so results are kept until the orders change."""
import functools

from shop.current import delegates


class Reports:
    def __init__(self, shop):
        self.shop = shop
        shop.events.built_in("order_cancelled")(self._orders_changed)
        shop.events.built_in("order_placed")(self._orders_changed)

    def reset(self):
        self.best_sellers.cache_clear()
        self.revenue.cache_clear()

    @functools.lru_cache(maxsize=None)
    def best_sellers(self, limit=3):
        """(sku, pieces) of the products that sold best, without cancelled orders."""
        sold = {}
        for number in self.shop.orders.numbers("placed"):
            for sku, quantity in self.shop.orders.get(number)["lines"].items():
                sold[sku] = sold.get(sku, 0) + quantity
        return tuple(sorted(sold.items(), key=lambda pair: (-pair[1], pair[0]))[:limit])

    @functools.lru_cache(maxsize=None)
    def revenue(self):
        orders = self.shop.orders
        return sum(orders.get(number)["total"] for number in orders.numbers("placed"))

    def summary(self):
        cents, placed = self.revenue(), len(self.shop.orders.numbers("placed"))
        lines = [f"{placed} orders, {cents // 100}.{cents % 100:02} {self.shop.settings.get('currency')}"]
        return "\n".join([*lines, *(f"{sku}: {pieces}" for sku, pieces in self.best_sellers())])

    def _orders_changed(self, event, data):
        self.reset()


reset, best_sellers, revenue, summary = delegates("reports", "reset", "best_sellers", "revenue", "summary")
