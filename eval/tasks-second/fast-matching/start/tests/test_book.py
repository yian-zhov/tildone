import unittest

from exchange import Book, UnknownOrder, feed


class BookTest(unittest.TestCase):
    def setUp(self):
        self.book = Book()

    def test_best_price_and_longest_waiting_first(self):
        for id, price in (("a", 11), ("b", 10), ("c", 10), ("d", 12)):
            self.assertEqual(self.book.submit(id, "sell", price, 5), [])
        self.assertEqual(
            self.book.submit("x", "buy", 11, 12), [("b", "x", 10, 5), ("c", "x", 10, 5), ("a", "x", 11, 2)]
        )
        self.assertEqual(self.book.orders("sell"), [("a", 11, 3), ("d", 12, 5)])
        self.assertEqual(self.book.submit("y", "buy", 11, 5), [("a", "y", 11, 3)])
        self.assertEqual(self.book.best("buy"), (11, 2))
        self.assertEqual(self.book.submit("z", "sell", 1, 1), [("y", "z", 11, 1)])

    def test_kinds(self):
        self.book.submit("a", "buy", 10, 5)
        self.book.submit("b", "buy", 9, 5)
        self.assertEqual(self.book.submit("x", "sell", 10, 6, "fok"), [])
        self.assertEqual(self.book.depth("buy", 1), 10)
        self.assertEqual(self.book.submit("x", "sell", 9, 6, "fok"), [("a", "x", 10, 5), ("b", "x", 9, 1)])
        self.assertEqual(self.book.submit("x", "sell", 9, 6, "ioc"), [("b", "x", 9, 4)])
        self.assertEqual((self.book.orders("buy"), self.book.orders("sell")), ([], []))

    def test_cancel(self):
        self.book.submit("a", "buy", 10, 5)
        self.book.submit("b", "buy", 10, 6)
        self.assertEqual(self.book.cancel("a"), 5)
        self.assertEqual(self.book.levels("buy", 5), [(10, 6)])
        self.assertEqual(self.book.submit("x", "sell", 10, 1), [("b", "x", 10, 1)])
        for operation in (self.book.cancel, self.book.ahead, self.book.open_quantity):
            with self.assertRaises(UnknownOrder):
                operation("a")

    def test_amend(self):
        for id in "abc":
            self.book.submit(id, "buy", 10, 5)
        self.assertEqual(self.book.amend("a", 10, 3), [])
        self.assertEqual(self.book.amend("b", 10, 7), [])
        self.assertEqual(self.book.orders("buy"), [("a", 10, 3), ("c", 10, 5), ("b", 10, 7)])
        self.assertEqual([self.book.ahead(id) for id in "abc"], [0, 8, 3])
        self.book.submit("s", "sell", 12, 2)
        self.assertEqual(self.book.amend("c", 12, 5), [("s", "c", 12, 2)])
        self.assertEqual(self.book.best("buy"), (12, 3))

    def test_depth_and_levels(self):
        for id, price in (("a", 8), ("b", 9), ("c", 8)):
            self.book.submit(id, "buy", price, 2)
        for id, price in (("d", 11), ("e", 15)):
            self.book.submit(id, "sell", price, 2)
        self.assertEqual([self.book.depth("buy", price) for price in (7, 8, 9, 10)], [6, 6, 2, 0])
        self.assertEqual([self.book.depth("sell", price) for price in (10, 11, 1_000_000)], [0, 2, 4])
        self.assertEqual(self.book.levels("buy", 1), [(9, 2)])
        self.assertEqual(self.book.levels("sell", 9), [(11, 2), (15, 2)])
        self.assertIsNone(Book().best("buy"))

    def test_wrong_arguments_change_nothing(self):
        self.book.submit("a", "buy", 10, 5)
        for wrong in (("a", "buy", 10, 5), ("b", "hold", 10, 5), ("b", "buy", 0, 5), ("b", "buy", 1_000_001, 5),
                      ("b", "buy", 10, 0), ("b", "buy", 10.0, 5), ("b", "sell", 10, 5, "later")):
            with self.assertRaises(ValueError):
                self.book.submit(*wrong)
        with self.assertRaises(ValueError):
            self.book.amend("a", 10, 0)
        self.assertEqual(self.book.orders("buy"), [("a", 10, 5)])


class FeedTest(unittest.TestCase):
    def test_run(self):
        text = """\
        sell a 105 10
        sell b 103 5   # better
        buy c 101 7
        buy d 101 1
        show 2
        ahead d
        buy e 105 8 ioc
        depth sell 200
        cancel c
        cancel c
        amend d 105 1
        buy f 1
        """
        self.assertEqual(list(feed.run(text.splitlines())), [
            "book", "  sell 105: 10", "  sell 103: 5", "  buy 101: 8", "ahead of d: 7",
            "trade b e: 5 at 103", "trade a e: 3 at 105", "depth sell 200: 7", "cancelled c: 7",
            "error in line 10: no open order c", "trade a d: 1 at 105",
            "error in line 12: not enough values to unpack (expected at least 3, got 2)",
        ])
