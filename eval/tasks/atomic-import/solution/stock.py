"""Usage: python3 stock.py STORE import FILE

STORE is a JSON object of quantities by item. FILE is CSV with the columns item and quantity.
"""
import csv
import json
import pathlib
import sys


def load(store):
    return json.loads(store.read_text(encoding="utf-8")) if store.exists() else {}


def save(store, stock):
    store.write_text(json.dumps(stock, indent=2, sort_keys=True), encoding="utf-8")


def problem(row, seen):
    item, quantity = row["item"], row["quantity"] or ""
    if not item:
        return "the item is empty"
    if item in seen:
        return f"{item} is listed twice"
    if not (quantity.isascii() and quantity.isdigit()):
        return f"{quantity!r} is not a whole number of at least 0"
    return None


def import_file(store, path):
    found, seen, problems = {}, set(), []
    with open(path, newline="", encoding="utf-8") as handle:
        for number, row in enumerate(csv.DictReader(handle), 2):
            reason = problem(row, seen)
            seen.add(row["item"])
            if reason:
                problems.append(f"line {number}: {reason}")
            else:
                found[row["item"]] = int(row["quantity"])
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    save(store, {**load(store), **found})
    return 0


def main(args):
    if len(args) != 3 or args[1] != "import":
        print(__doc__, file=sys.stderr)
        return 2
    return import_file(pathlib.Path(args[0]), args[2])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
