"""Show a bug before it is fixed: what counts, who confirms it, and which files it freezes."""
from dataclasses import dataclass

from tildone import git
from tildone.errors import CannotContinue, CannotStart
from tildone.judge import AGENT_TAIL, tail
from tildone.terminal import confirmed

CHANGES = {"A": "added", "D": "deleted"}


@dataclass(frozen=True)
class Reproduction:
    commit: str
    failed: tuple  # (check, process.Result) for each check that showed the bug
    files: tuple  # (how it changed, path) for each frozen file


def from_command(command, expected, checks, before, base):
    """The reproduction for `--repro`: the user's own command, judged by its result before any work."""
    result = before[checks.index(command)]
    if result.ok or result.timed_out:
        raise CannotStart(f"--repro must fail before any work, but the result is {result.outcome}: {command}")
    if lacks(expected, result):
        raise CannotStart(f'the output does not contain the expected text "{expected}": {command}')
    found = Reproduction(base, ((command, result),), ())
    if not is_confirmed(found, expected):
        raise CannotStart("the failure is not confirmed as the bug")
    return found


def from_commit(task, commit, results):
    """What the agent committed, with the checks that passed before any work and fail now."""
    rows = zip(task.card.done_when, task.before, results)
    failed = tuple((check, new) for check, old, new in rows if old.ok and not new.ok)
    changes = git.changes(f"{task.target}...{commit}", "--", ".", ":(exclude).tildone")
    return Reproduction(commit, failed, tuple((CHANGES.get(how, "changed"), path) for how, path in changes))


def judge(found, expected):
    problems = []
    if not found.failed:
        problems.append("No check that passed before any work fails now, so nothing shows the bug.")
    if not found.files:
        problems.append("The commits change no file, so a check that fails now does not show the bug.")
    for check, result in found.failed:
        if result.timed_out:
            reason = "A timeout does not show the bug; a test for a hang needs its own, shorter limit"
        elif lacks(expected, result):
            reason = f'This failure does not contain the expected text "{expected}"'
        else:
            continue
        problems.append(f"{reason}: {check}\n{result.outcome}\n{tail(result.stdout, AGENT_TAIL)}".rstrip())
    return problems


def lacks(expected, result):
    return expected is not None and expected not in result.stdout


def is_confirmed(found, expected):
    """Ask the user, unless the expected text has answered. The output of each check is already on the terminal."""
    print("These checks fail and should show the bug:")
    for check, _ in found.failed:
        print(f"  {check}")
    if found.files:
        print("The reproduction changes these files. They are frozen when it is confirmed:")
        for how, path in found.files:
            print(f"  {how}: {path}")
    if expected is not None:
        print(f"The output contains the expected text: {expected}")
        return True
    return confirmed("Do all of these failures show the bug?")


def check_target(task):
    """Stop if the target changed a frozen file: neither its version nor the frozen one can be delivered."""
    found = task.reproduction
    if found is None:
        return
    names = changed_files(found, f"{found.commit}...{task.target}")
    if names:
        raise CannotContinue(
            f"{task.target} changed files that the reproduction froze:\n{names}\n"
            f"Start a new task from {task.target} as it is now."
        )


def judge_files(found, commit):
    names = changed_files(found, found.commit, commit)
    if not names:
        return []
    return [
        f"Frozen files must stay as they are in {found.commit}. Restore them, and fix the bug elsewhere:\n{names}"
    ]


def changed_files(found, *revisions):
    changed = {path for _, path in git.changes(*revisions)}
    return "\n".join(f"  {path}" for _, path in found.files if path in changed)
