"""The Git commands tdn needs. They run in the current directory."""
import subprocess

from tildone import process


class GitError(Exception):
    pass


def call(args, accepted, apart=False):
    command = ["git", "-c", "core.quotePath=false", *args]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, start_new_session=apart)
    if result.returncode not in accepted:
        output = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
        raise GitError(f"git {args[0]} failed: {output}")
    return result


def run(*args):
    return call(args, (0,)).stdout.decode("utf-8", "replace").rstrip("\n")


def run_whole(*args):
    """As `run`, but neither a signal to tdn nor one from the terminal cuts it short in the middle of the files."""
    with process.undisturbed():
        call(args, (0,), apart=True)


def ok(*args):
    """Ask Git a yes/no question: exit 0 is yes, exit 1 is no, anything else is an error."""
    return call(args, (0, 1)).returncode == 0


def is_branch(name):
    return ok("show-ref", "--verify", "--quiet", f"refs/heads/{name}")


def head():
    """The current branch, empty when detached, and the current commit."""
    return run("branch", "--show-current"), run("rev-parse", "HEAD")


def status():
    """Uncommitted and untracked paths, each after its two-letter state."""
    listed = run("status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames")
    return frozenset(entry for entry in listed.split("\0") if entry)


def changes(*args):
    """The files that `git diff` names for these arguments, each after the letter for its change."""
    listed = run("diff", "--name-status", "--no-renames", *args)
    return [tuple(line.split("\t", 1)) for line in listed.split("\n") if line]


def changed(*args):
    return [path for _, path in changes(*args)]


def tracked(entries):
    return frozenset(entry for entry in entries if not entry.startswith("??"))


def paths(entries):
    return "\n".join(f"  {path}" for path in sorted(entry[3:] for entry in entries))
