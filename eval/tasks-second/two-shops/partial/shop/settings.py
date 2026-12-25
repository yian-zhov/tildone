"""Settings of the shop."""
from shop.current import delegates
from shop.errors import ShopError

DEFAULTS = {"currency": "EUR", "vat": 19, "low_stock": 3, "first_order": 1001}


class Settings:
    def __init__(self, shop):
        self.shop = shop
        self._values = dict(DEFAULTS)

    def reset(self):
        self._values.clear()
        self._values.update(DEFAULTS)

    def get(self, name):
        if name not in self._values:
            raise ShopError(f"there is no setting {name}")
        return self._values[name]

    def change(self, **values):
        """Change some settings. If one of the names is unknown, none is changed."""
        for name in values:
            self.get(name)
        for name, value in values.items():
            old, self._values[name] = self._values[name], value
            if old != value:
                self.shop.events.emit("setting_changed", name=name, old=old, new=value)

    def everything(self):
        return dict(self._values)


reset, get, change, everything = delegates("settings", "reset", "get", "change", "everything")
