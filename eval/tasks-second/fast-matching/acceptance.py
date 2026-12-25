import os
import random
import sys
import time
import unittest

sys.path.insert(0, os.getcwd())

from exchange import Book, Trade, UnknownOrder, feed

MAX_PRICE = 1_000_000
KINDS = ("limit", "ioc", "fok")
LIMIT = 8  # seconds of processor time


# From here to the next comment: the book as it was before the change.
class Order:
    def __init__(self, id, side, price, quantity):
        self.id, self.side, self.price, self.quantity = id, side, price, quantity


class SlowBook:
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


# The acceptance test.
def outcome(function, *args):
    try:
        return function(*args)
    except (ValueError, UnknownOrder) as problem:
        return type(problem), str(problem)


class Acceptance(unittest.TestCase):
    def compare(self, seed, steps, prices, new_ids):
        """Do the same with both books, and compare everything that can be seen."""
        order, fast, slow = random.Random(seed), Book(), SlowBook()
        used = []
        for step in range(steps):
            if new_ids or len(used) < 6:
                used.append(step)
            id, side, price = order.choice(used[-12:]), order.choice(["buy", "sell"]), order.choice(prices)
            operation = order.choice(["submit"] * 5 + ["cancel", "amend", "amend", "wrong"])
            if operation == "submit":
                id = used[-1] if new_ids else id
                kind = order.choice(["limit"] * 4 + ["ioc", "fok"])
                call = ("submit", id, side, price, order.randint(1, 9), kind)
            elif operation == "cancel":
                call = ("cancel", id)
            elif operation == "amend":
                call = ("amend", id, price, order.randint(1, 9))
            else:
                call = order.choice([("submit", id, side, 0, 1), ("amend", id, 5, 0), ("submit", id, side, 5, 1, "x")])
            name, *args = call
            got, wanted = (outcome(getattr(book, name), *args) for book in (fast, slow))
            self.assertEqual(got, wanted, (seed, call))
            for one in ("buy", "sell"):
                self.assertEqual(fast.orders(one), slow.orders(one), (seed, call))
                self.assertEqual(fast.best(one), slow.best(one))
                self.assertEqual(fast.levels(one, 2), slow.levels(one, 2))
                self.assertEqual(fast.depth(one, price), slow.depth(one, price))
            for name in ("ahead", "open_quantity"):
                self.assertEqual(outcome(getattr(fast, name), id), outcome(getattr(slow, name), id), (seed, call))

    def test_the_same_results_with_few_prices(self):
        for seed in range(60):
            self.compare(seed, 80, range(10, 14), new_ids=True)

    def test_the_same_results_with_many_prices(self):
        for seed in range(40):
            self.compare(seed, 80, [1, 2, 3, 500, 501, 65_536, 999_999, 1_000_000], new_ids=True)

    def test_an_id_that_is_used_again(self):
        for seed in range(60):
            self.compare(seed, 80, range(10, 13), new_ids=False)

    def test_the_feed(self):
        lines = ["sell a 5 5", "sell b 5 5", "cancel a", "buy c 6 7", "show 3", "ahead c", "ahead b", "buy c 1 1"]
        self.assertEqual(list(feed.run(lines)), [
            "cancelled a: 5", "trade b c: 5 at 5", "book", "  buy 6: 2", "ahead of c: 0",
            "error in line 7: no open order b", "error in line 8: the id 'c' is in the book",
        ])

    def each(self, values):
        for number, value in enumerate(values):
            if number % 50 == 0 and time.process_time() > self.end:
                self.fail(f"over {LIMIT} s of processor time, at step {number}")
            yield value

    def test_every_operation_is_fast(self):
        self.end = time.process_time() + LIMIT
        book, count = Book(), 25_000
        for number in self.each(range(count)):
            book.submit(number, "sell", 500_000 if number % 2 else 900_000 - 5 * number, 10)
        for number in self.each(range(count // 2)):
            self.assertEqual(book.submit("x", "buy", 899_999, 10 * count + 1, "fok"), [])
            book.depth("sell", 650_000 + 3 * number)
            book.best("sell")
            self.assertEqual(book.ahead(2 * number + 1), 10 * number)
        # Leave the long queue from its front, then trade through many prices.
        for number in self.each(range(1, count - 2, 2)):
            self.assertEqual(book.cancel(number), 10)
            self.assertEqual(book.best("sell")[0], 500_000)
        for number in self.each(range(0, count, 4)):
            book.amend(number, 700_000, 10)
        trades = book.submit("y", "buy", 1_000_000, 10 * count)
        self.assertEqual(sum(trade.quantity for trade in trades), 5 * count + 10)
        self.assertEqual(book.best("sell"), None)


if __name__ == "__main__":
    unittest.main()
