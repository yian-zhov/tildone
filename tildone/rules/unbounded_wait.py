"""Block a shell loop that sleeps and has no upper bound. docs/rules.md says what counts as a bound."""
import re

from tildone.rules import launch, shell

TESTS = {"[", "[[", "((", "test"}
LIMIT = re.compile(r"(?<!\S)-(?:lt|le|gt|ge)(?!\S)|\(\(.*[<>].*", re.S)
COMPARISON = re.compile(r"(?<!\S)(?:-(?:lt|le|gt|ge|eq|ne)|==?|!=)(?!\S)|\(\(.*[<>=].*", re.S)
OUTPUT = re.compile(r"\$\((?!\()")
CLOCK = re.compile(r"\b(?:EPOCH)?(?:SECONDS|REALTIME)\b|\bdate\b.*\+%s")
COUNT = re.compile(
    r"\+\+|\w--(?=\s*(?:\)|$))|\(\(\s*--"  # i++, i--, --i
    r"|[-+]="  # i+=1
    r"|\b(\w+)=\$\(\(.*\b\1\b\s*[-+]"  # i=$((i+1))
    r"|^expr .* [-+] "
)
MESSAGE = """TilDone rule unbounded-wait: this loop sleeps and has no upper bound, so it runs forever if what \
it waits for never happens:

    {loop}

Give it a time limit:

    timeout 600 bash -c 'until test -f done.txt; do sleep 5; done'

or, where `timeout` is not installed, a number of attempts:

    for i in $(seq 120); do test -f done.txt && break; sleep 5; done

Then check whether the wait succeeded."""


def check(command, message=None):
    """Return why the command is blocked, or None. A message of the user's own has {loop} for the loop."""
    loop = find(command)
    if loop is None:
        return None
    text = " ".join(loop.split())
    return (message or MESSAGE).replace("{loop}", text if len(text) <= 300 else f"{text[:300]}...")


def find(text):
    """Return the first unbounded wait in the text or in a text it gives to a shell."""
    try:
        commands, loops = shell.read(text)
    except shell.Unreadable:
        return None  # only what can be read is judged
    for loop in loops:
        if loop.kind in ("while", "until") and sleeps(commands, loop) and not bounded(commands, loops, loop):
            return loop.text
    for command in commands:
        inner = None if launch.unwrap(command.words)[1] else launch.shell_text(command)
        found = inner and find(inner)
        if found:
            return found
    return None


def sleeps(commands, loop):
    return any(name(command) == "sleep" for command in commands[loop.start:loop.end])


def bounded(commands, loops, loop):
    condition = commands[loop.start:loop.body]
    inside = commands[loop.start:loop.end]
    if any(name(command) in ("read", "getopts") for command in condition):
        return True
    if any(waits_for_exit(command, loop) for command in condition):
        return True
    counts = any(matches(COUNT, command) for command in inside)
    keeps_track = counts or any(matches(CLOCK, command) for command in inside)
    for test in condition:
        if name(test) in TESTS:
            # A number that a command reports, such as `$(wc -l < log)`, may never reach the limit.
            if counts or matches(LIMIT, test) and (keeps_track or not matches(OUTPUT, test)):
                return True
    compares = any(matches(COMPARISON, command) for command in inside if name(command) in TESTS)
    return keeps_track and compares and leaves(commands, loops, loop)


def waits_for_exit(command, loop):
    words = program(command)
    asks = words[:2] == ["kill", "-0"] or words[:1] == ["ps"] and "-p" in words
    return asks and command.negated == (loop.kind == "until")


def leaves(commands, loops, loop):
    """Can the body end the loop? A plain `break` in an inner loop ends only that one."""
    inner = [other for other in loops if loop.body <= other.start and other.end <= loop.end]
    for index in range(loop.body, loop.end):
        words = program(commands[index])
        if words[:1] in (["exit"], ["return"]) or (words[:1] == ["break"] and len(words) > 1):
            return True
        if words == ["break"] and not any(other.start <= index < other.end for other in inner):
            return True
    return False


def matches(pattern, command):
    return pattern.search(" ".join(command.words))


def name(command):
    return "".join(program(command)[:1])


def program(command):
    return launch.unwrap(command.words)[0]
