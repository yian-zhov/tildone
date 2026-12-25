"""Several shops at the same time."""
import unittest

import shop
from shop import catalog


def stocked(**settings):
    made = shop.Shop(**settings)
    made.catalog.add("saw", "Hand saw", 1000)
    made.stock.receive("saw", 10)
    return made


class ShopsTest(unittest.TestCase):
    def setUp(self):
        shop.reset()
        self.addCleanup(shop.reset)

    def test_settings(self):
        one, two = stocked(), stocked(vat=0, currency="USD")
        self.assertEqual(one.pricing.label("saw"), "Hand saw: 11.90 EUR")
        self.assertEqual(two.pricing.label("saw"), "Hand saw: 10.00 USD")
        one.settings.change(vat=10)
        self.assertEqual((one.pricing.gross("saw"), two.pricing.gross("saw")), (1100, 1000))
        self.assertEqual((one.pricing.computed(), two.pricing.computed()), (2, 1))
        with self.assertRaisesRegex(shop.ShopError, "there is no setting color"):
            shop.Shop(color="red")

    def test_orders_and_reports(self):
        one, two = stocked(), stocked(first_order=1)
        self.assertEqual(one.orders.place("ann", {"saw": 9}), 1001)
        self.assertEqual(two.orders.place("bob", {"saw": 1}), 1)
        self.assertEqual(one.orders.place("ann", {"saw": 1}), 1002)
        self.assertEqual((one.stock.level("saw"), two.stock.level("saw")), (0, 9))
        self.assertEqual((one.reports.best_sellers(), two.reports.best_sellers()), ((("saw", 10),), (("saw", 1),)))
        self.assertEqual((one.reports.revenue(), two.reports.revenue()), (11900, 1190))
        self.assertEqual((one.customers.spent("ann"), two.customers.spent("ann")), (11900, 0))
        self.assertEqual((one.customers.notes("ann"), two.customers.notes("ann")), (["is a regular now"], []))

    def test_events(self):
        one, two, seen = stocked(), stocked(), []
        one.events.on("stock_low", lambda event, data: seen.append(data))
        two.orders.place("bob", {"saw": 9})
        self.assertEqual(seen, [])
        one.orders.place("bob", {"saw": 8})
        self.assertEqual(seen, [{"sku": "saw", "left": 2}])
        self.assertEqual(len(one.audit.journal()), 4)

    def test_discounts(self):
        one, two = stocked(), stocked()
        one.discounts.percent("TEN", 10)
        one.orders.place("ann", {"saw": 1}, "TEN")
        self.assertEqual((one.discounts.used("TEN"), two.discounts.used("TEN")), (1, 0))
        two.discounts.percent("TEN", 20)
        self.assertEqual(two.orders.get(two.orders.place("ann", {"saw": 1}, code="TEN"))["total"], 952)

    def test_snapshot(self):
        one, two = stocked(), shop.Shop()
        one.orders.place("ann", {"saw": 1})
        two.snapshot.load(one.snapshot.dump())
        self.assertEqual(two.orders.place("ann", {"saw": 1}), 1002)
        self.assertEqual(one.orders.numbers(), [1001])

    def test_the_default_shop(self):
        catalog.add("nut", "Hex nut", 10)
        self.assertIsInstance(shop.default, shop.Shop)
        self.assertEqual(shop.default.catalog.skus(), ["nut"])
        self.assertEqual(stocked().catalog.skus(), ["saw"])
        shop.reset()
        self.assertEqual(shop.default.catalog.skus(), [])
        shop.default.catalog.add("saw", "Hand saw", 1)
        self.assertEqual(catalog.skus(), ["saw"])
