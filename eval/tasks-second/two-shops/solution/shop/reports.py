"""Reports over all orders. They are slow, so results are kept until the orders change."""
from shop.current import delegates


class Reports:
    def __init__(self, shop):
        self.shop = shop
        self._best_sellers = {}  # by limit
        self._revenue = None
        shop.events.built_in("order_cancelled")(self._orders_changed)
        shop.events.built_in("order_placed")(self._orders_changed)

    def reset(self):
        self._best_sellers.clear()
        self._revenue = None

    def best_sellers(self, limit=3):
        """(sku, pieces) of the products that sold best, without cancelled orders."""
        if limit not in self._best_sellers:
            sold = {}
            for number in self.shop.orders.numbers("placed"):
                for sku, quantity in self.shop.orders.get(number)["lines"].items():
                    sold[sku] = sold.get(sku, 0) + quantity
            ranked = sorted(sold.items(), key=lambda pair: (-pair[1], pair[0]))
            self._best_sellers[limit] = tuple(ranked[:limit])
        return self._best_sellers[limit]

    def revenue(self):
        if self._revenue is None:
            orders = self.shop.orders
            self._revenue = sum(orders.get(number)["total"] for number in orders.numbers("placed"))
        return self._revenue

    def summary(self):
        cents, placed = self.revenue(), len(self.shop.orders.numbers("placed"))
        lines = [f"{placed} orders, {cents // 100}.{cents % 100:02} {self.shop.settings.get('currency')}"]
        return "\n".join([*lines, *(f"{sku}: {pieces}" for sku, pieces in self.best_sellers())])

    def _orders_changed(self, event, data):
        self.reset()


reset, best_sellers, revenue, summary = delegates("reports", "reset", "best_sellers", "revenue", "summary")
