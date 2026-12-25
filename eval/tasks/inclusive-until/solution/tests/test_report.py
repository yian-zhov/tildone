import unittest

from report import report

RECORDS = [
    {"date": "2024-05-01", "hours": 3, "rate": 10},
    {"date": "2024-05-02", "hours": 4, "rate": 10},
    {"date": "2024-05-31", "hours": 5, "rate": 10},
]


class ReportTest(unittest.TestCase):
    def test_only_the_period(self):
        self.assertEqual(report(RECORDS, "2024-05-02", "2024-05-30"), "2024-05-02  4\ntotal  4")

    def test_nothing_in_the_period(self):
        self.assertEqual(report(RECORDS, "2023-01-01", "2023-01-31"), "total  0")

    def test_the_last_day_is_included(self):
        self.assertEqual(report(RECORDS, "2024-05-02", "2024-05-31"), "2024-05-02  4\n2024-05-31  5\ntotal  9")
