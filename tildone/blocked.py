"""The outbound commands that were blocked while the agent worked, one JSON text on each line of a file.

The hook writes the file and tdn reads it. It can hold secrets, so `work.kept_open` deletes it when the work
stops, and also before the work begins, because a tdn that was killed leaves it behind.
"""
import json
import os
import shlex

from tildone import approval

NOTE = "The agent tried these commands, which change something outside this computer and are not approved:"


def record(path, commands):
    """Add the commands. Calls can overlap, so each one writes all of its lines at once."""
    data = "".join(json.dumps(command) + "\n" for command in commands)
    handle = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(handle, data.encode("ascii"))
    finally:
        os.close(handle)


def read(path):
    """Return each command once, in the order of the first attempts."""
    if not path.exists():
        return ()
    return tuple(dict.fromkeys(json.loads(line) for line in path.read_text(encoding="ascii").splitlines()))


def note(commands):
    return "\n".join([NOTE, *(f"  {visible(command)}" for command in commands)])


def visible(text):
    """Show what a terminal would hide or obey, such as a line break or an escape sequence, as Python writes it."""
    return "".join(char if char.isprintable() else repr(char)[1:-1] for char in text)


def options(commands):
    """The `--allow` options that approve the commands, as far as they can be approved."""
    return "".join(f" --allow {shlex.quote(command)}" for command in commands if approval.problem(command) is None)
