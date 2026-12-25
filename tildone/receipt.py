"""The receipt: what was checked, on which commit, and what the result was."""
import pathlib

RECEIPTS = pathlib.Path(".tildone/receipts")


def path(card_id):
    return RECEIPTS / f"{card_id}.md"


def render(card, target, base, verified, session, rounds, finished, before, after, changed):
    lines = [
        f"# Receipt: {card.title}",
        "",
        f"- Task: {card.id}",
        f"- Target branch: {target}",
        f"- Base commit: {base}",
        f"- Verified commit: {verified}",
        f"- Agent session: {session}",
        f"- Rounds: {rounds}",
        f"- Finished: {finished:%Y-%m-%dT%H:%M:%SZ}",
        "",
        "## Checks",
    ]
    for check, old, new in zip(card.done_when, before, after):
        lines += [
            "",
            f"    {check}",
            "",
            f"- before: {old.outcome} ({old.seconds:.1f} s)",
            f"- after: {new.outcome} ({new.seconds:.1f} s)",
        ]
    lines += ["", "## Changed files", "", *(f"- {name}" for name in changed), ""]
    return "\n".join(lines)
