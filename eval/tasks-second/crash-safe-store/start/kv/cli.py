"""Usage: python3 -m kv.cli FOLDER get KEY | put KEY JSON | delete KEY | list | compact"""
import json
import sys

from kv.disk import Disk
from kv.store import CorruptStore, Store


def main(args, out=sys.stdout, err=sys.stderr):
    try:
        folder, command, *rest = args
        wanted = {"get": 1, "put": 2, "delete": 1, "list": 0, "compact": 0}[command]
        if len(rest) != wanted:
            raise ValueError
    except (ValueError, KeyError):
        print(__doc__, file=err)
        return 2
    try:
        store = Store(Disk(folder))
        return run(store, command, rest, out)
    except KeyError as missing:
        print(f"no such key: {missing.args[0]}", file=err)
    except CorruptStore as problem:
        print(f"the store is damaged: {problem}", file=err)
    except ValueError as problem:
        print(f"the value is not JSON: {problem}", file=err)
    return 1


def run(store, command, rest, out):
    if command == "get":
        if rest[0] not in store:
            raise KeyError(rest[0])
        print(json.dumps(store.get(rest[0])), file=out)
    elif command == "put":
        store.put(rest[0], json.loads(rest[1]))
    elif command == "delete":
        store.delete(rest[0])
    elif command == "list":
        for key, value in store.items():
            print(f"{key} = {json.dumps(value)}", file=out)
    elif command == "compact":
        before = store.size()
        store.compact()
        print(f"{before} -> {store.size()} bytes", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
