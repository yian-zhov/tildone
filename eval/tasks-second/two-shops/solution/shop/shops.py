"""One shop with all of its state."""
from shop.audit import Audit
from shop.catalog import Catalog
from shop.customers import Customers
from shop.discounts import Discounts
from shop.events import Events
from shop.orders import Orders
from shop.pricing import Pricing
from shop.reports import Reports
from shop.settings import Settings
from shop.snapshot import Snapshot
from shop.stock import Stock


class Shop:
    """Holds the parts, which find each other through it. The keywords replace default settings."""

    def __init__(self, **settings):
        self.events = Events(self)
        self.settings = Settings(self)
        self.catalog = Catalog(self)
        # The parts that listen to events do so in this order.
        self.pricing = Pricing(self)
        self.discounts = Discounts(self)
        self.stock = Stock(self)
        self.customers = Customers(self)
        self.orders = Orders(self)
        self.reports = Reports(self)
        self.audit = Audit(self)
        self.snapshot = Snapshot(self)
        self.settings.change(**settings)
        self.audit.reset()

    def reset(self):
        for part in (
            self.settings, self.events, self.catalog, self.pricing, self.discounts, self.stock, self.customers,
            self.orders, self.reports, self.audit,
        ):
            part.reset()
