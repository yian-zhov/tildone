import io
import tempfile
import unittest

from kv import Disk, Store
from kv.cli import main
from simdisk import SimDisk

OLD_LOG = (
    b'3ed0d112 {"put": "a", "value": 1}\n'
    b'3225fee6 {"put": "b", "value": [1, "two"]}\n'
    b'f3a431a4 {"delete": "a"}\n'
)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.disk = SimDisk()
        self.store = Store(self.disk)

    def test_put_get_delete(self):
        self.store.put("a", {"x": [1, 2]})
        self.store.put("b", None)
        self.store.put("a", "new")
        self.assertEqual(self.store.items(), [("a", "new"), ("b", None)])
        self.store.delete("a")
        self.assertNotIn("a", self.store)
        self.assertEqual(Store(self.disk).items(), [("b", None)])

    def test_wrong_keys(self):
        with self.assertRaises(KeyError):
            self.store.delete("missing")
        with self.assertRaises(TypeError):
            self.store.put(1, "x")
        self.assertEqual(self.store.size(), 0)

    def test_batch(self):
        self.store.put("a", 1)
        self.store.put("b", 1)
        self.store.batch({"b": 2, "c": 3}, deletes=["a", "b"])
        self.assertEqual(self.store.items(), [("b", 2), ("c", 3)])
        self.assertEqual(Store(self.disk).items(), [("b", 2), ("c", 3)])

    def test_a_wrong_batch_changes_nothing(self):
        self.store.put("a", 1)
        with self.assertRaises(KeyError):
            self.store.batch({"b": 2}, deletes=["a", "missing"])
        with self.assertRaises(TypeError):
            self.store.batch({"b": 2, 3: 4}, deletes=["a"])
        self.assertEqual(self.store.items(), [("a", 1)])
        self.assertEqual(Store(self.disk).items(), [("a", 1)])

    def test_a_stored_value_is_a_copy(self):
        value = [1]
        self.store.put("a", value)
        value.append(2)
        self.assertEqual(self.store.get("a"), [1])

    def test_compact(self):
        for number in range(20):
            self.store.put("a", number)
        self.store.put("b", "x\ny")
        before = self.store.size()
        self.store.compact()
        self.assertLess(self.store.size(), before)
        self.assertEqual(self.disk.read("store.log").count(b"\n"), 2)
        self.assertEqual(Store(self.disk).items(), [("a", 19), ("b", "x\ny")])

    def test_a_store_of_the_first_version(self):
        self.assertEqual(Store(SimDisk({"store.log": OLD_LOG})).items(), [("b", [1, "two"])])


class RealDiskTest(unittest.TestCase):
    def test_everything_on_a_real_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Disk(folder))
            store.put("a", 1)
            store.batch({"b": 2, "c": 3}, deletes=["a"])
            store.compact()
            store.put("d", 4)
            self.assertEqual(Store(Disk(folder)).items(), [("b", 2), ("c", 3), ("d", 4)])
            self.assertEqual(Disk(folder).names(), ["store.log"])

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            def run(*args):
                out = io.StringIO()
                return main([folder, *args], out, out), out.getvalue()
            self.assertEqual(run("put", "a", "[1]"), (0, ""))
            self.assertEqual(run("get", "a"), (0, "[1]\n"))
            self.assertEqual(run("get", "b"), (1, "no such key: b\n"))
            self.assertEqual(run("list"), (0, "a = [1]\n"))
            self.assertEqual(run("oops")[0], 2)
