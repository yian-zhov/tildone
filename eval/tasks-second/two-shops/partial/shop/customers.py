"""Notes about customers, and what they have spent."""
from shop.current import delegates


class Customers:
    def __init__(self, shop):
        self.shop = shop
        self._notes = {}
        self._spent = {}
        shop.events.built_in("order_placed")(self._order_placed)
        shop.events.built_in("order_cancelled")(self._order_cancelled)

    def reset(self):
        self._notes.clear()
        self._spent.clear()

    def notes(self, customer):
        """The notes about a customer, oldest first. The list can be changed to add or remove notes."""
        return self._notes.setdefault(customer, [])

    def note(self, customer, text):
        self.notes(customer).append(text)

    def spent(self, customer):
        return self._spent.get(customer, 0)

    def is_regular(self, customer):
        return self.spent(customer) >= 10000

    def _order_placed(self, event, data):
        before = self.is_regular(data["customer"])
        self._spent[data["customer"]] = self.spent(data["customer"]) + data["total"]
        if self.is_regular(data["customer"]) and not before:
            self.note(data["customer"], "is a regular now")
            self.shop.events.emit("regular_customer", customer=data["customer"])

    def _order_cancelled(self, event, data):
        self._spent[data["customer"]] -= data["total"]


reset, notes, note, spent, is_regular = delegates("customers", "reset", "notes", "note", "spent", "is_regular")
