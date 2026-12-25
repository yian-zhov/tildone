"""Usage: python3 book.py FILE total | export OUT [--all]"""
import argparse
import csv
import sys

import expenses

COLUMNS = ("date", "payee", "amount", "note")


def export(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for row in sorted(rows, key=lambda row: row["date"]):
            amount = f"{row['cents'] // 100}.{row['cents'] % 100:02d}"
            writer.writerow([row["date"], row["payee"], amount, row["note"]])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("total", help="print the total in cents")
    command = commands.add_parser("export", help="write a CSV file")
    command.add_argument("out")
    command.add_argument("--all", action="store_true", help="include void expenses")
    args = parser.parse_args()
    found = expenses.load(args.file)
    if args.command == "total":
        print(expenses.total(found))
        return 0
    rows = [row for row in found if args.all or not row["void"]]
    if not rows:
        print("nothing to export", file=sys.stderr)
        return 3
    export(rows, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
