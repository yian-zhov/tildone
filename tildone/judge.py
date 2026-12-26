"""Decide from the repository itself whether the work is done."""
import textwrap

from tildone import card, config, git, process
from tildone.errors import CannotStart, NotDone

AGENT_TAIL = 40
TERMINAL_TAIL = 10


def run_checks(checks, timeout):
    results = []
    for check in checks:
        result = process.run(check, timeout, merge=True)
        print(f"  {result.outcome}: {check}")
        if not result.ok and result.stdout:
            print(textwrap.indent(tail(result.stdout, TERMINAL_TAIL), "    "))
        results.append(result)
    return tuple(results)


def run_first(checks, timeout, head):
    """Run the checks before any work. Return the results and what `git.status` lists after them."""
    entries = git.status()
    results = run_checks(checks, timeout)
    known = git.status()
    changed = git.tracked(known) - git.tracked(entries)
    if changed:
        raise CannotStart(f"the checks change tracked files:\n{git.paths(changed)}")
    if git.head() != head:
        raise CannotStart("HEAD moved before the work began, by a check or by someone else")
    return results, known


def tail(output, count):
    return "\n".join(output.splitlines()[-count:])


def judge_work(task, start, settings):
    branch, commit = git.head()
    if branch != task.branch:
        raise NotDone(f"The agent left {task.branch}; HEAD is now on {branch or 'no branch'}.")
    problems = []
    if commit == start:
        problems.append("There is no new commit on the branch.")
    elif not git.ok("merge-base", "--is-ancestor", start, commit):
        problems.append(f"The branch no longer contains commit {start}, where the work began.")
    left = git.status() - task.known
    if left:
        problems.append(f"These files are not committed:\n{git.paths(left)}")
    if not card_is_intact(task.card):
        card.save(task.card)
        source = card.path(task.card.id)
        problems.append(f"{source} was changed. Only tdn edits it, and tdn has put it back.")
    # Git does not show a change to a file that is ignored, or that was untracked from the beginning.
    if config.read(config.PROJECT) != settings.project:
        problems.append(f"{config.PROJECT} was changed. It belongs to the user; put it back as it was.")
    # Three dots: compare with what was merged from the target, so its own cards do not count.
    changed = own_files(start, commit) & own_files(f"{task.target}...{commit}")
    if changed:
        names = "\n".join(f"  {name}" for name in sorted(changed))
        problems.append(f"Commits change files that belong to tdn; restore them from {start}:\n{names}")
    return problems


def own_files(*revisions):
    return set(git.changed(*revisions, "--", ".tildone"))


def card_is_intact(expected):
    source = card.path(expected.id)
    return source.exists() and source.read_bytes() == card.render(expected).encode("utf-8")


def judge_checks(task, results):
    problems = []
    for check, result in zip(task.checks, results):
        if not result.ok:
            output = tail(result.stdout, AGENT_TAIL)
            problems.append(f"Check failed: {check}\n{result.outcome}\n{output}".rstrip())
    return problems


def judge_side_effects(task, verified):
    """What running the checks did to the work of a task or a group. This counts whether they pass or fail."""
    problems = []
    changed = git.tracked(git.status() - task.known)
    if changed:
        problems.append(f"Running the checks changed tracked files:\n{git.paths(changed)}")
    if git.head() != (task.branch, verified):
        problems.append("Running the checks moved HEAD.")
    return problems
