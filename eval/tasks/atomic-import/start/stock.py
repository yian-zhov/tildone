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


def import_file(store, path):
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            stock = load(store)
            stock[row["item"]] = int(row["quantity"])
            save(store, stock)
    return 0


def main(args):
    if len(args) != 3 or args[1] != "import":
        print(__doc__, file=sys.stderr)
        return 2
    return import_file(pathlib.Path(args[0]), args[2])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
