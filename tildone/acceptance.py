"""Check a group as a whole, and deliver it."""
import datetime
import os
from dataclasses import replace

from tildone import card, close, config, git, judge, publish, receipt, state, worktree
from tildone.errors import CannotStart, NotDone
from tildone.run import card_on


def subject(todo):
    return f"chore: close group {todo.name}"


def contains(revision, commit):
    return git.ok("merge-base", "--is-ancestor", commit, revision)


def is_closed(todo):
    """Nothing is left to judge: the pull request can be opened, or the target has the work."""
    group = f"refs/heads/{todo.branch}"
    if todo.place:
        return todo.commit == git.run("rev-parse", group)
    return git.run("log", "-1", "--format=%s", group) == subject(todo) and contains(f"refs/heads/{todo.target}", group)


def accept(todo, options):
    """Run every check on the group branch, in a working tree of its own, and commit the receipt there."""
    path = worktree.of_group(todo)
    if not path.exists():
        worktree.add(str(path), todo.branch)
    check_target(todo)
    print(f"Every task is on {todo.branch}. The acceptance, in {path}:")
    home = os.getcwd()
    with worktree.inside(path), state.lock():
        commit = judge_group(todo, options, home)
    return state.save_list(replace(state.load_list(), commit=commit if todo.place else None))


def judge_group(todo, options, home):
    """Return the commit with the receipt. The current directory is the working tree of the group."""
    refuse_other_work(todo)
    settings = config.load(options, config.read(config.PROJECT))
    cards = [card.load(name) for name in todo.cards]
    wanted = [*(check for found in cards for check in found.done_when), *settings.checks]
    checks = tuple(dict.fromkeys(state.with_setup(settings.setup, wanted)))
    verified = git.head()[1]
    try:
        results = judge.run_checks(checks, settings.check_timeout)
    finally:
        entries = git.status()
        with worktree.inside(home):
            state.save_list(replace(todo, known=entries - git.tracked(entries)))
    problems = [f"Check failed: {check}" for check, result in zip(checks, results) if not result.ok]
    problems += judge.judge_side_effects(todo, verified)
    if problems:
        raise NotDone(
            "The group is not accepted:\n\n" + "\n".join(problems) + f"\n\n{todo.target} was not changed. "
            f"Commit a fix in {os.getcwd()}, by hand or with `tdn run \"<what to fix>\"` there. "
            f"Then use `tdn resume` in {home}."
        )
    return commit_receipt(todo, receipt.render_group(
        todo, cards, verified, checks, results,
        finished=datetime.datetime.now(datetime.timezone.utc),
        changed=git.changed(f"refs/heads/{todo.target}...{verified}", "--", ".", ":(exclude).tildone"),
    ))


def refuse_other_work(todo):
    branch = git.head()[0]
    if branch != todo.branch:
        raise CannotStart(
            f"{os.getcwd()} is on {branch or 'no branch'}; finish that work there, so that {todo.branch} is checked out"
        )
    undo_receipt(todo)
    left = git.status() - todo.known
    if left:
        raise CannotStart(f"commit, stash or ignore these files in {os.getcwd()} first:\n{git.paths(left)}")


def undo_receipt(todo):
    source = receipt.group_path(todo.name)
    close.undo(subject(todo), [str(source)], source)


def commit_receipt(todo, text):
    source = receipt.group_path(todo.name)
    try:
        source.write_text(text, encoding="utf-8")
        git.run("add", "--", str(source))
        git.run("commit", "--quiet", "-m", subject(todo), "--", str(source))
    except (git.GitError, OSError) as error:
        undo_receipt(todo)
        raise NotDone(f"Every check passed, but the receipt could not be committed: {error}") from error
    return git.head()[1]


def check_target(todo):
    """A direct delivery needs a target that is checked out here and has nothing that the group does not have."""
    target = f"refs/heads/{todo.target}"
    if not contains(target, todo.base):
        raise NotDone(
            f"{todo.target} no longer contains {todo.base}, where the group began. "
            "tdn does not deliver to a rewritten branch."
        )
    if todo.place:
        return
    if git.head()[0] != todo.target:
        raise NotDone(f"The group is delivered in this working tree, so switch to {todo.target} and then resume.")
    if not contains(f"refs/heads/{todo.branch}", target):
        raise NotDone(
            f"{todo.target} moved, and the group was not checked on its new commits. "
            f"In {worktree.of_group(todo)}, run `git merge {todo.target}`. Then resume here."
        )


def deliver(todo):
    """Bring the accepted work to the target or into a pull request, and remove what the group made here."""
    if todo.place:
        done = f"Pull request {open_pull_request(todo)}"
    else:
        move_target(todo)
        done = todo.target
    print(f"Done. {done} has the work of {len(todo.cards)} tasks: {', '.join(todo.cards)}.")
    if not todo.place:
        print(f"Receipt: {receipt.group_path(todo.name)}")
    path = worktree.of_group(todo)
    if path.exists():
        worktree.remove(path, todo.branch, "--force")
    git.run("branch", "--quiet", "-D", todo.branch)
    state.delete_list()


def move_target(todo):
    group = f"refs/heads/{todo.branch}"
    if contains(f"refs/heads/{todo.target}", group):
        return
    check_target(todo)
    try:
        git.run_whole("merge", "--quiet", "--ff-only", group)
    except git.GitError as error:
        raise NotDone(f"The group is accepted, but {todo.target} was not changed: {error}") from error


def open_pull_request(todo):
    first = card_on(todo.commit, todo.name)
    text = receipt.without_files(git.run("show", f"{todo.commit}:{receipt.group_path(todo.name)}"))
    try:
        return publish.publish(todo.commit, todo.place, f"{first.title} and {len(todo.cards) - 1} more", text)
    except (NotDone, publish.PublishError, git.GitError, OSError) as error:
        change = f"\nTo change the work first, commit the change in {worktree.of_group(todo)}."
        raise NotDone(
            f"{error}\n\nThe group is accepted, but the delivery is not finished."
            f"{'' if publish.is_pushed(todo.place) else change}"
        ) from error
