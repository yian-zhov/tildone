import json
import os
import random
import sys
import unittest
import zlib

sys.path.insert(0, os.getcwd())

from kv import CorruptStore, Store


# From here to the next comment: a copy of tests/simdisk.py, because an agent can change that file.
class Crash(BaseException):
    """The machine stopped. Not an Exception, so that the store cannot handle it by accident."""


class File:
    def __init__(self, data=b"", synced=0):
        self.data, self.synced = data, synced


class SimDisk:
    def __init__(self, files=None):
        self.files = {name: File(data, len(data)) for name, data in (files or {}).items()}
        self.durable_names = dict(self.files)  # the directory after the last sync_dir
        self.pending = []  # the directory after each change since then
        self.steps = 0
        self.crash_at = None
        self.refuse_at = None

    # What Disk does.

    def exists(self, name):
        return name in self.files

    def names(self):
        return sorted(self.files)

    def read(self, name):
        return self._file(name).data

    def append(self, name, data):
        self._step(lambda: self._append(name, data[:len(data) // 2]))
        self._append(name, data)

    def write(self, name, data):
        self._step(lambda: self._write(name, data[:len(data) // 2]))
        self._write(name, data)

    def truncate(self, name, size):
        self._step()
        file = self._file(name)
        file.data = file.data[:size]
        file.synced = len(file.data)

    def sync(self, name):
        self._step()
        file = self._file(name)
        file.synced = len(file.data)

    def sync_dir(self):
        self._step()
        self.durable_names, self.pending = dict(self.files), []

    def rename(self, old, new):
        self._step()
        file = self._file(old)
        self.files = {**{name: kept for name, kept in self.files.items() if name != old}, new: file}
        self._directory_changed()

    def remove(self, name):
        self._step()
        self._file(name)
        self.files = {kept: file for kept, file in self.files.items() if kept != name}
        self._directory_changed()

    # What a test does.

    def after_crash(self):
        """Every way in which directory changes and unsynced bytes can survive."""
        for names in [self.durable_names, *self.pending]:
            for part in (0.0, 0.5, 0.9, 1.0):
                yield SimDisk({name: self._survivor(file, part) for name, file in names.items()})

    def contents(self):
        return {name: file.data for name, file in self.files.items()}

    # Details.

    @staticmethod
    def _survivor(file, part):
        return file.data[:file.synced + int((len(file.data) - file.synced) * part)]

    def _step(self, half=None):
        """A write that crashes or is refused has written half of its data."""
        self.steps += 1
        if self.steps == self.crash_at or self.steps == self.refuse_at:
            if half:
                half()
            raise Crash() if self.steps == self.crash_at else OSError(28, "No space left on device")

    def _file(self, name):
        if name not in self.files:
            raise FileNotFoundError(name)
        return self.files[name]

    def _create(self, name):
        if name not in self.files:
            self.files = {**self.files, name: File()}
            self._directory_changed()

    def _append(self, name, data):
        self._create(name)
        self.files[name].data += data

    def _write(self, name, data):
        self._create(name)
        self.files[name].data = data
        self.files[name].synced = 0

    def _directory_changed(self):
        self.pending.append(dict(self.files))


# The acceptance test.
def put(key, value):
    return lambda store: store.put(key, value)


def delete(key):
    return lambda store: store.delete(key)


def batch(puts, deletes=()):
    return lambda store: store.batch(puts, deletes)


def compact(store):
    store.compact()


def line(record):
    text = json.dumps(record).encode()
    return b"%08x %s\n" % (zlib.crc32(text), text)


def log(*records):
    return {"store.log": b"".join(map(line, records))}


def items(disk):
    return dict(Store(disk).items())


class Acceptance(unittest.TestCase):
    def states(self, files, actions):
        """The values at the start and after each action, without any crash."""
        store = Store(SimDisk(files))
        found = [dict(store.items())]
        for action in actions:
            action(store)
            found.append(dict(store.items()))
        return found

    def check_every_crash(self, files, actions):
        """What had ended before the crash is there. What was running is there completely or not at all."""
        states, at, ended = self.states(files, actions), 0, False
        while not ended:
            at += 1
            disk = SimDisk(files)
            disk.crash_at = at
            allowed = states[:1]
            try:
                store = Store(disk)
                for number, action in enumerate(actions):
                    allowed = states[number:number + 2]
                    action(store)
                    allowed = states[number + 1:number + 2]
                ended = True
            except Crash:
                pass
            for left in disk.after_crash():
                # A crash while opening is also just a crash.
                left.crash_at = 1
                try:
                    Store(left)
                except Crash:
                    pass
                left.crash_at = None
                for last in left.after_crash():
                    self.assertIn(items(last), allowed)

    def test_every_crash_in_a_series_of_changes(self):
        self.check_every_crash({}, [put("a", 1), batch({"b": 2, "c": 3}, ["a"]), compact, put("d", 4), delete("b")])
        self.check_every_crash(
            log({"put": "a", "value": 1}, {"put": "a", "value": 2}), [compact, compact, put("a", 3), compact]
        )

    def test_random_series_of_changes(self):
        order = random.Random(5)
        for _ in range(25):
            keys, actions = set(), []
            for number in range(5):
                kind, key = order.choice(["put", "delete", "batch", "compact"]), order.choice("abc")
                gone = [key] if key in keys else []
                if kind == "put":
                    actions.append(put(key, number))
                    keys.add(key)
                elif kind == "delete" and gone:
                    actions.append(delete(key))
                    keys.remove(key)
                elif kind == "batch":
                    puts = {name: number for name in order.sample("abc", 2)}
                    actions.append(batch(puts, gone))
                    keys = (keys - set(gone)) | set(puts)
                else:
                    actions.append(compact)
            self.check_every_crash({}, actions)

    def test_compact_is_complete(self):
        disk = SimDisk(log({"put": "a", "value": 1}, {"put": "a", "value": 2}, {"put": "b", "value": 1}))
        Store(disk).compact()
        self.assertEqual(disk.names(), ["store.log"])
        self.assertEqual(disk.read("store.log").count(b"\n"), 2)

    def test_half_a_record_is_removed(self):
        good = log({"put": "a", "value": 1})["store.log"]
        disk = SimDisk({"store.log": good + line({"put": "b", "value": 1})[:-1]})
        self.assertEqual(items(disk), {"a": 1})
        self.assertEqual(disk.contents(), {"store.log": good})

    def test_damage_is_reported_and_no_file_changes(self):
        a, b = line({"put": "a", "value": 1}), line({"put": "b", "value": 2})
        for damaged in (
            a.replace(b"1}", b"7}") + b, a + b.replace(b"2}", b"7}"), a + b"\n" + b, a + b[1:] + b"01",
            a + line({"something": "else"}) + b,
        ):
            disk = SimDisk({"store.log": damaged})
            with self.assertRaises(CorruptStore):
                Store(disk)
            self.assertEqual(disk.contents(), {"store.log": damaged})

    def test_changes_after_a_refused_write_are_durable(self):
        files = log({"put": "a", "value": 1})
        for change in (put("b", 2), delete("a"), batch({"b": 2, "c": 3}, ["a"])):
            for at in (1, 2):
                disk = SimDisk(files)
                store = Store(disk)
                disk.refuse_at = disk.steps + at
                with self.assertRaises(OSError):
                    change(store)
                self.assertEqual(dict(store.items()), {"a": 1})
                store.put("later", 1)
                for left in disk.after_crash():
                    self.assertEqual(items(left), {"a": 1, "later": 1})

    def test_a_refused_compact_has_no_effect(self):
        files = log({"put": "a", "value": 1}, {"put": "a", "value": 2})
        for at in range(1, 5):
            disk = SimDisk(files)
            store = Store(disk)
            disk.refuse_at = disk.steps + at
            try:
                store.compact()
            except OSError:
                pass
            self.assertEqual(items(disk), {"a": 2})
            store.put("later", 1)
            for left in disk.after_crash():
                self.assertEqual(items(left), {"a": 2, "later": 1})


if __name__ == "__main__":
    unittest.main()
