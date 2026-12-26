"""What a command really starts: the program behind `env` or `timeout`, and the text that it gives to a shell."""
import re

SHELLS = {"bash", "sh", "zsh", "dash"}
WRAPPERS = {"builtin", "caffeinate", "command", "env", "exec", "nice", "nohup", "setsid"}
TIMEOUTS = {"timeout", "gtimeout"}
ASSIGNMENT = re.compile(r"\w+\+?=.*", re.S)
ZERO = re.compile(r"[0.]+[smhd]?")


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
    """Return the text that the command makes a shell run, `bash -c TEXT` or a heredoc, and None without one."""
    words, _ = unwrap(command.words)
    if not words or words[0] not in SHELLS:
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
