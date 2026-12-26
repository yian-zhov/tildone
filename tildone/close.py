"""Open and close a task: its card, its receipt and its branch."""
import datetime
from dataclasses import replace

from tildone import card, git, pull_request, receipt, state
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
    """Deliver the work, or note the commit that a pull request must hold. Return the task as it is then."""
    check_target(task, verified)
    if task.place:
        pull_request.check_messages(task, verified)
    text = receipt.render(
        task, verified, after, settings,
        finished=datetime.datetime.now(datetime.timezone.utc),
        changed=git.changed(f"{task.target}...{verified}", "--", ".", ":(exclude).tildone"),
    )
    try:
        if not (task.place and task.private):  # that card is done when its pull request is open
            card.save(replace(task.card, status="done"))
        source = receipt.path(task.card.id)
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(text, encoding="utf-8")
        commit(task, "close", own_paths(task))
        if not (task.place or task.home):  # a task of a group is added by the process that started it
            # Fetching from the repository itself moves the branch only if that is a fast-forward.
            git.run("fetch", "--quiet", ".", f"refs/heads/{task.branch}:refs/heads/{task.target}")
    except (git.GitError, OSError, KeyboardInterrupt):
        # A commit hook can refuse, or the target can move just now: the task is then not closed.
        reopen(task)
        raise
    return state.save(replace(task, commit=git.head()[1])) if task.place else task


def check_target(task, verified):
    """The checks count only if they ran on a tree that holds everything the target has.

    A pull request can wait while its target moves on, and its merge is not in tdn's hands. A task of a group that is
    behind its target is checked again before it is added.
    """
    target = f"refs/heads/{task.target}"
    if not git.ok("merge-base", "--is-ancestor", task.base, target):
        raise NotDone(
            f"The checks pass, but {task.target} no longer contains {task.base}, where the task began. "
            "tdn does not deliver to a rewritten branch."
        )
    if not (task.place or task.home) and not git.ok("merge-base", "--is-ancestor", target, verified):
        raise NotDone(
            f"The checks pass, but {task.target} moved, and they did not run on its new commits. "
            f"On {task.branch}, run `git merge {task.target}` and then resume."
        )


def reopen(task):
    """Undo a close that was not delivered, whether it stopped before or after its commit."""
    undo(subject(task, "close"), own_paths(task), receipt.path(task.card.id))
    card.save(task.card)


def undo(message, paths, source):
    """Take back the closing commit with this message, if it is the last one, and the receipt `source`."""
    if git.run("log", "-1", "--format=%s") == message:
        if set(git.changed("HEAD^", "HEAD")) <= set(paths):
            git.run("reset", "--quiet", "HEAD^")
    git.run("reset", "--quiet", "--", *paths)
    if git.run("ls-files", "--", str(source)):
        git.run("checkout", "--quiet", "--", str(source))
    else:
        source.unlink(missing_ok=True)


def clean_up(task):
    """Finish a task that is closed: open its pull request if it has one, and remove what is left of the work."""
    done = f"pull request {pull_request.deliver(task)}" if task.commit else task.target
    receipt_path = "" if task.commit and not task.private else f" Receipt: {receipt.path(task.card.id)}"
    print(f"Done. {done} has the work.{receipt_path}")
    if git.head()[0] == task.branch:
        git.run("switch", "--quiet", task.target)
    git.run("branch", "--quiet", "-D", task.branch)
    state.delete(task)
