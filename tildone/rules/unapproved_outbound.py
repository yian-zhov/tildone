"""Block a command that changes something outside this computer. docs/rules.md says which ones.

Whether the user approved the call is decided in hook.py, because it depends on more than the command.
"""
import re

from tildone.rules import launch, shell

# Options that take the next word as their value.
GIT_VALUES = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
PUSH_VALUES = {"-o", "--push-option", "--receive-pack", "--exec", "--recurse-submodules"}
GH_VALUES = {"-R", "--repo", "--hostname"}
API_VALUES = {
    "-X", "--method", "-f", "--raw-field", "-F", "--field", "--input", "-H", "--header", "--hostname",
    "-q", "--jq", "-t", "--template", "-p", "--preview", "--cache",
}
GH_WRITES = {
    "pr": {"create", "new", "merge", "close", "comment", "edit", "review", "ready", "reopen", "lock", "unlock",
           "update-branch", "revert"},
    "issue": {"create", "new", "close", "comment", "edit", "reopen", "delete", "transfer", "pin", "unpin", "lock",
              "unlock", "develop"},
    "release": {"create", "new", "delete", "edit", "upload", "delete-asset"},
    "repo": {"create", "new", "delete", "edit", "rename", "archive", "unarchive", "fork", "sync", "deploy-key"},
    "workflow": {"run", "enable", "disable"},
    "run": {"rerun", "cancel", "delete"},
    "gist": {"create", "new", "edit", "delete", "rename"},
    "secret": {"set", "delete", "remove"},
    "variable": {"set", "delete", "remove"},
    "label": {"create", "edit", "delete", "clone"},
    "cache": {"delete"},
}
HELP = {"--help", "-h"}
SHORT_DRY_RUN = re.compile(r"-[A-Za-np-z]*n[A-Za-z]*")  # not after an `o`, whose value is the rest of the word
METHOD = re.compile(r"(?:-i*X=?|--method(?:=|$))(.*)", re.S)
FIELD = re.compile(r"-i*[fF].*|--(?:raw-)?field(?:=.*)?|--input(?:=.*)?", re.S)
WRITING = {"POST", "PUT", "PATCH", "DELETE"}
MESSAGE = """TilDone rule unapproved-outbound: this command changes something outside this computer, and the user \
did not approve it:

    {command}

"""
APPROVED = """These commands are approved. Run one alone, as the whole call, exactly as it is written here and from \
the root of the working tree:

    {approved}

"""
ADVICE = """Do not try to do the same in another form. Go on with the task without this command. If that is \
impossible, commit the work that you have and say which command is missing."""


def check(command, message=None, approved=()):
    """Return why the command is blocked, or None. A message of the user's own has {command} for what is blocked."""
    found = find(command)
    if not found:
        return None
    text = "; ".join(shorten(each) for each in found)
    if message is None:
        listed = APPROVED.replace("{approved}", "\n    ".join(approved)) if approved else ""
        return MESSAGE.replace("{command}", text) + listed + ADVICE
    return message.replace("{command}", text)


def shorten(text):
    text = " ".join(text.split())
    return text if len(text) <= 300 else f"{text[:300]}..."


def find(text):
    """Return each outbound command in the text and in the texts that it gives to a shell, as one can type it."""
    try:
        commands, _ = shell.read(text)
    except shell.Unreadable:
        return []  # only what can be read is judged
    found = []
    for command in commands:
        if is_outbound(launch.unwrap(command.words)[0]):
            found.append(command.text if command.stdin is None else f"{command.text}\n{command.stdin}")
        found += find(launch.shell_text(command) or "")
    return found


def is_outbound(words):
    if HELP.intersection(words):
        return False
    if words[:1] == ["git"]:
        verb, *args = launch.options(words[1:], GIT_VALUES) or [""]
        return verb == "push" and pushes(args)
    if words[:1] == ["gh"]:
        return writes_by_api(words[1:]) if plain(words[1:], GH_VALUES)[:1] == ["api"] else writes(words[1:])
    return False


def plain(words, with_value):
    """Return the words that are neither options nor the values of those in `with_value`."""
    result, rest = [], iter(words)
    for word in rest:
        if word in with_value:
            next(rest, None)
        elif not word.startswith("-"):
            result.append(word)
    return result


def pushes(args):
    """Is this a real push, to a remote that is not given as a path? What a remote's name stands for is not known."""
    if any(word == "--dry-run" or SHORT_DRY_RUN.fullmatch(word) for word in args):
        return False
    named = [word[len("--repo="):] for word in args if word.startswith("--repo=")]
    named += [value for word, value in zip(args, args[1:]) if word == "--repo"]
    remote = [*plain(args, PUSH_VALUES | {"--repo"})[:1], *named, ""][0]
    return not is_path(remote)


def is_path(remote):
    """Git's own distinction: in an address, a colon comes before the first slash."""
    before, slash, _ = remote.partition("/")
    return remote.startswith("file://") or remote in (".", "..") or bool(slash) and ":" not in before


def writes(words):
    group, action, *rest = [*plain(words, GH_VALUES), "", ""]
    if "--dry-run" in words or action not in GH_WRITES.get(group, ()):
        return False
    if action == "develop":
        return not {"-l", "--list"}.intersection(words)
    if action == "deploy-key":
        return rest[0] in ("add", "delete")
    if action == "sync":  # without a repository, it updates the one on this computer
        return len(plain(words, GH_VALUES | {"-b", "--branch", "-s", "--source"})) > 2
    return True


def writes_by_api(words):
    endpoint = "".join(plain(words, API_VALUES)[1:2]).strip("/")
    if endpoint == "graphql":
        return any(re.search(r"\bmutation\b", word) for word in words)
    if endpoint == "markdown":
        return False  # it only renders text
    for word, value in zip(words, [*words[1:], ""]):
        method = METHOD.fullmatch(word)
        if method:
            return (method.group(1) or value).upper() in WRITING
    return any(FIELD.fullmatch(word) for word in words)
