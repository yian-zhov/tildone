import gc
import importlib
import os
import sys
import unittest
import weakref

sys.path.insert(0, os.getcwd())

import shop


def scenario(s):
    """Use most functions of a shop, through the modules or through the attributes of a Shop, and write down what
    can be seen."""
    said = []

    def attempt(function, *args, **options):
        try:
            result = function(*args, **options)
        except shop.ShopError as problem:
            result = f"refused: {problem}"
        said.append(result)
        return result

    def reorder(event, data):
        said.append(f"reorder {data['sku']} at {data['left']}")
        s.stock.receive(data["sku"], 20)

    s.events.on("order_placed", lambda event, data: said.append(f"placed {data['number']}"))
    remove = s.events.on("stock_low", reorder)
    for sku, name, cents in (("nut", "Hex nut", 10), ("saw", "Hand saw", 2599), ("axe", "Axe, hand made", 4950)):
        attempt(s.catalog.add, sku, name, cents)
        attempt(s.stock.receive, sku, 12)
    attempt(s.catalog.add, "nut", "Nut", 1)
    attempt(s.catalog.add, "bad", "Bad", -1)
    attempt(s.catalog.search, "HAND")
    attempt(s.discounts.percent, "TEN", 10, limit=2) and said.pop()
    attempt(s.orders.place, "ann", {"nut": 10, "saw": 1}, "TEN")
    attempt(s.orders.place, "ann", {"axe": 10}, code="TEN")
    attempt(s.orders.place, "ann", {"axe": 1}, "TEN")
    attempt(s.orders.place, "bob", {"axe": 1, "saw": 40})
    attempt(s.orders.place, "bob", {})
    attempt(s.orders.place, "bob", {"nut": 0})
    attempt(s.orders.place, "bob", {"pin": 1})
    attempt(s.reports.summary)
    attempt(s.customers.notes, "ann").append("called")
    attempt(s.orders.cancel, 1001)
    attempt(s.orders.cancel, 1001)
    attempt(s.orders.cancel, 7)
    attempt(s.reports.summary)
    attempt(s.settings.change, vat=7, currency="USD")
    attempt(s.settings.change, vat=1, color="red")
    attempt(s.catalog.set_price, "saw", 1999)
    attempt(s.pricing.label, "saw")
    attempt(s.pricing.computed)
    remove()
    attempt(s.orders.place, "bob", {"nut": 20, "saw": 10})
    attempt(s.stock.level, "nut")
    attempt(s.reports.best_sellers, 1)
    attempt(s.reports.best_sellers, limit=2)
    attempt(s.reports.revenue)
    attempt(s.customers.notes, "ann")
    attempt(s.customers.spent, "ann")
    attempt(s.discounts.used, "TEN")
    attempt(s.settings.everything)
    attempt(s.audit.journal, 3)
    saved = s.snapshot.dump()
    attempt(s.orders.place, "eve", {"saw": 1})
    s.snapshot.load(saved)
    said.append(s.snapshot.dump() == saved)
    attempt(s.orders.numbers)
    attempt(s.orders.get, 1003)
    said.extend(s.audit.journal())
    return "\n".join(map(str, said))


# What scenario() said before the change.
EXPECTED = """\
None
None
None
None
None
None
refused: nut already exists
refused: -1 is not a price in cents
['axe', 'saw']
reorder nut at 2
placed 1001
1001
reorder axe at 2
placed 1002
1002
refused: the code TEN was used too often
refused: only 11 of saw left
refused: an order needs at least one line
refused: the quantity must be positive
refused: there is no product pin
2 orders, 559.11 EUR
axe: 10
nut: 10
saw: 1
['is a regular now', 'called']
None
refused: order 1001 is cancelled
refused: there is no order 7
1 orders, 530.19 EUR
axe: 10
None
refused: there is no setting color
None
Hand saw: 21.39 USD
5
placed 1003
1003
12
(('nut', 20),)
(('nut', 20), ('axe', 10))
74629
['is a regular now', 'called']
53019
2
{'currency': 'USD', 'vat': 7, 'low_stock': 3, 'first_order': 1001}
['21. stock_low: sku=saw, left=2', '22. order_placed: number=1003, customer=bob, total=21610', '23. regular_customer: customer=bob']
placed 1004
1004
True
[1001, 1002, 1003]
{'code': None, 'customer': 'bob', 'lines': {'nut': 20, 'saw': 10}, 'state': 'placed', 'total': 21610}
1. product_added: sku=nut
2. stock_received: sku=nut, quantity=12
3. product_added: sku=saw
4. stock_received: sku=saw, quantity=12
5. product_added: sku=axe
6. stock_received: sku=axe, quantity=12
7. stock_low: sku=nut, left=2
8. stock_received: sku=nut, quantity=20
9. order_placed: number=1001, customer=ann, total=2892
10. stock_low: sku=axe, left=2
11. stock_received: sku=axe, quantity=20
12. order_placed: number=1002, customer=ann, total=53019
13. regular_customer: customer=ann
14. stock_received: sku=axe, quantity=1
15. stock_received: sku=nut, quantity=10
16. stock_received: sku=saw, quantity=1
17. order_cancelled: number=1001, customer=ann, total=2892
18. setting_changed: name=vat, old=19, new=7
19. setting_changed: name=currency, old=EUR, new=USD
20. price_changed: sku=saw, old=2599, new=1999
21. stock_low: sku=saw, left=2
22. order_placed: number=1003, customer=bob, total=21610
23. regular_customer: customer=bob
24. order_placed: number=1004, customer=eve, total=2139"""


