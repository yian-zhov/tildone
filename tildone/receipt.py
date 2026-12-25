"""The receipt: what was checked, on which commit, and what the result was."""
import pathlib

from tildone.rules import RULES

RECEIPTS = pathlib.Path(".tildone/receipts")
WEAK = (
    "every check already passed before any work, so these checks do not show that the task was done"
)


def path(card_id):
    return RECEIPTS / f"{card_id}.md"


def is_weak(before):
    return all(result.ok for result in before)


def render(task, verified, after, finished, changed):
    lines = [
        f"# Receipt: {task.card.title}",
        "",
        f"- Task: {task.card.id}",
        f"- Target branch: {task.target}",
        f"- Base commit: {task.base}",
        f"- Verified commit: {verified}",
        f"- Agent sessions: {', '.join(task.sessions) or 'none'}",
        f"- Rounds: {task.rounds}",
        f"- Rules: {', '.join(RULES)}",
        f"- Finished: {finished:%Y-%m-%dT%H:%M:%SZ}",
        "",
        "## Checks",
    ]
    if is_weak(task.before):
        lines += ["", f"Note: {WEAK}."]
    for check, old, new in zip(task.card.done_when, task.before, after):
        lines += [
            "",
            f"    {check}",
            "",
            f"- before: {old.outcome} ({old.seconds:.1f} s)",
            f"- after: {new.outcome} ({new.seconds:.1f} s)",
        ]
    lines += ["", "## Changed files", "", *(f"- {name}" for name in changed), ""]
    return "\n".join(lines)
