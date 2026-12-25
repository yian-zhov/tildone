"""Orders."""
import copy

from shop import discounts, events, pricing, settings, stock
from shop.errors import ShopError

_orders = {}
_next_number = None


def reset():
    global _next_number
    _orders.clear()
    _next_number = None


def place(customer, lines, code=None):
    """Sell `lines`, quantities by sku, and return the number of the order."""
    global _next_number
    if not lines:
        raise ShopError("an order needs at least one line")
    total = sum(pricing.gross(sku) * quantity for sku, quantity in lines.items())
    stock.take(lines)
    try:
        if code is not None:
            total = discounts.apply(code, total, lines)
    except ShopError:
        for sku, quantity in lines.items():
            stock.receive(sku, quantity)
        raise
    if _next_number is None:
        _next_number = settings.get("first_order")
    number, _next_number = _next_number, _next_number + 1
    _orders[number] = {
        "customer": customer, "lines": dict(lines), "total": total, "code": code, "state": "placed",
    }
    events.emit("order_placed", number=number, customer=customer, total=total)
    return number


def get(number):
    if number not in _orders:
        raise ShopError(f"there is no order {number}")
    return copy.deepcopy(_orders[number])


def cancel(number):
    order = get(number)
    if order["state"] != "placed":
        raise ShopError(f"order {number} is {order['state']}")
    _orders[number]["state"] = "cancelled"
    for sku, quantity in order["lines"].items():
        stock.receive(sku, quantity)
    events.emit("order_cancelled", number=number, customer=order["customer"], total=order["total"])


def numbers(state=None):
    return [number for number, order in sorted(_orders.items()) if state in (None, order["state"])]
