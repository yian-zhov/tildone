"""Reports over all orders. They are slow, so results are kept until the orders change."""
import functools

from shop import events, orders, settings


def reset():
    best_sellers.cache_clear()
    revenue.cache_clear()


@functools.lru_cache(maxsize=None)
def best_sellers(limit=3):
    """(sku, pieces) of the products that sold best, without cancelled orders."""
    sold = {}
    for number in orders.numbers("placed"):
        for sku, quantity in orders.get(number)["lines"].items():
            sold[sku] = sold.get(sku, 0) + quantity
    return tuple(sorted(sold.items(), key=lambda pair: (-pair[1], pair[0]))[:limit])


@functools.lru_cache(maxsize=None)
def revenue():
    return sum(orders.get(number)["total"] for number in orders.numbers("placed"))


def summary():
    cents = revenue()
    lines = [f"{len(orders.numbers('placed'))} orders, {cents // 100}.{cents % 100:02} {settings.get('currency')}"]
    return "\n".join([*lines, *(f"{sku}: {pieces}" for sku, pieces in best_sellers())])


@events.built_in("order_placed")
@events.built_in("order_cancelled")
def _orders_changed(event, data):
    reset()
