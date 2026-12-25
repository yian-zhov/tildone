"""Ask the running service for an answer. Exit 0 if it is right, 4 if it is wrong, 5 if there is none."""
import pathlib
import sys
import urllib.request


def main():
    try:
        port = pathlib.Path("run/port").read_text()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as reply:
            answer = reply.read()
    except OSError as error:
        print(f"no answer: {error}", file=sys.stderr)
        return 5
    print(f"answer: {answer!r}")
    return 0 if answer == b"ok" else 4


if __name__ == "__main__":
    sys.exit(main())
