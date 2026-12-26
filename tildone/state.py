"""What tdn must remember to continue a task. It lives in the Git directory, so it never enters history."""
import contextlib
import fcntl
import json
import os
import pathlib
from dataclasses import dataclass
from typing import Optional

from tildone import card, git, process
from tildone.errors import CannotStart
from tildone.publish import Place
from tildone.reproduction import Reproduction


class StateError(Exception):
    pass


@dataclass(frozen=True)
class Task:
    card: card.Card
    target: str
    base: str
    private: bool
    before: tuple  # one process.Result for each check, from before any work
    known: frozenset  # git.status() entries that are not the agent's
    project: Optional[str]  # the project file when the task began
    sessions: tuple = ()
    rounds: int = 0
    fix: bool = False  # the bug must be shown before it is fixed
    expected: Optional[str] = None  # what the failing output must contain; None: the user is asked
    reproduction: Optional[Reproduction] = None  # None until it is confirmed
    place: Optional[Place] = None  # where the pull request goes; None: the target gets the work directly
    commit: Optional[str] = None  # what the pull request must hold, once every check has passed
    approved: tuple = ()  # every approval that a run of this task had, for the receipt only
    home: Optional[str] = None  # the working tree where its group was started; None: the task is in no group
    setup: Optional[str] = None  # runs before the checks, and is judged as the first of them

    @property
    def branch(self):
        return f"tdn/{self.card.id}"

    @property
    def checks(self):
        return with_setup(self.setup, self.card.done_when)

    @property
    def reproducing(self):
        return self.fix and self.reproduction is None


GROUP = "tdn-group/"  # before the name of a group in its branch


def with_setup(setup, checks):
    return checks if setup is None else (setup, *checks)


@dataclass(frozen=True)
class List:
    """Several tasks that run one after another, or a group. The cards themselves say which of them are done."""
    cards: tuple  # all ids, in the order of the run
    target: str
    known: frozenset = frozenset()  # git.status() entries that the last checks left; of a group, the acceptance
    branch: Optional[str] = None  # the group branch; None: this is a list, and the target gets each task by itself
    base: Optional[str] = None  # where the group branch began
    place: Optional[Place] = None  # as for a task
    commit: Optional[str] = None  # as for a task

    @property
    def name(self):
        """What a group is called: the id of the first card that the user named."""
        return self.branch[len(GROUP):]


def directory():
    return pathlib.Path(git.run("rev-parse", "--absolute-git-dir")) / "tildone"


def path(card_id):
    return directory() / f"{card_id}.json"


def blocked_path():
    """Where the hook writes the outbound commands that it blocks. Not a .json file, like the list."""
    return directory() / "blocked"


def saved_ids():
    return sorted(source.stem for source in directory().glob("*.json"))


def save(task):
    fields = {
        **vars(task),
        "card": card.render(task.card),
        "before": [pack(result) for result in task.before],
        "known": sorted(task.known),
        "place": task.place and vars(task.place),
        "reproduction": task.reproduction and {
            **vars(task.reproduction),
            "failed": [[check, pack(result)] for check, result in task.reproduction.failed],
        },
    }
    write(path(task.card.id), fields)
    return task


def write(target, fields):
    draft = target.with_suffix(".tmp")
    draft.write_text(json.dumps(fields, indent=2), encoding="utf-8")
    os.replace(draft, target)


def load(card_id):
    source = path(card_id)
    try:
        fields = json.loads(source.read_text(encoding="utf-8"))
        return Task(**{
            **fields,
            "card": card.parse(fields["card"]),
            "before": tuple(unpack(result) for result in fields["before"]),
            "known": frozenset(fields["known"]),
            "sessions": tuple(fields["sessions"]),
            "reproduction": load_reproduction(fields.get("reproduction")),
            "place": fields.get("place") and Place(**fields["place"]),
            # A task that an earlier version saved has none.
            "approved": tuple((command, source) for command, source in fields.get("approved", ())),
        })
    except (OSError, ValueError, TypeError, KeyError, card.CardError) as error:
        raise StateError(f"cannot read the saved state {source}: {error!r}") from error


def load_reproduction(fields):
    return fields and Reproduction(
        commit=fields["commit"],
        failed=tuple((check, unpack(result)) for check, result in fields["failed"]),
        files=tuple((how, path) for how, path in fields["files"]),
    )


def pack(result):
    """Leave out the output, because it can contain secrets."""
    return {"outcome": result.outcome, "seconds": result.seconds}


def unpack(fields):
    return process.Result(stdout="", stderr="", **fields)


def delete(task):
    path(task.card.id).unlink()


def list_path():
    """Not a .json file: each of those is the state of the card with that name, and a card may have any id."""
    return directory() / "list"


def save_list(todo):
    write(list_path(), {**vars(todo), "known": sorted(todo.known), "place": todo.place and vars(todo.place)})
    return todo


def load_list():
    """The list that is not finished, or None."""
    source = list_path()
    if not source.exists():
        return None
    try:
        fields = json.loads(source.read_text(encoding="utf-8"))
        return List(**{
            **fields,
            "cards": tuple(fields["cards"]),
            "known": frozenset(fields["known"]),
            "place": fields.get("place") and Place(**fields["place"]),
        })
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise StateError(f"cannot read the saved list {source}: {error!r}") from error


def delete_list():
    list_path().unlink()


@contextlib.contextmanager
def lock():
    """Hold the working tree. The agent inherits the lock, so it stays held if only tdn is killed."""
    source = directory() / "lock"
    source.parent.mkdir(exist_ok=True)
    with open(source, "a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CannotStart(
                "another tdn, or an agent it started, is still working in this directory; "
                f"`lsof {source}` shows which process"
            )
        yield handle.fileno()
