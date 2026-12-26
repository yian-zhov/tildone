import re

SHELLS = {"bash", "sh", "zsh", "dash"}
WRAPPERS = {"builtin", "caffeinate", "command", "env", "exec", "nice", "nohup", "setsid"}
TIMEOUTS = {"timeout", "gtimeout"}
ASSIGNMENT = re.compile(r"\w+\+?=.*", re.S)
ZERO = re.compile(r"[0.]+[smhd]?")


def unwrap(words):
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
    while words and words[0].startswith("-"):
        words = words[2 if words[0] in with_value else 1:]
    return words


def shell_text(command):
    words, _ = unwrap(command.words)
    if not words or words[0] not in SHELLS:
        return None
    given = False
    words = iter(words[1:])
    for word in words:
        if re.fullmatch(r"[-+][A-Za-z]+", word):
            given = given or "c" in word
            if "o" in word:
                next(words, None)
        elif not word.startswith("-"):
            return word if given else None
    return command.stdin
