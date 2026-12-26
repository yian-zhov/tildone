"""Carry several cards to one shared delivery, each in a working tree of its own.

Only this process starts tasks, moves the group branch, and makes or removes working trees and branches.
"""
import json
import os
import pathlib
import sys
from dataclasses import replace

from tildone import acceptance, children, config, git, publish, state, worktree
from tildone.errors import CannotStart, NotDone
from tildone.run import branch_exists, card_on, enter_repository, find_target, is_private
from tildone.several import fitting_cards, in_order

MEMBER = pathlib.Path(__file__).resolve().with_name("member.py")


def run_group(names, checks, options, jobs, pr=False):
    enter_repository()
    with state.lock() as lock:
        settings = config.load(options, config.read(config.PROJECT))
        if not settings.groups:
            raise CannotStart(
                f'task groups are off; to use them, add "groups": true to {config.user_path()} or {config.PROJECT}'
            )
        if len(names) < 2:
            raise CannotStart("a group needs two or more cards")
        target, base = find_target()
        order = in_order(fitting_cards(names, checks))
        todo = state.List(order, target, branch=state.GROUP + names[0], base=base)
        refuse_unfit(todo)
        place = publish.prepare(target, todo.branch) if pr else None
        show_plan(todo, place, settings.setup, jobs)
        git.run("branch", todo.branch, base)
        finish(state.save_list(replace(todo, place=place)), options, jobs, lock)


def refuse_unfit(todo):
    """The conditions that a list does not have."""
    if any(is_private(name) for name in todo.cards):
        raise CannotStart(
            "Git ignores .tildone/, so the working trees of a group would not have the cards; "
            "`tdn run` takes several private cards"
        )
    dirty = git.status()
    if dirty:
        raise CannotStart(f"a group sees only what is committed; commit these files first:\n{git.paths(dirty)}")
    if git.is_branch(todo.branch):
        raise CannotStart(f"the branch {todo.branch} already exists")
    for path in (*map(worktree.of_task, todo.cards), worktree.of_group(todo)):
        if os.path.lexists(path):
            raise CannotStart(f"{path} already exists")


def show_plan(todo, place, setup, jobs):
    print(f"A group of {len(todo.cards)} tasks, to be delivered to {todo.target} together: {', '.join(todo.cards)}.")
    if place:
        print(
            f"It will be pushed to {place.branch} in {place.repo}, with a pull request into {place.base}. "
            "The commits, the cards and the receipts will be visible there."
        )
    if setup:
        print(f"Before the checks in each new working tree: {setup}")
    print(f"Agents at the same time: {jobs}. Each one uses your account.")


def resume_group(todo, options, jobs, lock):
    """Continue from the branches, the working trees and the cards as they are now."""
    if not git.is_branch(todo.branch):
        raise CannotStart(
            f"the group branch {todo.branch} is missing, so the group cannot go on. "
            f"These commands drop it, with all work that is only there:\n{worktree.how_to_drop(todo)}"
        )
    if not acceptance.is_closed(todo):
        in_order([on_group(todo, name) for name in todo.cards])  # refuses cards that wait for each other
        for name in todo.cards:
            tidy(todo, name)
    finish(todo, options, jobs, lock)


def on_group(todo, name):
    found = card_on(f"refs/heads/{todo.branch}", name)
    if not found:
        raise CannotStart(f"{todo.branch} has no card {name}")
    return found


def is_added(todo, name):
    return on_group(todo, name).status == "done"


def tidy(todo, name):
    """Remove what is left of a task that was added or has not begun, and refuse what cannot be judged."""
    path, begun = worktree.of_task(name), branch_exists(name)
    if is_added(todo, name):
        remove_task(todo, name)
    elif begun and not path.exists():
        raise CannotStart(
            f"{path} is gone, and with it what tdn saved about {name}, so the branch tdn/{name} cannot be judged; "
            f"to start that task again, use `git branch -D tdn/{name}`"
        )
    elif path.exists() and not begun:
        worktree.remove(path, todo.branch)


