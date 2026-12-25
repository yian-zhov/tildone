"""Tell listeners what happened.

Listeners run in the order in which they were added. An event that a listener causes waits until all listeners have
seen the current one, so everybody sees the events in the same order.
"""
_listeners = []  # (event or None for all, function)
_built_in = []  # what the modules of the shop need; stays after a reset
_waiting = []
_busy = False


def reset():
    global _busy
    _listeners.clear()
    _waiting.clear()
    _busy = False


def on(event, listener):
    """Call listener(event, data) for one kind of event, or for all if event is None. Returns a function that
    removes the listener."""
    entry = (event, listener)
    _listeners.append(entry)

    def remove():
        if entry in _listeners:
            _listeners.remove(entry)

    return remove


def built_in(event):
    def add(listener):
        _built_in.append((event, listener))
        return listener
    return add


def emit(event, **data):
    global _busy
    _waiting.append((event, data))
    if _busy:
        return
    _busy = True
    try:
        while _waiting:
            current, details = _waiting.pop(0)
            for wanted, listener in [*_built_in, *_listeners]:
                if wanted in (None, current):
                    listener(current, details)
    finally:
        _waiting.clear()
        _busy = False
