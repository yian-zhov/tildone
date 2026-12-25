"""Discount codes. A rule gets the total in cents and the lines of an order, and returns the new total."""
from shop.errors import ShopError

_rules = {}
_used = {}


def reset():
    _rules.clear()
    _used.clear()


def rule(code, limit=None):
    """A decorator that registers a rule. The code works `limit` times, or always."""
    def add(function):
        if code in _rules:
            raise ShopError(f"the code {code} already exists")
        _rules[code] = (function, limit)
        return function
    return add


def percent(code, percentage, limit=None):
    @rule(code, limit)
    def reduce(total, lines):
        return total - total * percentage // 100
    return reduce


def apply(code, total, lines):
    if code not in _rules:
        raise ShopError(f"there is no code {code}")
    function, limit = _rules[code]
    if limit is not None and used(code) >= limit:
        raise ShopError(f"the code {code} was used too often")
    reduced = max(0, function(total, dict(lines)))
    _used[code] = used(code) + 1
    return reduced


def used(code):
    return _used.get(code, 0)
