"""Turn a command line into words."""
import re
import shlex

VARIABLE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")


class ExpansionError(Exception):
    """The line cannot be expanded. The message says why."""


def expand(line, variables, args=()):
    """Return the words of a line. docs/expansion.md has the rules."""
    try:
        words = shlex.split(line, comments=True)
    except ValueError as problem:
        raise ExpansionError(str(problem))
    return [VARIABLE.sub(lambda match: variables.get(match[1], ""), word) for word in words]
