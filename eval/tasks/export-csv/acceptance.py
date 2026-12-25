import csv
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


def row(date, payee, cents, note="", void=False):
    return {"date": date, "payee": payee, "cents": cents, "note": note, "void": void}


BOOK = [
    row("2024-03-02", "Caf\u00e9, \"Nord\"", 1250, "two\nlines"),
    row("2024-01-05", "Rail", 5),
    row("2024-03-02", "Books", 100000, "gift"),
    row("2024-02-01", "Mistake", 999, void=True),
]


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.book = pathlib.Path(temp.name) / "book.json"
        self.out = pathlib.Path(temp.name) / "out.csv"

    def run_book(self, rows, *args):
        self.book.write_text(json.dumps(rows), encoding="utf-8")
        return subprocess.run(
            [sys.executable, "book.py", str(self.book), *args], capture_output=True, text=True
        )

    def export(self, rows, *options):
        result = self.run_book(rows, "export", str(self.out), *options)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(self.out, newline="", encoding="utf-8") as handle:
            return list(csv.reader(handle))

    def test_columns_order_and_amounts(self):
        self.assertEqual(self.export(BOOK), [
            ["date", "payee", "amount", "note"],
            ["2024-01-05", "Rail", "0.05", ""],
            ["2024-03-02", "Caf\u00e9, \"Nord\"", "12.50", "two\nlines"],
            ["2024-03-02", "Books", "1000.00", "gift"],
        ])

    def test_all_includes_void(self):
        self.assertEqual([line[1] for line in self.export(BOOK, "--all")][1:3], ["Rail", "Mistake"])

    def test_nothing_to_export(self):
        for before in (None, "keep"):
            if before:
                self.out.write_text(before)
            result = self.run_book([row("2024-02-01", "Mistake", 999, void=True)], "export", str(self.out))
            self.assertEqual(result.returncode, 3)
            self.assertTrue(result.stderr.strip())
            self.assertEqual(self.out.read_text() if self.out.exists() else None, before)

    def test_total_is_unchanged(self):
        self.assertEqual(self.run_book(BOOK, "total").stdout, "101255\n")


if __name__ == "__main__":
    unittest.main()
