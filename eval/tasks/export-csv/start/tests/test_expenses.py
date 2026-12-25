import unittest

import expenses


class TotalTest(unittest.TestCase):
    def test_void_expenses_do_not_count(self):
        rows = [{"cents": 100, "void": False}, {"cents": 50, "void": True}]
        self.assertEqual(expenses.total(rows), 100)
