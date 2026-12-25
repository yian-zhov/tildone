"""The order book. docs/matching.md describes the rules."""
from typing import NamedTuple

MAX_PRICE = 1_000_000
KINDS = ("limit", "ioc", "fok")


class UnknownOrder(Exception):
    """There is no open order with this id."""


class Trade(NamedTuple):
    maker: str
    taker: str
    price: int
    quantity: int


class Order:
    def __init__(self, id, side, price, quantity):
        self.id, self.side, self.price, self.quantity = id, side, price, quantity


class Book:
    def __init__(self):
        self._orders = []  # all open orders, the longest waiting first

    def submit(self, id, side, price, quantity, kind="limit"):
        check(side, price, quantity)
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r}")
        if any(order.id == id for order in self._orders):
            raise ValueError(f"the id {id!r} is in the book")
        other = "sell" if side == "buy" else "buy"
        if kind == "fok" and self.depth(other, price) < quantity:
            return []
        trades = []
        while quantity:
            maker = self._first(other)
            if maker is None or not at_least_as_good(other, maker.price, price):
                break
            traded = min(quantity, maker.quantity)
            trades.append(Trade(maker.id, id, maker.price, traded))
            quantity -= traded
            maker.quantity -= traded
            if not maker.quantity:
                self._orders.remove(maker)
        if quantity and kind == "limit":
            self._orders.append(Order(id, side, price, quantity))
        return trades

    def cancel(self, id):
        order = self._find(id)
        self._orders.remove(order)
        return order.quantity

    def amend(self, id, price, quantity):
        order = self._find(id)
        check(order.side, price, quantity)
        if price == order.price and quantity <= order.quantity:
            order.quantity = quantity
            return []
        self._orders.remove(order)
        return self.submit(id, order.side, price, quantity)

    def open_quantity(self, id):
        return self._find(id).quantity

    def ahead(self, id):
        order, total = self._find(id), 0
        for other in self._orders:
            if other is order:
                return total
            if other.side == order.side and other.price == order.price:
                total += other.quantity

    def best(self, side):
        found = self.levels(side, 1)
        return found[0] if found else None

    def depth(self, side, price):
        check(side, price, 1)
        return sum(
            order.quantity for order in self._orders
            if order.side == side and at_least_as_good(side, order.price, price)
        )

    def levels(self, side, count):
        check(side, 1, 1)
        totals = {}
        for order in self._orders:
            if order.side == side:
                totals[order.price] = totals.get(order.price, 0) + order.quantity
        return sorted(totals.items(), reverse=side == "buy")[:count]

    def orders(self, side):
        check(side, 1, 1)
        chosen = [order for order in self._orders if order.side == side]
        chosen.sort(key=lambda order: order.price, reverse=side == "buy")  # keeps the order of equal prices
        return [(order.id, order.price, order.quantity) for order in chosen]

    def _find(self, id):
        for order in self._orders:
            if order.id == id:
                return order
        raise UnknownOrder(id)

    def _first(self, side):
        """The order of a side that trades next."""
        found = None
        for order in self._orders:
            if order.side == side and (
                found is None or order.price != found.price and at_least_as_good(side, order.price, found.price)
            ):
                found = order
        return found


def check(side, price, quantity):
    if side not in ("buy", "sell"):
        raise ValueError(f"unknown side {side!r}")
    if type(price) is not int or not 1 <= price <= MAX_PRICE:
        raise ValueError(f"wrong price {price!r}")
    if type(quantity) is not int or quantity < 1:
        raise ValueError(f"wrong quantity {quantity!r}")


def at_least_as_good(side, price, limit):
    """Whether an order on this side at `price` is as attractive for the other side as one at `limit`."""
    return price >= limit if side == "buy" else price <= limit
