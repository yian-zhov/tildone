"""A journal of everything that happened."""
from shop.current import delegates


class Audit:
    def __init__(self, shop):
        self._journal = []
        shop.events.built_in(None)(self._write)

    def reset(self):
        self._journal.clear()

    def journal(self, last=None):
        return list(self._journal if last is None else self._journal[-last:] if last else [])

    def _write(self, event, data):
        details = ", ".join(f"{name}={value}" for name, value in data.items())
        self._journal.append(f"{len(self._journal) + 1}. {event}: {details}")


reset, journal = delegates("audit", "reset", "journal")
