#!/usr/bin/env python3
"""Refuse text in a non-Latin script or with full-width characters.

    check_english.py files            every tracked or untracked, non-ignored file
    check_english.py staged           the staged content of changed files
    check_english.py message <file>   one commit message
    check_english.py log <range>      the commit messages of a revision range

Exit 0: clean. Exit 1: findings, one per line. Exit 2: the check could not run.
Tests that need such text write it as escapes, for example "\\u4e2d".
"""
import subprocess
import sys
import unicodedata


def is_refused(char):
    if char.isascii():
        return False
    if unicodedata.category(char).startswith("L"):
        return "LATIN" not in unicodedata.name(char, "") or "FULLWIDTH" in unicodedata.name(char, "")
    # Full-width punctuation. Emoji are wide too, but they are symbols (S*), not a language.
    return (
        unicodedata.east_asian_width(char) in "WF"
        and not unicodedata.category(char).startswith("S")
    )


def findings(label, text):
    for number, line in enumerate(text.splitlines(), 1):
        for column, char in enumerate(line, 1):
            if is_refused(char):
                yield f"{label}:{number}:{column}: U+{ord(char):04X} is not English text"
                break


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def names(output):
    return [name.decode("utf-8") for name in output.split(b"\0") if name]


def scan(paths, read):
    for path in paths:
        yield from findings(f"path {path!a}", path)
        data = read(path)
        if b"\0" not in data[:8000]:
            yield from findings(path, data.decode("utf-8"))


def read_file(path):
    with open(path, "rb") as handle:
        return handle.read()


def run(args):
    if args == ["files"]:
        root = git("rev-parse", "--show-toplevel").decode("utf-8").rstrip("\n")
        listed = git("-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
        deleted = set(names(git("-C", root, "ls-files", "-z", "--deleted")))
        paths = [path for path in names(listed) if path not in deleted]
        return list(scan(paths, lambda path: read_file(f"{root}/{path}")))
    if args == ["staged"]:
        changed = names(git("diff", "--cached", "--name-only", "-z", "--diff-filter=d"))
        return list(scan(changed, lambda path: git("show", f":{path}")))
    if len(args) == 2 and args[0] == "message":
        return list(findings("commit message", read_file(args[1]).decode("utf-8")))
    if len(args) == 2 and args[0] == "log":
        return list(findings("commit log", git("log", "--format=%B", args[1], "--").decode("utf-8")))
    raise ValueError(__doc__)


def main(args):
    try:
        found = run(args)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"check_english: {error}", file=sys.stderr)
        return 2
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
