"""The task card: one Markdown file per task."""
import pathlib
import re
import unicodedata
from dataclasses import dataclass

TASKS = pathlib.Path(".tildone/tasks")
TEXT_FIELDS = ("id", "title", "status")
LIST_FIELDS = ("deps", "done_when")
STATUSES = ("open", "active", "blocked", "done")
ID = re.compile(r"[a-z0-9-]+")
ID_LENGTH = 40


class CardError(Exception):
    pass


@dataclass(frozen=True)
class Card:
    id: str
    title: str
    status: str
    deps: tuple
    done_when: tuple
    body: str

    def __post_init__(self):
        for name in TEXT_FIELDS:
            check_line(name, getattr(self, name))
        for name in LIST_FIELDS:
            for item in getattr(self, name):
                check_line(name, item)
        if self.status not in STATUSES:
            raise CardError(f"status: {self.status!r} is not one of {', '.join(STATUSES)}")
        for name, value in [("id", self.id), *(("deps", dep) for dep in self.deps)]:
            if not ID.fullmatch(value):
                raise CardError(f"{name}: {value!r} may hold only a-z, 0-9 and '-'")
        if not self.done_when:
            raise CardError("done_when: at least one check is required")


def check_line(name, value):
    if not value or value != value.strip():
        raise CardError(f"{name}: a value is empty or has spaces around it")
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise CardError(f"{name}: {value!r} must be one line without control characters")


def parse(text):
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        raise CardError("the card must start with fields between two '---' lines")
    end = lines.index("---", 1)
    fields, name = {}, None
    for line in lines[1:end]:
        if line.startswith("- "):
            if name not in LIST_FIELDS:
                raise CardError(f"{name}: does not take '- ' items")
            fields[name] += (line[2:].strip(),)
            continue
        name, colon, value = line.partition(":")
        value = value.strip()
        if not colon or name not in TEXT_FIELDS + LIST_FIELDS:
            raise CardError(f"{name}: unknown field")
        if name in fields:
            raise CardError(f"{name}: given twice")
        if name in LIST_FIELDS and value:
            raise CardError(f"{name}: put each item on its own '- ' line")
        fields[name] = () if name in LIST_FIELDS else value
    for name in TEXT_FIELDS + LIST_FIELDS:
        if name not in fields:
            raise CardError(f"{name}: missing")
    return Card(**fields, body="\n".join(lines[end + 1:]).strip())


def render(card):
    lines = ["---", *(f"{name}: {getattr(card, name)}" for name in TEXT_FIELDS)]
    for name in LIST_FIELDS:
        lines += [f"{name}:", *(f"- {item}" for item in getattr(card, name))]
    return "\n".join([*lines, "---", "", card.body, ""])


def path(card_id):
    return TASKS / f"{card_id}.md"


def load(card_id):
    source = path(card_id)
    try:
        card = parse(source.read_text(encoding="utf-8"))
    except (CardError, OSError, UnicodeDecodeError) as error:
        raise CardError(f"{source}: {error}") from error
    if card.id != card_id:
        raise CardError(f"{source}: id: {card.id!r} does not match the file name")
    return card


def save(card):
    TASKS.mkdir(parents=True, exist_ok=True)
    path(card.id).write_text(render(card), encoding="utf-8")


def new_title(request):
    return " ".join(request.strip().split("\n")[0].split())


def new_id(title, taken):
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-") or "task"
    candidate, number = slug[:ID_LENGTH].rstrip("-"), 1
    while candidate in taken:
        number += 1
        suffix = f"-{number}"
        candidate = slug[:ID_LENGTH - len(suffix)].rstrip("-") + suffix
    return candidate
