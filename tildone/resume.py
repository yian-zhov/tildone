"""Continue an interrupted task from what the repository holds now, not from what the last run said."""
from dataclasses import replace

from tildone import card, close, config, git, state, work
from tildone.errors import CannotStart, NotDone
from tildone.run import branch_exists, enter_repository, refuse_dirty


def resume(card_id, options):
    enter_repository()
    with state.lock() as lock:
        task = find(card_id)
        if not is_delivered(task):
            switch_to(task)
            settings = load_settings(task, options)
            with work.kept_open(task):
                check_reproduction(task)
                start = recover(task)
                print(f"Task {task.card.id}, to be delivered to {task.target}. Checking the work as it is now:")
                reproducing = task.reproducing
                task, problems = work.settle(task, start, settings)
                if problems or reproducing:
                    print("Not finished yet. A new agent session continues.")
                    work.finish(task, start, settings, lock, problems)
        close.clean_up(task)


def load_settings(task, options):
    """Use the project file the task began with: the agent may have changed the one that is there now.

    What is there now may also be the user's edit, so that is what a new session must leave as it is.
    """
    began_with = None if task.project is None else task.project.encode("utf-8")
    return replace(config.load(options, began_with), project=config.read(config.PROJECT))


def find(card_id):
    saved = state.saved_ids()
    if card_id is not None:
        if card_id not in saved:
            raise CannotStart(f"there is no saved state for {card_id!r} in this working tree")
        if not branch_exists(card_id):
            raise CannotStart(f"cannot resume {card_id}: branch tdn/{card_id} does not exist")
        return state.load(card_id)
    found = [state.load(name) for name in saved if branch_exists(name)]
    if not found:
        raise CannotStart("there is nothing to resume in this working tree")
    if len(found) > 1:
        names = "\n".join(f"  {task.card.id}: {task.card.title}" for task in found)
        raise CannotStart(f"more than one task can be resumed; give its id:\n{names}")
    return found[0]


def is_delivered(task):
    tip = git.run("rev-parse", f"refs/heads/{task.branch}")
    target = f"refs/heads/{task.target}"
    if tip == task.base or not git.ok("merge-base", "--is-ancestor", tip, target):
        return False
    source = card.path(task.card.id)
    if task.private:
        status = card.load(task.card.id).status
    elif git.run("ls-tree", "--name-only", target, "--", str(source)):
        status = card.parse(git.run("show", f"{target}:{source}")).status
    else:
        status = "missing"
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
