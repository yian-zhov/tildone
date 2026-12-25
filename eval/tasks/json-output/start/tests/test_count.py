import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


class CountTest(unittest.TestCase):
    def output(self, *options):
        with tempfile.TemporaryDirectory() as temp:
            source = pathlib.Path(temp) / "text"
            source.write_text("one two\nthree\n", encoding="utf-8")
            return subprocess.run(
                [sys.executable, "count.py", str(source), *options],
                check=True, capture_output=True, text=True,
            ).stdout

    def test_text(self):
        self.assertEqual(self.output(), "lines: 2\nwords: 3\ncharacters: 14\n")

    def test_json(self):
        self.assertEqual(json.loads(self.output("--json")), {"lines": 2, "words": 3, "characters": 14})
