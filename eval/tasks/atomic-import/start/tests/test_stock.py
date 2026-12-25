import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


class ImportTest(unittest.TestCase):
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

    def test_good_file(self):
        self.store.write_text('{"nut": 1, "screw": 2}')
        self.assertEqual(self.run_import("nut,5", "bolt,0").returncode, 0)
        self.assertEqual(self.stock(), {"nut": 5, "screw": 2, "bolt": 0})

    def test_a_bad_line_changes_nothing(self):
        self.store.write_text('{"nut": 1}')
        result = self.run_import("nut,5", "bolt,many")
        self.assertEqual(result.returncode, 1)
        self.assertIn("line 3: ", result.stderr)
        self.assertEqual(self.stock(), {"nut": 1})
