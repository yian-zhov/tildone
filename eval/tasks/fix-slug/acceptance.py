import os
import sys
import unittest

sys.path.insert(0, os.getcwd())

from textkit import slugify


class Acceptance(unittest.TestCase):
    def test_runs_and_ends(self):
        for text, expected in (
            ("Hello World", "hello-world"),
            ("a  b -- c", "a-b-c"),
            ("  Hello, World!  ", "hello-world"),
            ("snake_case__name", "snake-case-name"),
            ("...2 + 2...", "2-2"),
        ):
            self.assertEqual(slugify(text), expected)


if __name__ == "__main__":
    unittest.main()
