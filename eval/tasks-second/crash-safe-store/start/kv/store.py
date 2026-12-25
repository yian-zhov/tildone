"""The store: all values in memory, and a log of changes on disk."""
import json

from kv import records

LOG = "store.log"


class CorruptStore(Exception):
    """The log is damaged in a way that a crash cannot explain."""


class Store:
    """Keys are strings. Values are whatever JSON can hold."""

    def __init__(self, disk):
        self.disk = disk
        self.values = {}
        if disk.exists(LOG):
            for line in disk.read(LOG).split(b"\n")[:-1]:
                self.values = records.apply(records.decode(line), self.values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    def keys(self):
        return sorted(self.values)

    def items(self):
        return sorted(self.values.items())

    def __len__(self):
        return len(self.values)

    def __contains__(self, key):
        return key in self.values

    def put(self, key, value):
        self._change(records.put(self._key(key), value))

    def delete(self, key):
        """Remove a key. A key that is missing is a KeyError."""
        if key not in self.values:
            raise KeyError(key)
        self._change(records.delete(key))

    def batch(self, puts=None, deletes=()):
        """Make several changes: first the deletes, then the puts. Deleting a missing key is a KeyError, and
        then nothing changes."""
        for key in deletes:
            if key not in self.values:
                raise KeyError(key)
        for key in deletes:
            self._change(records.delete(key))
        for key, value in (puts or {}).items():
            self._change(records.put(self._key(key), value))

    def compact(self):
        """Rewrite the log so that it holds one record for each key."""
        lines = [records.encode(records.put(key, value)) for key, value in self.items()]
        self.disk.write(LOG, b"".join(lines))

    def size(self):
        """The size of the log in bytes."""
        return len(self.disk.read(LOG)) if self.disk.exists(LOG) else 0

    def _change(self, record):
        self.disk.append(LOG, records.encode(record))
        # What a reader gets later must not depend on what the caller does with the value now.
        self.values = records.apply(json.loads(json.dumps(record)), self.values)

    @staticmethod
    def _key(key):
        if not isinstance(key, str):
            raise TypeError(f"a key must be a string, not {type(key).__name__}")
        return key
