"""A journal of everything that happened."""
from shop import events

_journal = []


def reset():
    _journal.clear()


@events.built_in(None)
def _write(event, data):
    details = ", ".join(f"{name}={value}" for name, value in data.items())
    _journal.append(f"{len(_journal) + 1}. {event}: {details}")


def journal(last=None):
    return list(_journal if last is None else _journal[-last:] if last else [])
