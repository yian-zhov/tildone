"""Save the state of the shop as text and bring it back. Listeners and discount rules are code, so they stay out."""
import json

from shop import catalog, customers, orders, settings, stock


def dump():
    return json.dumps({
        "settings": settings.everything(),
        "products": {sku: {**catalog.product(sku), "level": stock.level(sku)} for sku in catalog.skus()},
        "orders": {number: orders.get(number) for number in orders.numbers()},
        "next_number": orders._next_number,
        "spent": customers._spent,
    }, sort_keys=True, indent=2)


def load(text):
    """Replace products, stock, orders and settings. This is not an event: nobody is told about it."""
    from shop import pricing, reports
    saved = json.loads(text)
    settings._values.clear()
    settings._values.update(saved["settings"])
    for module in (catalog, stock, orders, pricing, reports):
        module.reset()
    for sku, entry in saved["products"].items():
        catalog._products[sku] = {"name": entry["name"], "cents": entry["cents"]}
        stock._levels[sku] = entry["level"]
    orders._orders.update({int(number): order for number, order in saved["orders"].items()})
    orders._next_number = saved["next_number"]
    customers._spent.clear()
    customers._spent.update(saved["spent"])
