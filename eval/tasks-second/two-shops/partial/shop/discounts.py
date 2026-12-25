"""Discount codes. A rule gets the total in cents and the lines of an order, and returns the new total."""
from shop.current import delegates
from shop.errors import ShopError


class Discounts:
    def __init__(self, shop):
        self.shop = shop
        self._rules = {}
        self._used = {}

    def reset(self):
        self._rules.clear()
        self._used.clear()

    def rule(self, code, limit=None):
        """A decorator that registers a rule. The code works `limit` times, or always."""
        def add(function):
            if code in self._rules:
                raise ShopError(f"the code {code} already exists")
            self._rules[code] = (function, limit)
            return function
        return add

    def percent(self, code, percentage, limit=None):
        @self.rule(code, limit)
        def reduce(total, lines):
            return total - total * percentage // 100
        return reduce

    def apply(self, code, total, lines):
        if code not in self._rules:
            raise ShopError(f"there is no code {code}")
        function, limit = self._rules[code]
        if limit is not None and self.used(code) >= limit:
            raise ShopError(f"the code {code} was used too often")
        reduced = max(0, function(total, dict(lines)))
        self._used[code] = self.used(code) + 1
        return reduced

    def used(self, code):
        return self._used.get(code, 0)


reset, rule, percent, apply, used = delegates("discounts", "reset", "rule", "percent", "apply", "used")
