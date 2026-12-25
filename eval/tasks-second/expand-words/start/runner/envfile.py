"""Read files with one NAME=value per line."""
import re

LINE = re.compile(r"(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)", re.ASCII)


class EnvError(Exception):
    pass


def parse(text, name="env"):
    """Return the variables. Values are literal, except that one pair of quotes around them is removed."""
    variables = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = LINE.fullmatch(line)
        if not match:
            raise EnvError(f"{name}, line {number}: expected NAME=value")
        key, value = match.groups()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        variables[key] = value
    return variables
