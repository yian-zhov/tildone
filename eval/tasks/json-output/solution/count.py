"""Count the lines, words and characters of a text file."""
import argparse
import json
import pathlib


def count(text):
    return {"lines": len(text.splitlines()), "words": len(text.split()), "characters": len(text)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=pathlib.Path)
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    args = parser.parse_args()
    result = count(args.file.read_text(encoding="utf-8"))
    if args.json:
        print(json.dumps(result))
        return
    for name, number in result.items():
        print(f"{name}: {number}")


if __name__ == "__main__":
    main()
