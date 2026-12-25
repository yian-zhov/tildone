"""Usage: python3 -m sitegen.cli [--full] [ROOT]"""
import argparse
import sys

from sitegen.build import build
from sitegen.errors import BuildError


def main(args, out=sys.stdout, err=sys.stderr):
    parser = argparse.ArgumentParser(prog="sitegen", description="Build a static site.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--full", action="store_true", help="render all pages, also those that did not change")
    options = parser.parse_args(args)
    try:
        report = build(options.root, options.full)
    except BuildError as problem:
        print(f"sitegen: {problem}", file=err)
        return 1
    counts = f"{len(report.rendered)} rendered, {len(report.kept)} kept, {len(report.removed)} removed"
    print(counts, file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
