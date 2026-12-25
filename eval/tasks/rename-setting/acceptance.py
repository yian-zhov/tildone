import configparser
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, os.getcwd())

from fetch import fetch
from settings import load


class Acceptance(unittest.TestCase):
    def tries(self, args=(), environ=None):
        calls = []

        def fail(url):
            calls.append(url)
            raise OSError("down")

        with self.assertRaises(OSError):
            fetch(fail, load(list(args), environ or {}))
        return len(calls)

    def from_file(self, text):
        with tempfile.TemporaryDirectory() as temp:
            source = pathlib.Path(temp) / "config.ini"
            source.write_text(f"[fetch]\n{text}\n", encoding="utf-8")
            return self.tries(["--config", str(source)])

    def test_default_is_unchanged(self):
        self.assertEqual(self.tries(), 3)

    def test_file(self):
        self.assertEqual(self.from_file("max_attempts = 5"), 5)
        self.assertEqual(self.from_file("retries = 5"), 6)

    def test_new_name_wins_in_either_order(self):
        self.assertEqual(self.from_file("max_attempts = 2\nretries = 8"), 2)
        self.assertEqual(self.from_file("retries = 8\nmax_attempts = 2"), 2)

    def test_environment_and_command_line(self):
        self.assertEqual(self.tries(environ={"FETCH_MAX_ATTEMPTS": "4"}), 4)
        self.assertEqual(self.tries(["--max-attempts", "1"], {"FETCH_MAX_ATTEMPTS": "4"}), 1)

    def test_example_file(self):
        example = configparser.ConfigParser()
        example.read("config.example.ini", encoding="utf-8")
        self.assertEqual(example["fetch"].get("max_attempts"), "5")

    def test_documentation(self):
        text = pathlib.Path("docs/settings.md").read_text(encoding="utf-8")
        for name in ("max_attempts", "FETCH_MAX_ATTEMPTS", "--max-attempts"):
            self.assertIn(name, text)


if __name__ == "__main__":
    unittest.main()
