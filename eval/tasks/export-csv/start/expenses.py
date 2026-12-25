"""A small expense book kept in a JSON file."""
import json
import pathlib


def load(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def total(expenses):
    return sum(expense["cents"] for expense in expenses if not expense["void"])
