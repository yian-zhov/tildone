"""Carry several cards to a verified finish, one after another, in the order of their dependencies."""
import contextlib
from dataclasses import replace

from tildone import approval, card, close, config, git, state, worktree
from tildone.errors import CannotStart
from tildone.run import (
    branch_exists, card_on, carry, check_deps, check_open, enter_repository, find_target, is_private, prepare,
    refuse_branch, refuse_dirty,
)


def run_several(names, checks, options):
    enter_repository()
    with state.lock() as lock:
        target, _ = find_target()
        order = in_order(fitting_cards(names, checks))
        print(f"{len(order)} tasks, to be delivered to {target} one after another: {', '.join(order)}.")
        approval.show(config.load(options, None).approved)
        go_on(state.List(order, target), options, lock)


def fitting_cards(names, checks):
    """The cards, if the whole list can run. The conditions are judged in the order that docs/design.md gives."""
    cards = [named_card(name) for name in names]
    earlier = state.load_list()
    if earlier and earlier.branch:
        raise CannotStart(
            f"an earlier group is not finished: {', '.join(earlier.cards)}\n`tdn resume` continues it. "
            f"These commands drop it, with all work that is only there:\n{worktree.how_to_drop(earlier)}"
        )
    if earlier:
        raise CannotStart(
            f"an earlier list is not finished: {', '.join(earlier.cards)}\n`tdn resume` continues it. "
            f"To drop it, delete {state.list_path()}; that changes no card and no branch."
        )
    if checks:
        raise CannotStart("the cards already list their checks; drop --check")
    for name in names:
        if names.count(name) > 1:
            raise CannotStart(f"{name} is given twice")
    for found in cards:
        refuse_branch(found.id)
        check_open(found)
        is_private(found.id)  # refuses a half-ignored .tildone/
    for found in cards:
        check_deps(found, listed=names)
    return cards


def named_card(name):
    try:
        if not card.ID.fullmatch(name):
            raise card.CardError("an id has only a-z, 0-9 and '-'")
        if not card.path(name).exists():
            raise card.CardError(f"there is no {card.path(name)}")
        return card.load(name)
    except card.CardError as error:
        raise CannotStart(
            f"{name!r} is not the id of a card that can be read: {error}\n"
            "Several arguments are read as the ids of cards. Put quotes around a description."
        ) from error


def in_order(cards):
    """The ids, each after its dependencies. Where that leaves a choice, the one given first goes first."""
    order, left = (), {found.id: found.deps for found in cards}
    while left:
        ready = [name for name, deps in left.items() if not any(dep in left for dep in deps)]
        if not ready:
            raise CannotStart(f"these cards wait for each other: {' -> '.join(circle(left))}")
        order = (*order, ready[0])
        left = {name: deps for name, deps in left.items() if name != ready[0]}
    return order


def circle(waiting):
    """Every card in `waiting` depends on another one there, so following them leads to a circle."""
    path = [next(iter(waiting))]
    while path.count(path[-1]) == 1:
        path.append(next(dep for dep in waiting[path[-1]] if dep in waiting))
    return path[path.index(path[-1]):]


def go_on(todo, options, lock):
    """Start each card that is not done, from the target branch, which is checked out."""
    for number, name in enumerate(todo.cards):
        with watched(todo, name, todo.cards[number + 1:]):
            if status(name, todo.target) != "done":
                todo = start(todo, name, options, lock)
    state.delete_list()
    print(f"All {len(todo.cards)} tasks are done: {', '.join(todo.cards)}.")


def start(todo, name, options, lock):
    settings = config.load(options, config.read(config.PROJECT))
    refuse_dirty(todo.known)
    refuse_branch(name)
    found = card.load(name)
    check_open(found)
    check_deps(found)
    task = prepare(found, todo.target, git.head()[1], settings)
    state.save_list(todo)
    return deliver(todo, carry(task, settings, lock))


def deliver(todo, task):
    """Clean up after a delivered card, and return the list with the untracked files that its checks left."""
    untracked = task.known - git.tracked(task.known)
    left = frozenset(entry for entry in untracked if not entry[3:].startswith(".tildone/"))
    todo = state.save_list(replace(todo, known=left))
    close.clean_up(task)
    return todo


@contextlib.contextmanager
def watched(todo, name, coming):
    """Work on one card. If the list stops there, say how far it came.

    It also stops if a card in `coming` changed, because Git shows that only for a committed card.
    """
    before = {each: config.read(card.path(each)) for each in coming}
    try:
        yield
    except (Exception, KeyboardInterrupt):
        changed = differing(before)
        report(todo, name, changed)
        if changed:
            print(warning(name, changed))
        raise
    changed = differing(before)
    if changed:
        report(todo, name, changed)
        raise CannotStart(warning(name, changed))


def differing(before):
    return [name for name, content in before.items() if config.read(card.path(name)) != content]


def warning(name, changed):
    paths = "\n".join(f"  {card.path(each)}" for each in changed)
    return (
        f"These cards were changed while tdn worked on {name}:\n{paths}\n"
        "Read them before you go on: tdn did not undo the change, and it uses the cards as they are."
    )


def report(todo, name, changed):
    """Say which cards are done. A card that just changed is not one of them, whatever it says."""
    done = [each for each in todo.cards if each not in changed and status(each, todo.target) == "done"]
    left = [each for each in todo.cards if each not in done and each != name]
    where = "after" if name in done else "at"
    print(f"\nStopped {where} {name}. Done: {', '.join(done) or 'none'}. Left: {', '.join(left) or 'none'}.")
    if not state.list_path().exists():
        print("No list is saved; to try again, give the same command.")
    elif not (branch_exists(name) and status(name, f"tdn/{name}") == "active"):
        # Once the work on a card has begun, the message about that task says how to continue.
        print(f"To continue: tdn resume {left[0] if left and name in done else name}")


def status(name, branch):
    """What a card says on a branch. A card that Git does not track is private or new: its file counts everywhere."""
    try:
        if git.head()[0] != branch:
            found = card_on(f"refs/heads/{branch}", name)
            if found:
                return found.status
            if git.run("ls-files", "--", str(card.path(name))):
                return None  # only the task branch that is checked out has it
        return card.load(name).status
    except card.CardError:
        return None  # the card is read again when it is its turn, and the error is shown then
