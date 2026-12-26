"""Continue an interrupted task from what the repository holds now, not from what the last run said."""
from dataclasses import replace

from tildone import approval, card, close, config, git, group, state, work
from tildone.errors import CannotStart, NotDone
from tildone.run import branch_exists, card_on, enter_repository, refuse_dirty
from tildone.several import deliver, go_on, watched


def resume(card_id, options, jobs=None):
    enter_repository()
    with state.lock() as lock:
        todo = state.load_list()
        task = find(card_id, todo)
        if task is None and todo.branch:
            group.resume_group(todo, options, jobs or 1, lock)
            return
        if jobs is not None:
            raise CannotStart("--jobs is only for a group")
        if task is None:
            show_approved(options)
            resume_list(todo, card_id, options, lock)
            return
        if task.home:
            raise CannotStart(f"{task.card.id} belongs to a group; use `tdn resume` in {task.home}")
        task = current(task)
        if not is_closed(task):  # otherwise no agent starts, so an approval has no use
            show_approved(options)
            switch_to(task)
            task = carry_on(task, options, lock)
        close.clean_up(task)


def show_approved(options):
    approval.show(config.load(options, None).approved)  # a project file cannot approve anything


def resume_list(todo, first, options, lock):
    """Finish the cards that were interrupted, the one named `first` before the others, then start those left."""
    saved = state.saved_ids()
    interrupted = [name for name in todo.cards if name in saved and branch_exists(name)]
    for name in sorted(interrupted, key=lambda name: name != first):
        task = state.load(name)
        # The checks of another card may have left files since this one was interrupted.
        task = current(replace(task, known=task.known | todo.known))
        if is_closed(task):
            todo = deliver(todo, task)
            continue
        switch_to(task)
        with watched(todo, name, [other for other in todo.cards if other != name]):
            todo = deliver(todo, carry_on(task, options, lock))
    refuse_dirty(todo.known)
    if git.head()[0] != todo.target:
        git.run("switch", "--quiet", todo.target)
    go_on(todo, options, lock)


def carry_on(task, options, lock):
    """Judge the branch as it is now, and work on it until the task is delivered."""
    settings = load_settings(task, options)
    task = replace(task, approved=tuple(dict.fromkeys([*task.approved, *settings.approved])))
    with work.kept_open(task):
        check_reproduction(task)
        start = recover(task)
        print(f"Task {task.card.id}, to be delivered to {task.target}. Checking the work as it is now:")
        reproducing = task.reproducing
        task, problems = work.settle(task, start, settings)
        if problems or reproducing:
            print("Not finished yet. A new agent session continues.")
            task = work.finish(task, start, settings, lock, problems)
    return task


def load_settings(task, options):
    """Use the project file the task began with: the agent may have changed the one that is there now.

    What is there now may also be the user's edit, so that is what a new session must leave as it is.
    """
    began_with = None if task.project is None else task.project.encode("utf-8")
    return replace(config.load(options, began_with), project=config.read(config.PROJECT))


def find(card_id, todo):
    """The task to resume, or None if that is the list `todo`. The list counts as one with the cards on it."""
    listed = todo.cards if todo else ()
    if card_id in listed:
        return None
    saved = state.saved_ids()
    if card_id is not None:
        if card_id not in saved:
            raise CannotStart(f"there is no saved state for {card_id!r} in this working tree")
        if not branch_exists(card_id):
            raise CannotStart(f"cannot resume {card_id}: branch tdn/{card_id} does not exist")
        return state.load(card_id)
    found = [state.load(name) for name in saved if name not in listed and branch_exists(name)]
    if not found:
        if todo:
            return None
        raise CannotStart("there is nothing to resume in this working tree")
    if todo or len(found) > 1:
        names = [f"  {task.card.id}: {task.card.title}" for task in found]
        if todo:
            kind = "a group" if todo.branch else "a list"
            names = [f"  {', '.join(listed)}: {kind}; any of these ids continues it", *names]
        raise CannotStart("more than one task can be resumed; give its id:\n" + "\n".join(names))
    return found[0]


def current(task):
    """The commit for the pull request counts only while the branch is there: the user may have changed the work."""
    tip = git.run("rev-parse", f"refs/heads/{task.branch}")
    return task if task.commit in (None, tip) else replace(task, commit=None)


def is_closed(task):
    """Nothing is left to judge: the pull request can be opened, or the target has the work."""
    return task.commit is not None or is_delivered(task)


def is_delivered(task):
    tip = git.run("rev-parse", f"refs/heads/{task.branch}")
    if tip == task.base or not git.ok("merge-base", "--is-ancestor", tip, f"refs/heads/{task.target}"):
        return False
    found = card.load(task.card.id) if task.private else card_on(f"refs/heads/{task.target}", task.card.id)
    status = found.status if found else "missing"
    if status != "done":
        raise NotDone(
            f"{task.target} already contains {task.branch}, but tdn never verified that work "
            f"(its card is {status}). Nothing was changed."
        )
    return True


def switch_to(task):
    if git.head()[0] != task.branch:
        refuse_dirty(task.known)
        git.run("switch", "--quiet", task.branch)


def check_reproduction(task):
    shown = task.reproduction
    if shown and not git.ok("merge-base", "--is-ancestor", shown.commit, "HEAD"):
        raise NotDone(
            f"{task.branch} no longer contains {shown.commit}, which shows the bug. "
            "Restore that commit (`git reflog` lists it)."
        )


def recover(task):
    """Undo a close that was not delivered, and return the commit where the work began."""
    close.reopen(task)
    if task.private:
        return task.base
    commits = git.run("rev-list", "--first-parent", "--reverse", f"{task.base}..HEAD").splitlines()
    if not commits:
        return close.start(task)
    check_first(task, commits[0])
    return commits[0]


def check_first(task, commit):
    """What the first commit holds is not judged as the agent's work, so it must be exactly tdn's."""
    source = str(card.path(task.card.id))
    expected = card.render(task.card).rstrip("\n")
    only_card = git.changed(task.base, commit) == [source]
    if not only_card or git.run("cat-file", "blob", f"{commit}:{source}") != expected:
        raise NotDone(
            f"{task.branch} no longer begins with the commit in which tdn added the active card, so tdn cannot "
            f"tell what the agent changed. It begins with {commit}.\n"
            "Restore the original commit (`git reflog` lists it), or move the work to a new task."
        )
