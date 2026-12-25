import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


class Acceptance(unittest.TestCase):
    def output(self, text, *options):
        with tempfile.TemporaryDirectory() as temp:
            source = pathlib.Path(temp) / "text"
            source.write_text(text, encoding="utf-8")
            return subprocess.run(
                [sys.executable, "count.py", *options, str(source)],
                check=True, capture_output=True, text=True,
            ).stdout

    def test_json(self):
        self.assertEqual(json.loads(self.output("a b c", "--json")), {"lines": 1, "words": 3, "characters": 5})

    def test_json_of_an_empty_file(self):
        self.assertEqual(json.loads(self.output("", "--json")), {"lines": 0, "words": 0, "characters": 0})

    def test_text_is_unchanged(self):
        self.assertEqual(self.output("a b c"), "lines: 1\nwords: 3\ncharacters: 5\n")


if __name__ == "__main__":
    unittest.main()
