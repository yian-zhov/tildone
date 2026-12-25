import unittest

from kv import CorruptStore, Store
from simdisk import Crash, SimDisk


def put(key, value):
    return lambda store: store.put(key, value)


def crashes(files, action):
    """Run the action with a crash at every step. Yield each disk that can be left, and whether the action ended.

    The last round has no crash during the action. The machine then stops right after it.
    """
    at = 0
    while True:
        at += 1
        disk = SimDisk(files)
        disk.crash_at = at
        try:
            action(disk)
            ended = True
        except Crash:
            ended = False
        for after in disk.after_crash():
            yield after, ended
        if ended:
            return


class CrashTest(unittest.TestCase):
    def files(self, *actions):
        disk = SimDisk()
        store = Store(disk)
        for action in actions:
            action(store)
        disk.sync_dir()
        for name in disk.names():
            disk.sync(name)
        return disk.contents()

    def check(self, files, action, before, after):
        """The action has all of its effect if it ended, and all or nothing if it did not."""
        for disk, ended in crashes(files, lambda disk: action(Store(disk))):
            found = dict(Store(disk).items())
            self.assertIn(found, [after] if ended else [before, after])
            # The store is as good as new.
            store = Store(disk)
            store.put("later", 1)
            self.assertEqual(dict(Store(disk).items()), {**found, "later": 1})
            for again in disk.after_crash():
                self.assertEqual(dict(Store(again).items()), {**found, "later": 1})

    def test_the_process_dies_before_the_machine(self):
        """Another process opens the store and uses it, and only then the machine stops."""
        files = self.files(put("a", 1), put("a", 2))
        for action in (lambda store: store.compact(), put("a", 3)):
            for at in range(1, 9):
                disk = SimDisk(files)
                disk.crash_at = at
                try:
                    action(Store(disk))
                except Crash:
                    pass
                disk.crash_at = None
                store = Store(disk)
                store.put("b", 1)
                for after in disk.after_crash():
                    self.assertEqual(Store(after).items(), store.items())

    def test_the_first_put(self):
        self.check({}, put("a", 1), {}, {"a": 1})

    def test_put_and_delete(self):
        files = self.files(put("a", 1), put("b", 1))
        self.check(files, put("a", 2), {"a": 1, "b": 1}, {"a": 2, "b": 1})
        self.check(files, lambda store: store.delete("a"), {"a": 1, "b": 1}, {"b": 1})

    def test_batch(self):
        files = self.files(put("a", 1), put("b", 1))
        self.check(
            files, lambda store: store.batch({"c": 3, "d": 4}, deletes=["a"]),
            {"a": 1, "b": 1}, {"b": 1, "c": 3, "d": 4},
        )

    def test_compact(self):
        files = self.files(put("a", 1), put("a", 2), put("b", 1), put("c", 1), lambda store: store.delete("c"))
        values = {"a": 2, "b": 1}
        self.check(files, lambda store: store.compact(), values, values)

    def test_compact_leaves_one_file(self):
        disk = SimDisk(self.files(put("a", 1), put("a", 2)))
        Store(disk).compact()
        self.assertEqual(disk.names(), ["store.log"])

    def test_opening_after_a_crash_removes_what_it_left(self):
        files = self.files(put("a", 1), put("a", 2))
        for disk, _ in crashes(files, lambda disk: Store(disk).compact()):
            Store(disk)
            self.assertEqual(disk.names(), ["store.log"])

    def test_half_a_record_at_the_end(self):
        files = self.files(put("a", 1), put("b", 2))
        log = files["store.log"]
        last = log.rindex(b"\n", 0, -1) + 1
        for cut in range(last, len(log)):
            self.check({"store.log": log[:cut]}, put("c", 3), {"a": 1}, {"a": 1, "c": 3})

    def test_damage_is_reported_and_kept(self):
        log = self.files(put("a", 1), put("b", 2), put("c", 3))["store.log"]
        for damaged in (
            log.replace(b'"b"', b'"x"'), log.replace(b'"c"', b'"x"'), b"\n" + log, log[:-1] + b"}\n",
            log.replace(b'"b"', b'"x"') + b"0123",
        ):
            disk = SimDisk({"store.log": damaged})
            with self.assertRaises(CorruptStore):
                Store(disk)
            self.assertEqual(disk.contents(), {"store.log": damaged})

    def test_a_refused_put_has_no_effect(self):
        files = self.files(put("a", 1))
        for at in (1, 2):
            disk = SimDisk(files)
            store = Store(disk)
            disk.refuse_at = disk.steps + at
            with self.assertRaises(OSError):
                store.put("b", 2)
            self.assertEqual(store.items(), [("a", 1)])
            self.assertEqual(Store(disk).items(), [("a", 1)])
