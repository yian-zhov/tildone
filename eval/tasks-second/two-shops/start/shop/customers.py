"""Notes about customers, and what they have spent."""
from shop import events


def reset():
    notes.__defaults__[0].clear()
    _spent.clear()


_spent = {}


def notes(customer, _kept={}):
    """The notes about a customer, oldest first. The list can be changed to add or remove notes."""
    return _kept.setdefault(customer, [])


def note(customer, text):
    notes(customer).append(text)


def spent(customer):
    return _spent.get(customer, 0)


def is_regular(customer):
    return spent(customer) >= 10000


@events.built_in("order_placed")
def _order_placed(event, data):
    before = is_regular(data["customer"])
    _spent[data["customer"]] = spent(data["customer"]) + data["total"]
    if is_regular(data["customer"]) and not before:
        note(data["customer"], "is a regular now")
        events.emit("regular_customer", customer=data["customer"])


@events.built_in("order_cancelled")
def _order_cancelled(event, data):
    _spent[data["customer"]] -= data["total"]
