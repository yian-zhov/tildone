import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = pathlib.Path(temp.name) / "stock.json"
        self.source = pathlib.Path(temp.name) / "in.csv"

    def run_import(self, *lines):
        self.source.write_text("\n".join(["item,quantity", *lines]) + "\n", encoding="utf-8")
        return subprocess.run(
            [sys.executable, "stock.py", str(self.store), "import", str(self.source)],
            capture_output=True, text=True,
        )

    def stock(self):
        return json.loads(self.store.read_text(encoding="utf-8"))

    def bad_lines(self, *lines):
        self.store.write_text('{"nut": 1}')
        result = self.run_import(*lines)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.stock(), {"nut": 1})
        return [line.split(":")[0] for line in result.stderr.splitlines() if line.startswith("line ")]

    def test_good_file(self):
        self.store.write_text('{"nut": 1, "screw": 2}')
        self.assertEqual(self.run_import("nut,5", "bolt,0").returncode, 0)
        self.assertEqual(self.stock(), {"nut": 5, "screw": 2, "bolt": 0})

    def test_every_bad_line_is_reported(self):
        self.assertEqual(self.bad_lines("bolt,many", "nut,5", ",3", "screw,-1"), ["line 2", "line 4", "line 5"])

    def test_each_kind_of_bad_line(self):
        for lines in (("a,1", ",2"), ("a,1", "b,"), ("a,1", "b,1.5"), ("a,1", "b,-1"), ("a,1", "a,2")):
            self.assertEqual(self.bad_lines(*lines), ["line 3"], lines)

    def test_no_store_is_created(self):
        self.assertEqual(self.run_import("a,x").returncode, 1)
        self.assertFalse(self.store.exists())


if __name__ == "__main__":
    unittest.main()
