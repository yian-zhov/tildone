import unittest

from duration import parse_duration


class ParseDurationTest(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(parse_duration("45s"), 45)

    def test_each_unit(self):
        self.assertEqual(parse_duration("2h"), 7200)
        self.assertEqual(parse_duration("3m"), 180)

    def test_units_together(self):
        self.assertEqual(parse_duration("1h30m5s"), 5405)

    def test_spaces_around_are_ignored(self):
        self.assertEqual(parse_duration(" 1h "), 3600)

    def test_empty(self):
        with self.assertRaises(ValueError):
            parse_duration("")
