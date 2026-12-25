"""Gross prices. They are looked up often, so they are remembered until something changes."""
from shop import catalog, events, settings

_gross = {}
_statistics = {"computed": 0}


def reset():
    _gross.clear()
    _statistics["computed"] = 0


def gross(sku):
    """The price with tax in cents, rounded half up."""
    if sku not in _gross:
        _statistics["computed"] += 1
        _gross[sku] = (catalog.product(sku)["cents"] * (100 + settings.get("vat")) + 50) // 100
    return _gross[sku]


def computed():
    """How often a gross price had to be computed."""
    return _statistics["computed"]


def label(sku):
    cents = gross(sku)
    return f"{catalog.product(sku)['name']}: {cents // 100}.{cents % 100:02} {settings.get('currency')}"


@events.built_in("price_changed")
def _price_changed(event, data):
    _gross.pop(data["sku"], None)


@events.built_in("setting_changed")
def _setting_changed(event, data):
    if data["name"] == "vat":
        _gross.clear()
