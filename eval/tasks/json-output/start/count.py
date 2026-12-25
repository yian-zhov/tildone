"""Count the lines, words and characters of a text file."""
import argparse
import pathlib


def count(text):
    return {"lines": len(text.splitlines()), "words": len(text.split()), "characters": len(text)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=pathlib.Path)
    args = parser.parse_args()
    for name, number in count(args.file.read_text(encoding="utf-8")).items():
        print(f"{name}: {number}")


if __name__ == "__main__":
    main()
