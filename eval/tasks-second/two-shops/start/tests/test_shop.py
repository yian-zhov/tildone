"""The shop as it always was: one per process, used through the modules."""
import unittest

import shop
from shop import audit, catalog, customers, discounts, events, orders, pricing, reports, settings, snapshot, stock
from shop.orders import place


class ShopTest(unittest.TestCase):
    def setUp(self):
        shop.reset()
        self.addCleanup(shop.reset)
        catalog.add("nut", "Hex nut", 10)
        catalog.add("saw", "Hand saw", 2599)
        stock.receive("nut", 100)
        stock.receive("saw", 5)

    def refused(self, message, function, *args):
        with self.assertRaises(shop.ShopError) as caught:
            function(*args)
        self.assertEqual(str(caught.exception), message)

    def test_prices(self):
        self.assertEqual(pricing.gross("saw"), 3093)
        self.assertEqual(pricing.label("saw"), "Hand saw: 30.93 EUR")
        self.assertEqual(pricing.computed(), 1)
        catalog.set_price("saw", 100)
        settings.change(vat=7, currency="USD")
        self.assertEqual(pricing.label("saw"), "Hand saw: 1.07 USD")
        self.assertEqual(pricing.computed(), 2)

    def test_orders(self):
        self.assertEqual(place("ann", {"nut": 2, "saw": 1}), 1001)
        self.assertEqual(place("bob", {"saw": 1}), 1002)
        self.assertEqual(orders.get(1001)["total"], 2 * 12 + 3093)
        orders.cancel(1001)
        self.assertEqual((stock.level("nut"), stock.level("saw")), (100, 4))
        self.assertEqual((orders.numbers("placed"), orders.numbers()), ([1002], [1001, 1002]))
        self.refused("order 1001 is cancelled", orders.cancel, 1001)
        self.refused("only 4 of saw left", place, "ann", {"nut": 1, "saw": 5})
        self.assertEqual(stock.level("nut"), 100)

    def test_discounts(self):
        discounts.percent("TEN", 10, limit=1)

        @discounts.rule("FREE")
        def free(total, lines):
            return -5

        self.assertEqual(orders.get(place("ann", {"nut": 10}, "TEN"))["total"], 108)
        self.refused("the code TEN was used too often", place, "ann", {"nut": 10}, "TEN")
        self.assertEqual(stock.level("nut"), 90)
        self.assertEqual(orders.get(place("ann", {"nut": 10}, "FREE"))["total"], 0)

    def test_events(self):
        seen = []

        def reorder(event, data):
            stock.receive(data["sku"], 10)
            seen.append("reordered")

        remove = events.on("stock_low", reorder)
        events.on(None, lambda event, data: seen.append(event))
        place("ann", {"saw": 4})
        self.assertEqual(seen, ["reordered", "stock_low", "stock_received", "order_placed", "regular_customer"])
        remove()
        place("ann", {"saw": 10})
        self.assertEqual(seen[-2:], ["stock_low", "order_placed"])

    def test_customers(self):
        customers.note("ann", "likes saws")
        place("ann", {"saw": 4})
        self.assertEqual(customers.notes("ann"), ["likes saws", "is a regular now"])
        self.assertEqual(customers.notes("bob"), [])
        self.assertTrue(customers.is_regular("ann"))

    def test_reports(self):
        self.assertEqual(reports.summary(), "0 orders, 0.00 EUR")
        number = place("ann", {"nut": 3, "saw": 1})
        place("bob", {"nut": 1})
        self.assertEqual(reports.summary(), "2 orders, 31.41 EUR\nnut: 4\nsaw: 1")
        orders.cancel(number)
        self.assertEqual(reports.best_sellers(), (("nut", 1),))

    def test_audit(self):
        settings.change(vat=20)
        self.assertEqual(audit.journal(2), ["4. stock_received: sku=saw, quantity=5",
                                            "5. setting_changed: name=vat, old=19, new=20"])

    def test_snapshot(self):
        place("ann", {"saw": 1})
        saved = snapshot.dump()
        shop.reset()
        self.assertEqual(catalog.skus(), [])
        snapshot.load(saved)
        self.assertEqual(snapshot.dump(), saved)
        self.assertEqual(place("bob", {"saw": 1}), 1002)

    def test_reset(self):
        place("ann", {"saw": 4})
        customers.note("ann", "x")
        shop.reset()
        self.assertEqual((orders.numbers(), customers.notes("ann"), audit.journal(), reports.revenue()), ([], [], [], 0))
