"""Books with very many open orders. The limit is processor time, and it is many times what is needed."""
import random
import time
import unittest

from exchange import Book

LIMIT = 8  # seconds for each test


class SpeedTest(unittest.TestCase):
    def setUp(self):
        self.end = time.process_time() + LIMIT
        self.book, self.random = Book(), random.Random(1)

    def each(self, values):
        """Go through the values, but give up when the time is over."""
        for number, value in enumerate(values):
            if number % 50 == 0 and time.process_time() > self.end:
                self.fail(f"over {LIMIT} s of processor time, at step {number}")
            yield value

    def test_many_prices_and_many_orders_at_one_price(self):
        count = 30_000
        # Every second order has a price of its own. The others all wait at 400,000.
        for number in self.each(range(count)):
            self.book.submit(number, "buy", 400_000 if number % 2 else 100_000 + 4 * number, 10)
        self.assertEqual(self.book.depth("buy", 1), 10 * count)
        for number in self.each(range(count // 2)):
            self.book.submit("x", "sell", 200_000 + number, 10 * count, "fok")
            self.book.depth("buy", 100_000 + 8 * number)
            self.book.levels("buy", 3)
            self.book.ahead(2 * number + 1)
        chosen = list(range(count))
        self.random.shuffle(chosen)
        for number in self.each(chosen[:count // 2]):
            self.assertEqual(self.book.cancel(number), 10)
        for number in self.each(chosen[count // 2:]):
            self.book.amend(number, 400_000, 5 if number % 3 else 20)
        total = self.book.depth("buy", 1)
        self.assertEqual(self.book.levels("buy", 2), [(400_000, total)])
        for number in self.each(range(count)):
            total -= sum(trade.quantity for trade in self.book.submit("y", "sell", 1, 7, "ioc"))
        self.assertEqual(self.book.depth("buy", 1), total)
