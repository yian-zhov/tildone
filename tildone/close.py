"""Open and close a task: its card, its receipt and its branch."""
import datetime
from dataclasses import replace

from tildone import card, git, receipt, state
from tildone.errors import NotDone


def own_paths(task):
    return [str(card.path(task.card.id)), str(receipt.path(task.card.id))]


def subject(task, verb):
    return f"chore: {verb} task {task.card.id}"


def commit(task, verb, paths):
    if not task.private:
        git.run("add", "--", *paths)
        git.run("commit", "--quiet", "-m", subject(task, verb), "--", *paths)


def start(task):
    """Commit the active card and return the commit where the work begins."""
    card.save(task.card)
    commit(task, "start", own_paths(task)[:1])
    return git.head()[1]


def close(task, verified, after, settings):
    check_target(task, verified)
    text = receipt.render(
        task, verified, after, settings,
        finished=datetime.datetime.now(datetime.timezone.utc),
        changed=git.changed(task.target, verified, "--", ".", ":(exclude).tildone"),
    )
    try:
        card.save(replace(task.card, status="done"))
        source = receipt.path(task.card.id)
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(text, encoding="utf-8")
        commit(task, "close", own_paths(task))
        # Fetching from the repository itself moves the branch only if that is a fast-forward.
        git.run("fetch", "--quiet", ".", f"refs/heads/{task.branch}:refs/heads/{task.target}")
    except (git.GitError, OSError, KeyboardInterrupt):
        # A commit hook can refuse, or the target can move just now: the task is then not closed.
        reopen(task)
        raise


def check_target(task, verified):
    """The checks count only if they ran on a tree that holds everything the target has."""
    target = f"refs/heads/{task.target}"
    if not git.ok("merge-base", "--is-ancestor", task.base, target):
        raise NotDone(
            f"The checks pass, but {task.target} no longer contains {task.base}, where the task began. "
            "tdn does not deliver to a rewritten branch."
        )
    if not git.ok("merge-base", "--is-ancestor", target, verified):
        raise NotDone(
            f"The checks pass, but {task.target} moved, and they did not run on its new commits. "
            f"On {task.branch}, run `git merge {task.target}` and then resume."
        )


def reopen(task):
    """Undo a close that was not delivered, whether it stopped before or after its commit."""
    paths = own_paths(task)
    if git.run("log", "-1", "--format=%s") == subject(task, "close"):
        if set(git.changed("HEAD^", "HEAD")) <= set(paths):
            git.run("reset", "--quiet", "HEAD^")
    git.run("reset", "--quiet", "--", *paths)
    source = receipt.path(task.card.id)
    if git.run("ls-files", "--", str(source)):
        git.run("checkout", "--quiet", "--", str(source))
    else:
        source.unlink(missing_ok=True)
    card.save(task.card)


def clean_up(task):
    print(f"Done. {task.target} has the work. Receipt: {receipt.path(task.card.id)}")
    if git.head()[0] == task.branch:
        git.run("switch", "--quiet", task.target)
    git.run("branch", "--quiet", "-D", task.branch)
    state.delete(task)