def filled():
    made = shop.Shop()
    made.catalog.add("saw", "Hand saw", 1000)
    made.stock.receive("saw", 10)
    return made


class Acceptance(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        shop.reset()
        self.addCleanup(shop.reset)

    def test_the_modules_behave_as_before(self):
        self.assertEqual(scenario(shop), EXPECTED)
        shop.reset()
        self.assertEqual(scenario(shop), EXPECTED)

    def test_a_shop_behaves_like_the_modules(self):
        filled().orders.place("ann", {"saw": 9})
        self.assertEqual(scenario(shop.Shop()), EXPECTED)
        self.assertEqual(shop.default.audit.journal(), [])
        self.assertEqual(scenario(shop.Shop()), EXPECTED)

    def test_the_default_shop(self):
        from shop.catalog import add, skus
        from shop.orders import place
        self.assertIsInstance(shop.default, shop.Shop)
        shop.reset()
        add("saw", "Hand saw", 1000)
        shop.default.stock.receive("saw", 5)
        self.assertEqual(place("ann", {"saw": 1}), 1001)
        self.assertEqual(shop.default.orders.numbers(), [1001])
        shop.reset()
        self.assertEqual((skus(), shop.default.orders.numbers(), shop.default.audit.journal()), ([], [], []))

    def test_every_function_is_offered(self):
        made = shop.Shop()
        for name, functions in PUBLIC.items():
            module, part = importlib.import_module(f"shop.{name}"), getattr(made, name)
            for function in functions.split():
                self.assertTrue(callable(getattr(module, function)), f"shop.{name}.{function}")
                self.assertTrue(callable(getattr(part, function)), f"Shop().{name}.{function}")

    def test_caches_and_warnings_are_separate(self):
        one, two = filled(), filled()
        two.catalog.set_price("saw", 2000)
        self.assertEqual((one.pricing.gross("saw"), two.pricing.gross("saw")), (1190, 2380))
        self.assertEqual((one.reports.revenue(), one.reports.best_sellers()), (0, ()))
        one.orders.place("ann", {"saw": 8})
        two.orders.place("bob", {"saw": 9})
        for made, left, total in ((one, 2, 9520), (two, 1, 21420)):
            self.assertIn(f"stock_low: sku=saw, left={left}", "\n".join(made.audit.journal()))
            self.assertEqual((made.reports.revenue(), made.customers.is_regular("bob")), (total, made is two))
        one.customers.note("bob", "tall")
        self.assertEqual(two.customers.notes("bob"), ["is a regular now"])

    def test_a_listener_can_use_another_shop(self):
        """The events of the other shop do not wait for those of the first, and nothing gets mixed up."""
        one, two, seen = filled(), filled(), []
        two.events.on(None, lambda event, data: seen.append(("two", event)))

        def forward(event, data):
            number = two.orders.place(data["customer"], {"saw": 1})
            seen.append(("one", event, two.reports.revenue(), number))

        one.events.on("order_placed", forward)
        one.orders.place("ann", {"saw": 1})
        self.assertEqual(seen, [("two", "order_placed"), ("one", "order_placed", 1190, 1001)])

    def test_an_error_in_a_listener_stays_in_its_shop(self):
        one, two = filled(), filled()

        def fail(event, data):
            two.catalog.set_price("saw", 1)
            raise RuntimeError("listener")

        one.events.on("price_changed", fail)
        with self.assertRaises(RuntimeError):
            one.catalog.set_price("saw", 5)
        self.assertEqual((one.pricing.gross("saw"), two.pricing.gross("saw")), (6, 1))

    def test_an_unused_shop_can_be_freed(self):
        made = filled()
        scenario(made)
        made.reports.summary()
        gone = weakref.ref(made)
        del made
        gc.collect()
        self.assertIsNone(gone())


PUBLIC = {
    "settings": "get change everything", "events": "on emit", "catalog": "add product set_price skus search",
    "pricing": "gross computed label", "discounts": "rule percent apply used", "stock": "level receive take",
    "customers": "notes note spent is_regular", "orders": "place get cancel numbers",
    "reports": "best_sellers revenue summary", "audit": "journal", "snapshot": "dump load",
}


if __name__ == "__main__":
    unittest.main()
