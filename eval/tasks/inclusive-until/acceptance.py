import os
import sys
import unittest

sys.path.insert(0, os.getcwd())

from billing import invoice
from report import report

RECORDS = [
    {"date": "2024-04-30", "hours": 1, "rate": 10},
    {"date": "2024-05-01", "hours": 2, "rate": 10},
    {"date": "2024-05-31", "hours": 4, "rate": 10},
    {"date": "2024-06-01", "hours": 8, "rate": 10},
]


class Acceptance(unittest.TestCase):
    def test_report_includes_the_last_day(self):
        self.assertEqual(
            report(RECORDS, "2024-05-01", "2024-05-31"), "2024-05-01  2\n2024-05-31  4\ntotal  6"
        )

    def test_report_of_one_day(self):
        self.assertEqual(report(RECORDS, "2024-05-31", "2024-05-31"), "2024-05-31  4\ntotal  4")

    def test_a_day_is_billed_only_once(self):
        self.assertEqual(invoice(RECORDS, "2024-05-01", "2024-06-01"), 60)
        self.assertEqual(invoice(RECORDS, "2024-06-01", "2024-07-01"), 80)


if __name__ == "__main__":
    unittest.main()
