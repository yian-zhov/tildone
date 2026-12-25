"""Orders."""
import copy

from shop.current import delegates
from shop.errors import ShopError


class Orders:
    def __init__(self, shop):
        self.shop = shop
        self._orders = {}
        self._next_number = None

    def reset(self):
        self._orders.clear()
        self._next_number = None

    def place(self, customer, lines, code=None):
        """Sell `lines`, quantities by sku, and return the number of the order."""
        if not lines:
            raise ShopError("an order needs at least one line")
        total = sum(self.shop.pricing.gross(sku) * quantity for sku, quantity in lines.items())
        self.shop.stock.take(lines)
        try:
            if code is not None:
                total = self.shop.discounts.apply(code, total, lines)
        except ShopError:
            for sku, quantity in lines.items():
                self.shop.stock.receive(sku, quantity)
            raise
        if self._next_number is None:
            self._next_number = self.shop.settings.get("first_order")
        number, self._next_number = self._next_number, self._next_number + 1
        self._orders[number] = {
            "customer": customer, "lines": dict(lines), "total": total, "code": code, "state": "placed",
        }
        self.shop.events.emit("order_placed", number=number, customer=customer, total=total)
        return number

    def get(self, number):
        if number not in self._orders:
            raise ShopError(f"there is no order {number}")
        return copy.deepcopy(self._orders[number])

    def cancel(self, number):
        order = self.get(number)
        if order["state"] != "placed":
            raise ShopError(f"order {number} is {order['state']}")
        self._orders[number]["state"] = "cancelled"
        for sku, quantity in order["lines"].items():
            self.shop.stock.receive(sku, quantity)
        self.shop.events.emit("order_cancelled", number=number, customer=order["customer"], total=order["total"])

    def numbers(self, state=None):
        return [number for number, order in sorted(self._orders.items()) if state in (None, order["state"])]


reset, place, get, cancel, numbers = delegates("orders", "reset", "place", "get", "cancel", "numbers")
