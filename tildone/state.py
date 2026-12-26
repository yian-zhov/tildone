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
    before: tuple
    known: frozenset
    project: Optional[str]
    sessions: tuple = ()
    rounds: int = 0
    fix: bool = False
    expected: Optional[str] = None
    reproduction: Optional[Reproduction] = None
    place: Optional[Place] = None
    commit: Optional[str] = None
    approved: tuple = ()
    home: Optional[str] = None
    setup: Optional[str] = None

    @property
    def branch(self):
        return f"tdn/{self.card.id}"

    @property
    def checks(self):
        return with_setup(self.setup, self.card.done_when)

    @property
    def reproducing(self):
        return self.fix and self.reproduction is None


GROUP = "tdn-group/"


def with_setup(setup, checks):
    return checks if setup is None else (setup, *checks)


@dataclass(frozen=True)
class List:
    cards: tuple
    target: str
    known: frozenset = frozenset()
    branch: Optional[str] = None
    base: Optional[str] = None
    place: Optional[Place] = None
    commit: Optional[str] = None

    @property
    def name(self):
        return self.branch[len(GROUP):]


def directory():
    return pathlib.Path(git.run("rev-parse", "--absolute-git-dir")) / "tildone"


def path(card_id):
    return directory() / f"{card_id}.json"


def blocked_path():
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
    return {"outcome": result.outcome, "seconds": result.seconds}


def unpack(fields):
    return process.Result(stdout="", stderr="", **fields)


def delete(task):
    path(task.card.id).unlink()


def list_path():
    return directory() / "list"


def save_list(todo):
    write(list_path(), {**vars(todo), "known": sorted(todo.known), "place": todo.place and vars(todo.place)})
    return todo


def load_list():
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
