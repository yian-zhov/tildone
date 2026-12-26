"""Carry several cards to a verified finish, one after another, in the order of their dependencies."""
import contextlib
from dataclasses import replace

from tildone import card, close, config, git, state
from tildone.errors import CannotStart
from tildone.run import (
    branch_exists, carry, check_deps, check_open, enter_repository, find_target, is_private, prepare, refuse_branch,
    refuse_dirty,
)


def run_several(names, checks, options):
    enter_repository()
    with state.lock() as lock:
        target, _ = find_target()
        order = in_order(fitting_cards(names, checks))
        print(f"{len(order)} tasks, to be delivered to {target} one after another: {', '.join(order)}.")
        go_on(state.List(order, target), options, lock)


def fitting_cards(names, checks):
    """The cards, if the whole list can run. The conditions are judged in the order that docs/design.md gives."""
    cards = [named_card(name) for name in names]
    earlier = state.load_list()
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
            if not is_done(name, todo.target):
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
    todo = state.save_list(replace(todo, known=task.known - git.tracked(task.known)))
    close.clean_up(task)
    return todo


@contextlib.contextmanager
def watched(todo, name, coming):
    """Work on one card. If the list stops there, say how far it came.

    It also stops if a card in `coming` changed, because Git shows that only for a committed card.
    """
    before = {path: config.read(path) for path in map(card.path, coming)}
    try:
        yield
    except (Exception, KeyboardInterrupt):
        report(todo, name)
        print(changes(name, before), end="")
        raise
    changed = changes(name, before)
    if changed:
        report(todo, name)
        raise CannotStart(changed.rstrip("\n"))


def changes(name, before):
    paths = [f"  {path}\n" for path, content in before.items() if config.read(path) != content]
    if not paths:
        return ""
    return (
        f"These cards were changed while tdn worked on {name}:\n{''.join(paths)}"
        "Read them before you go on: tdn did not undo the change, and it uses the cards as they are.\n"
    )


def report(todo, name):
    done = [each for each in todo.cards if is_done(each, todo.target)]
    left = [each for each in todo.cards if each not in done and each != name]
    where = "after" if name in done else "at"
    print(f"\nStopped {where} {name}. Done: {', '.join(done) or 'none'}. Left: {', '.join(left) or 'none'}.")
    if not state.list_path().exists():
        print("No list is saved; to try again, give the same command.")
    elif name in done or not branch_exists(name):  # otherwise the message about the task says it
        print(f"To continue: tdn resume {name}")


def is_done(name, target):
    """Judge a card as it is in the working tree or, while another branch is checked out, on the target."""
    try:
        found = None if git.head()[0] == target else card_on(target, name)
        return (found or card.load(name)).status == "done"
    except card.CardError:
        return False  # it is judged again, and named, when it is its turn


def card_on(branch, card_id):
    """The card as a branch has it, or None. A private card is on no branch."""
    revision, source = f"refs/heads/{branch}", card.path(card_id)
    if not git.run("ls-tree", "--name-only", revision, "--", str(source)):
        return None
    return card.parse(git.run("show", f"{revision}:{source}"))
