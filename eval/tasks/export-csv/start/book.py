"""Usage: python3 book.py FILE total"""
import argparse
import sys

import expenses


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("total", help="print the total in cents")
    args = parser.parse_args()
    print(expenses.total(expenses.load(args.file)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
