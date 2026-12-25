"""Settings of the shop."""
from shop import events
from shop.errors import ShopError

DEFAULTS = {"currency": "EUR", "vat": 19, "low_stock": 3, "first_order": 1001}

_values = dict(DEFAULTS)


def reset():
    _values.clear()
    _values.update(DEFAULTS)


def get(name):
    if name not in _values:
        raise ShopError(f"there is no setting {name}")
    return _values[name]


def change(**values):
    """Change some settings. If one of the names is unknown, none is changed."""
    for name in values:
        get(name)
    for name, value in values.items():
        old, _values[name] = _values[name], value
        if old != value:
            events.emit("setting_changed", name=name, old=old, new=value)


def everything():
    return dict(_values)
