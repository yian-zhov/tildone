import unittest

from tildone import card
from tildone.card import Card, CardError

SAMPLE = """---
id: add-export
title: Add export: CSV first
status: open
deps:
- schema
done_when:
- test -f export.csv
- grep -q "a: b" export.csv
---

Add export: CSV first

---
A rule in the body is only text.
"""


class CardTest(unittest.TestCase):
    def test_parse_reads_every_field(self):
        self.assertEqual(
            card.parse(SAMPLE),
            Card(
                id="add-export",
                title="Add export: CSV first",
                status="open",
                deps=("schema",),
                done_when=("test -f export.csv", 'grep -q "a: b" export.csv'),
                body="Add export: CSV first\n\n---\nA rule in the body is only text.",
            ),
        )

    def test_round_trip(self):
        self.assertEqual(card.render(card.parse(SAMPLE)), SAMPLE)
        no_deps = Card("a", "\u4e2d\u6587", "done", (), ("true",), "\u4e2d\u6587")
        self.assertEqual(card.parse(card.render(no_deps)), no_deps)

    def test_an_invalid_card_names_the_field(self):
        cases = {
            "missing id": ("id: add-export\n", "", "id"),
            "missing title": ("title: Add export: CSV first\n", "", "title"),
            "missing status": ("status: open\n", "", "status"),
            "missing deps": ("deps:\n- schema\n", "", "deps"),
            "unknown field": ("status: open", "status: open\nowner: me", "owner"),
            "repeated field": ("status: open", "status: open\nstatus: done", "status"),
            "bad status": ("status: open", "status: finished", "status"),
            "bad id": ("id: add-export", "id: Add_Export", "id"),
            "bad dependency": ("- schema", "- ../schema", "deps"),
            "empty title": ("title: Add export: CSV first", "title:", "title"),
            "text after a list field": ("deps:", "deps: schema", "deps"),
            "item under a text field": ("status: open", "status: open\n- x", "status"),
        }
        for name, (old, new, field) in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(CardError, rf"\b{field}\b"):
                    card.parse(SAMPLE.replace(old, new, 1))

    def test_done_when_is_required_and_not_empty(self):
        head = "---\nid: a\ntitle: A\nstatus: open\ndeps:\n"
        for fields in ("", "done_when:\n"):
            with self.subTest(fields):
                with self.assertRaisesRegex(CardError, "done_when"):
                    card.parse(f"{head}{fields}---\n\nA\n")

    def test_the_fences_are_required(self):
        for text in ("", "id: a\n", SAMPLE.split("done_when")[0]):
            with self.subTest(text):
                with self.assertRaises(CardError):
                    card.parse(text)

    def test_a_check_must_fit_on_one_line(self):
        with self.assertRaisesRegex(CardError, "done_when"):
            Card("a", "A", "open", (), ("true\nfalse",), "A")

    def test_new_id(self):
        long = "add a very long description of the export feature for everyone"
        cases = [
            ("Add CSV export!", (), "add-csv-export"),
            ("Add CSV export!", ("add-csv-export",), "add-csv-export-2"),
            ("Add", ("add", "add-2"), "add-3"),
            ("\u4e2d\u6587", (), "task"),
            ("\u4e2d\u6587", ("task",), "task-2"),
            ("caf\u00e9", (), "cafe"),
        ]
        for title, taken, expected in cases:
            with self.subTest(ascii(title), taken=taken):
                self.assertEqual(card.new_id(title, taken), expected)
        first = card.new_id(long, ())
        second = card.new_id(long, (first,))
        self.assertLessEqual(len(first), 40)
        self.assertLessEqual(len(second), 40)
        self.assertTrue(second.endswith("-2"))


if __name__ == "__main__":
    unittest.main()