def finish(todo, options, jobs, lock):
    """Take the steps that are left: the tasks, the acceptance and the delivery."""
    try:
        if not acceptance.is_closed(todo):
            carry_tasks(todo, options, jobs, lock)
            todo = acceptance.accept(todo, options)
        acceptance.deliver(todo)
    except (Exception, KeyboardInterrupt):
        report(todo)
        raise


def carry_tasks(todo, options, jobs, lock):
    """Run the tasks that are not on the group branch, and add each one that passes. The first failure ends this."""
    waiting = [name for name in todo.cards if not is_added(todo, name)]
    waiting.sort(key=lambda name: not branch_exists(name))  # work that has begun goes first
    failed = []
    with children.running(lock) as tasks:
        while True:
            ready = [] if failed else startable(todo, waiting)[:jobs - len(tasks.processes)]
            waiting = [name for name in waiting if name not in ready]
            for name in ready:
                failed += attempt(name, 2, lambda: start(todo, name, options, tasks))
            if not tasks.processes:
                break
            name, code = tasks.wait()
            if code:
                failed.append((name, code))
            else:
                failed += attempt(name, 1, lambda: add(todo, name) or start(todo, name, options, tasks))
    if failed:
        name, code = failed[0]
        raise (CannotStart if code == 2 else NotDone)(f"the first task that was not finished is {name}; see above")


def attempt(name, code, step):
    """An error in one task must not stop the others, so it counts as a failure of that task."""
    try:
        step()
    except (CannotStart, git.GitError, OSError) as error:
        print(f"{name}: {error}")
        return [(name, code)]
    return []


def startable(todo, waiting):
    """The tasks whose dependencies are on the group branch."""
    added = {name for name in todo.cards if is_added(todo, name)}
    return [name for name in waiting if {*on_group(todo, name).deps} & {*todo.cards} <= added]


def start(todo, name, options, tasks):
    path = worktree.of_task(name)
    if not path.exists():
        worktree.add("--detach", "--force", str(path), f"refs/heads/{todo.branch}")
    plan = {"card_id": name, "branch": todo.branch, "home": os.getcwd(), "limits": options.limits}
    tasks.start(name, [sys.executable, "-I", str(MEMBER), json.dumps(plan)], path)


def add(todo, name):
    """Move the group branch to a task that passed. False if the branch has work that its checks did not see."""
    task, group = f"refs/heads/tdn/{name}", f"refs/heads/{todo.branch}"
    if not git.ok("merge-base", "--is-ancestor", group, task):
        print(f"{name}: {todo.branch} moved during the checks, so they run again on the merged work.")
        return False
    git.run("fetch", "--quiet", ".", f"{task}:{group}")
    print(f"{name}: added to {todo.branch}.")
    remove_task(todo, name)
    return True


def remove_task(todo, name):
    """Delete the working tree and the branch of a task that is on the group branch."""
    path = worktree.of_task(name)
    if path.exists():
        worktree.remove(path, todo.branch, "--force")
    if branch_exists(name):
        if not git.ok("merge-base", "--is-ancestor", f"refs/heads/tdn/{name}", f"refs/heads/{todo.branch}"):
            raise CannotStart(f"tdn/{name} has work that is not on {todo.branch}, so tdn does not delete it")
        git.run("branch", "--quiet", "-D", f"tdn/{name}")


def report(todo):
    """Say how far the group came, and where the work of each unfinished task is."""
    added = [name for name in todo.cards if is_added(todo, name)]
    left = [name for name in todo.cards if name not in added]
    print(f"\nOn {todo.branch}: {', '.join(added) or 'none'}. Left: {', '.join(left) or 'none'}.")
    for name in left:
        if worktree.of_task(name).exists():
            print(f"  {name}: {worktree.of_task(name)}")
    print(f"To continue: tdn resume {todo.name}")
