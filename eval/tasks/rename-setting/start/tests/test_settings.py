import pathlib
import tempfile
import unittest

from fetch import fetch
from settings import load


class SettingsTest(unittest.TestCase):
    def from_file(self, text):
        with tempfile.TemporaryDirectory() as temp:
            source = pathlib.Path(temp) / "config.ini"
            source.write_text(f"[fetch]\n{text}\n", encoding="utf-8")
            return load(["--config", str(source)], {})["max_attempts"]

    def test_file(self):
        self.assertEqual(self.from_file("max_attempts = 5"), 5)

    def test_old_file(self):
        self.assertEqual(self.from_file("retries = 5"), 6)

    def test_command_line(self):
        self.assertEqual(load(["--max-attempts", "7"], {})["max_attempts"], 7)

    def test_fetch_stops_after_the_last_attempt(self):
        calls = []

        def fail(url):
            calls.append(url)
            raise OSError("down")

        with self.assertRaises(OSError):
            fetch(fail, {"url": "x", "max_attempts": 2})
        self.assertEqual(len(calls), 2)
