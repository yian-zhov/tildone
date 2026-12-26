import json
import os
import shlex

from tildone import approval

NOTE = "The agent tried these commands, which change something outside this computer and are not approved:"


def record(path, commands):
    data = "".join(json.dumps(command) + "\n" for command in commands)
    handle = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        # External: Claude Code can run several hooks at the same time, so one write holds all lines.
        os.write(handle, data.encode("ascii"))
    finally:
        os.close(handle)


def read(path):
    if not path.exists():
        return ()
    return tuple(dict.fromkeys(json.loads(line) for line in path.read_text(encoding="ascii").splitlines()))


def note(commands):
    return "\n".join([NOTE, *(f"  {visible(command)}" for command in commands)])


def visible(text):
    return "".join(char if char.isprintable() else repr(char)[1:-1] for char in text)


def options(commands):
    return "".join(f" --allow {shlex.quote(command)}" for command in commands if approval.problem(command) is None)
