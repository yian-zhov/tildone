"""Tell listeners what happened.

Listeners run in the order in which they were added. An event that a listener causes waits until all listeners have
seen the current one, so everybody sees the events in the same order.
"""
from shop.current import delegates


class Events:
    def __init__(self, shop):
        self.shop = shop
        self._listeners = []  # (event or None for all, function)
        self._built_in = []  # what the parts of the shop need; stays after a reset
        self._waiting = []
        self._busy = False

    def reset(self):
        self._listeners.clear()
        self._waiting.clear()
        self._busy = False

    def on(self, event, listener):
        """Call listener(event, data) for one kind of event, or for all if event is None. Returns a function that
        removes the listener."""
        entry = (event, listener)
        self._listeners.append(entry)

        def remove():
            if entry in self._listeners:
                self._listeners.remove(entry)

        return remove

    def built_in(self, event):
        def add(listener):
            self._built_in.append((event, listener))
            return listener
        return add

    def emit(self, event, **data):
        self._waiting.append((event, data))
        if self._busy:
            return
        self._busy = True
        try:
            while self._waiting:
                current, details = self._waiting.pop(0)
                for wanted, listener in [*self._built_in, *self._listeners]:
                    if wanted in (None, current):
                        listener(current, details)
        finally:
            self._waiting.clear()
            self._busy = False


reset, on, built_in, emit = delegates("events", "reset", "on", "built_in", "emit")
