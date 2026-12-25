"""The order book. docs/matching.md describes the rules.

Each side keeps the open quantity at every price in a tree of sums, which finds the best price and answers depth.
The orders at one price form a queue, with another tree of sums for the quantity ahead of an order.
"""
from typing import NamedTuple

from exchange.totals import Totals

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
        self.place = 0  # in the queue of its price


class Queue:
    """The orders at one price, the longest waiting first. Orders that left are skipped, not removed."""

    def __init__(self, open_orders):
        self.open = open_orders
        self.places = [None]
        self.head = 1
        self.quantities = Totals()

    def append(self, order):
        self.places.append(order)
        order.place = self.quantities.append(order.quantity)

    def reduce(self, order, change):
        self.quantities.add(order.place, -change)
        order.quantity -= change

    def remove(self, order):
        self.quantities.add(order.place, -order.quantity)

    def is_open(self, order):
        return order is not None and order.quantity > 0 and order.id in self.open

    def first(self):
        while not self.is_open(self.places[self.head]):
            self.head += 1
        return self.places[self.head]

    def ahead(self, order):
        return self.quantities.up_to(order.place - 1)


class Side:
    def __init__(self, name, open_orders):
        self.name, self.open = name, open_orders
        self.total = 0
        self.at_price = Totals(MAX_PRICE)
        self.queues = {}  # by price, only those with orders

    def _change(self, price, change):
        self.total += change
        self.at_price.add(price, change)

    def append(self, order):
        self.queues.setdefault(order.price, Queue(self.open)).append(order)
        self._change(order.price, order.quantity)

    def reduce(self, order, change):
        """Take a part of an order away, but not all of it."""
        self.queues[order.price].reduce(order, change)
        self._change(order.price, -change)

    def remove(self, order):
        queue = self.queues[order.price]
        queue.remove(order)
        self._change(order.price, -order.quantity)
        if not queue.quantities.up_to(len(queue.places) - 1):
            del self.queues[order.price]

    def depth(self, price):
        up_to = self.at_price.up_to
        return up_to(price) if self.name == "sell" else self.total - up_to(price - 1)

    def prices(self):
        """All prices with orders, best first. The side must not change meanwhile."""
        left = self.total
        while left:
            price = self.at_price.reach(self.total - left + 1 if self.name == "sell" else left)
            yield price
            left = self.total - self.at_price.up_to(price) if self.name == "sell" else self.at_price.up_to(price - 1)

    def quantity_at(self, price):
        return self.at_price.up_to(price) - self.at_price.up_to(price - 1)

    def first(self):
        """The order that trades next."""
        return self.queues[next(self.prices())].first() if self.total else None


class Book:
    def __init__(self):
        self._open = {}  # orders by id
        self._sides = {name: Side(name, self._open) for name in ("buy", "sell")}

    def submit(self, id, side, price, quantity, kind="limit"):
        check(side, price, quantity)
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r}")
        if id in self._open:
            raise ValueError(f"the id {id!r} is in the book")
        other = self._sides["sell" if side == "buy" else "buy"]
        if kind == "fok" and other.depth(price) < quantity:
            return []
        trades = []
        while quantity:
            maker = other.first()
            if maker is None or not at_least_as_good(other.name, maker.price, price):
                break
            traded = min(quantity, maker.quantity)
            trades.append(Trade(maker.id, id, maker.price, traded))
            quantity -= traded
            if traded == maker.quantity:
                self._remove(maker)
                maker.quantity = 0
            else:
                other.reduce(maker, traded)
        if quantity and kind == "limit":
            order = self._open[id] = Order(id, side, price, quantity)
            self._sides[side].append(order)
        return trades

    def cancel(self, id):
        order = self._find(id)
        self._remove(order)
        return order.quantity

    def amend(self, id, price, quantity):
        order = self._find(id)
        check(order.side, price, quantity)
        if price == order.price and quantity <= order.quantity:
            self._sides[order.side].reduce(order, order.quantity - quantity)
            return []
        self._remove(order)
        order.quantity = 0
        return self.submit(id, order.side, price, quantity)

    def open_quantity(self, id):
        return self._find(id).quantity

    def ahead(self, id):
        order = self._find(id)
        return self._sides[order.side].queues[order.price].ahead(order)

    def best(self, side):
        found = self.levels(side, 1)
        return found[0] if found else None

    def depth(self, side, price):
        check(side, price, 1)
        return self._sides[side].depth(price)

    def levels(self, side, count):
        check(side, 1, 1)
        chosen, found = self._sides[side], []
        for price in chosen.prices():
            if len(found) == count:
                break
            found.append((price, chosen.quantity_at(price)))
        return found[:count]

    def orders(self, side):
        check(side, 1, 1)
        chosen = self._sides[side]
        return [
            (order.id, order.price, order.quantity)
            for price in chosen.prices() for order in chosen.queues[price].places
            if chosen.queues[price].is_open(order)
        ]

    def _find(self, id):
        if id not in self._open:
            raise UnknownOrder(id)
        return self._open[id]

    def _remove(self, order):
        del self._open[order.id]
        self._sides[order.side].remove(order)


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
