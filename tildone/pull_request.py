import secrets
from dataclasses import replace

from tildone import card, git, publish, receipt
from tildone.errors import CannotStart, NotDone


def prepare(card_id, target, private):
    place = publish.prepare(target, f"tdn/{secrets.token_hex(6) if private else card_id}")
    shown = "but not the card or its receipt" if private else "with the card and its receipt"
    print(
        f"The verified work will be pushed to {place.branch} in {place.repo}, with a pull request into {place.base}.\n"
        f"The commits will be visible there, {shown}."
    )
    return place


def check_messages(task, commit):
    if task.private and task.branch in git.run("log", "--format=%B", f"{task.base}..{commit}"):
        raise NotDone(
            f"A commit message contains {task.branch}, which names a private card. "
            "Nothing was pushed. Reword that commit."
        )


def deliver(task):
    where = f"Every check passed, but the delivery is not finished. The work is on branch {task.branch}."
    how = f"To continue: tdn resume {task.card.id}"
    try:
        address = publish.publish(task.commit, task.place, *describe(task))
        if task.private:
            record(task, address)
        return address
    except (NotDone, publish.PublishError, git.GitError, OSError) as error:
        change = "" if publish.is_pushed(task.place) else how_to_change(task)
        raise NotDone(f"{error}\n\n{where}\n{change}To give up the work, delete that branch.\n{how}") from error
    except KeyboardInterrupt:
        print(f"Interrupted. {where}\n{how}")
        raise


def how_to_change(task):
    if task.private:
        return "To change the work first, commit the change there.\n"
    return "To change the work first, remove the commit that closed the task there: git reset --keep HEAD^\n"


def describe(task):
    if not task.private:
        shown = receipt.without_files(git.run("show", f"{task.commit}:{receipt.path(task.card.id)}"))
        return task.card.title, f"{task.card.body}\n\n{shown}".strip()
    start = task.reproduction.commit if task.reproduction else task.base
    return subjects(start, task.commit)[0], "\n".join([
        *(f"- {subject}" for subject in subjects(task.base, task.commit)),
        "",
        f"Base commit: {task.base}",
        f"Verified commit: {task.commit}",
        f"Checks passed: {len(task.card.done_when)}",
    ])


def subjects(start, end):
    return git.run("log", "--first-parent", "--reverse", "--format=%s", f"{start}..{end}").split("\n")


def record(task, address):
    source = receipt.path(task.card.id)
    source.write_text(receipt.with_pull_request(source.read_text(encoding="utf-8"), address), encoding="utf-8")
    card.save(replace(task.card, status="done"))


def check_merged(card_id, dep):
    address = receipt.pull_request(dep)
    if address is None:
        return
    commit = publish.merge_commit(address)
    if commit is None:
        raise CannotStart(f"{card_id}: depends on {dep}, whose pull request is not merged: {address}")
    if not (git.ok("cat-file", "-e", commit) and git.ok("merge-base", "--is-ancestor", commit, "HEAD")):
        raise CannotStart(
            f"{card_id}: depends on {dep}. Its pull request is merged, but {git.head()[0]} does not have it yet; "
            f"pull first: {address}"
        )
