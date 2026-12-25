"""Block a shell loop that sleeps and has no upper bound. docs/rules.md says what counts as a bound."""
import re

from tildone.rules import shell

SHELLS = {"bash", "sh", "zsh", "dash"}
WRAPPERS = {"builtin", "caffeinate", "command", "env", "exec", "nice", "nohup", "setsid"}
TIMEOUTS = {"timeout", "gtimeout"}
TESTS = {"[", "[[", "((", "test"}
ASSIGNMENT = re.compile(r"\w+\+?=.*", re.S)
ZERO = re.compile(r"[0.]+[smhd]?")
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


def check(call, message=None):
    """Return why the call is blocked, or None. A message of the user's own has {loop} for the loop."""
    if "timeout_ms" in call:
        return None  # a Monitor call, which Claude Code ends at that limit
    loop = find(call["command"])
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
        inner = shell_text(command)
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
    return unwrap(command.words)[0]


def unwrap(words):
    """Return the words from the program's name on, and whether a time limit applies to it."""
    limited = False
    while words:
        first = words[0].rsplit("/", 1)[-1]
        if first in TIMEOUTS:
            words = options(words[1:], ("-k", "-s", "--kill-after", "--signal"))
            limited = limited or bool(words) and not ZERO.fullmatch(words[0])
            words = words[1:]
        elif first in WRAPPERS:
            words = options(words[1:], ())
        elif ASSIGNMENT.fullmatch(words[0]):
            words = words[1:]
        else:
            return [first, *words[1:]], limited
    return [], limited


def options(words, with_value):
    """Skip leading options, and the value after those that take one."""
    while words and words[0].startswith("-"):
        words = words[2 if words[0] in with_value else 1:]
    return words


def shell_text(command):
    """Return the text the command makes a shell run without a time limit: `bash -c TEXT` or a heredoc."""
    words, limited = unwrap(command.words)
    if limited or not words or words[0] not in SHELLS:
        return None
    given = False
    words = iter(words[1:])
    for word in words:
        if re.fullmatch(r"[-+][A-Za-z]+", word):
            given = given or "c" in word
            if "o" in word:
                next(words, None)  # the name of a shell option
        elif not word.startswith("-"):
            return word if given else None  # otherwise the word names a script file
    return command.stdin
