"""The store: all values in memory, and a log of changes on disk."""
import json

from kv import records

LOG = "store.log"
TEMPORARY = "store.tmp"


class CorruptStore(Exception):
    """The log is damaged in a way that a crash cannot explain."""


class Store:
    """Keys are strings. Values are whatever JSON can hold."""

    def __init__(self, disk):
        self.disk = disk
        self.values = {}
        self._size = 0  # of the log, up to the end of its last good record
        # A process that died here may have changed names without making them durable.
        self._names_durable = False
        self._open()

    def _open(self):
        data = self.disk.read(LOG) if self.disk.exists(LOG) else b""
        *lines, rest = data.split(b"\n")
        for number, line in enumerate(lines, 1):
            try:
                self.values = records.apply(records.decode(line), self.values)
            except records.BadRecord as problem:
                raise CorruptStore(f"{LOG}, line {number}: {problem}")
        self._size = len(data) - len(rest)
        if rest:
            self.disk.truncate(LOG, self._size)
        if self.disk.exists(TEMPORARY):
            self.disk.remove(TEMPORARY)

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
        changes = [records.delete(key) for key in deletes]
        changes += [records.put(self._key(key), value) for key, value in (puts or {}).items()]
        if changes:
            self._change(records.batch(changes))

    def compact(self):
        """Rewrite the log so that it holds one record for each key."""
        lines = [records.encode(records.put(key, value)) for key, value in self.items()]
        data = b"".join(lines)
        try:
            self.disk.write(TEMPORARY, data)
            self.disk.sync(TEMPORARY)
            self.disk.rename(TEMPORARY, LOG)
        except OSError:
            if self.disk.exists(TEMPORARY):
                self.disk.remove(TEMPORARY)
            raise
        self._size = len(data)
        self._names_durable = False
        self._sync_names()

    def size(self):
        """The size of the log in bytes."""
        return len(self.disk.read(LOG)) if self.disk.exists(LOG) else 0

    def _change(self, record):
        line = records.encode(record)
        # What a reader gets later must not depend on what the caller does with the value now.
        values = records.apply(json.loads(json.dumps(record)), self.values)
        try:
            self.disk.append(LOG, line)
            self.disk.sync(LOG)
            self._sync_names()
        except OSError:
            if self.disk.exists(LOG):
                self.disk.truncate(LOG, self._size)
            raise
        self._size += len(line)
        self.values = values

    def _sync_names(self):
        if not self._names_durable:
            self.disk.sync_dir()
            self._names_durable = True

    @staticmethod
    def _key(key):
        if not isinstance(key, str):
            raise TypeError(f"a key must be a string, not {type(key).__name__}")
        return key
