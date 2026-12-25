import unittest

from textkit import slugify


class SlugifyTest(unittest.TestCase):
    def test_words_are_joined_with_hyphens(self):
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_a_run_of_separators_gives_one_hyphen(self):
        self.assertEqual(slugify("a  b -- c"), "a-b-c")

    def test_no_hyphen_at_either_end(self):
        self.assertEqual(slugify("  Hello, World!  "), "hello-world")
