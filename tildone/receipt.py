"""The receipt: what was checked, on which commit, and what the result was."""
import pathlib

RECEIPTS = pathlib.Path(".tildone/receipts")
PULL_REQUEST = "- Pull request: "
WEAK = (
    "every check already passed before any work, so these checks do not show that the task was done"
)


def path(card_id):
    return RECEIPTS / f"{card_id}.md"


def is_weak(before):
    return all(result.ok for result in before)


def render(task, verified, after, settings, finished, changed):
    lines = [
        f"# Receipt: {task.card.title}",
        "",
        f"- Task: {task.card.id}",
        f"- Target branch: {task.target}",
        f"- Base commit: {task.base}",
        f"- Verified commit: {verified}",
        f"- Agent sessions: {', '.join(task.sessions) or 'none'}",
        f"- Rounds: {task.rounds}",
        f"- Rules: {', '.join([*settings.messages, *settings.commands]) or 'none'}",
        *([f"- Rules turned off: {', '.join(settings.turned_off)}"] if settings.turned_off else []),
        *(f"- Approved: {command} ({source})" for command, source in task.approved),
        f"- Finished: {finished:%Y-%m-%dT%H:%M:%SZ}",
        "",
        "## Checks",
    ]
    if is_weak(task.before) and not task.fix:
        lines += ["", f"Note: {WEAK}."]
    for check, old, new in zip(task.checks, task.before, after):
        lines += [
            "",
            f"    {check}",
            "",
            f"- before: {old.outcome} ({old.seconds:.1f} s)",
            f"- after: {new.outcome} ({new.seconds:.1f} s)",
        ]
    if task.fix:
        lines += reproduction(task)
    lines += ["", "## Changed files", "", *(f"- {name}" for name in changed), ""]
    return "\n".join(lines)


def group_path(name):
    """No card has this name, because an id has no dot."""
    return RECEIPTS / f"group.{name}.md"


def render_group(todo, cards, verified, checks, results, finished, changed):
    lines = [
        f"# Receipt: a group of {len(cards)} tasks",
        "",
        *(f"- {found.id}: {found.title}" for found in cards),
        "",
        f"- Target branch: {todo.target}",
        f"- Base commit: {todo.base}",
        f"- Verified commit: {verified}",
        f"- Finished: {finished:%Y-%m-%dT%H:%M:%SZ}",
        "",
        "## Checks",
    ]
    for check, result in zip(checks, results):
        lines += ["", f"    {check}", "", f"- {result.outcome} ({result.seconds:.1f} s)"]
    lines += ["", "## Changed files", "", *(f"- {name}" for name in changed), ""]
    return "\n".join(lines)


def without_files(text):
    return text.partition("\n## Changed files\n")[0]


def with_pull_request(text, address):
    """Add the address once, however often a delivery is resumed."""
    line = f"\n{PULL_REQUEST}{address}"
    return text if line in text else text.replace("\n- Base commit: ", f"{line}\n- Base commit: ", 1)


def pull_request(card_id):
    """The address of the pull request that a private card's work went to, or None."""
    source = path(card_id)
    lines = source.read_text(encoding="utf-8").splitlines() if source.exists() else []
    return next((line[len(PULL_REQUEST):] for line in lines if line.startswith(PULL_REQUEST)), None)


def reproduction(task):
    shown = task.reproduction
    lines = [
        "",
        "## Reproduction",
        "",
        f"- Commit: {shown.commit}",
        f"- Confirmed by: {'the user' if task.expected is None else f'expected text: {task.expected}'}",
        f"- Frozen files:{'' if shown.files else ' none'}",
        *(f"  - {how}: {path}" for how, path in shown.files),
        "",
        "Failed there:",
    ]
    for check, result in shown.failed:
        lines += ["", f"    {check}", "", f"- {result.outcome} ({result.seconds:.1f} s)"]
    return lines
