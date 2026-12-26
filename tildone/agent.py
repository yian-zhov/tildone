"""Start Claude Code and read its answer. Nothing it says counts as evidence."""
import json
import os
import pathlib
import shlex
import sys
import textwrap
from dataclasses import replace

from tildone import process, state

# One line with at least one visible character and no control characters. Claude Code validates its answer
# against this, so the model can correct a bad command. No lookaround: not every validator supports it.
CHECK_PATTERN = r"^[^\x00-\x1f\x7f-\x9f]*[^\s\x00-\x1f\x7f-\x9f][^\x00-\x1f\x7f-\x9f]*$"
CHECKS_SCHEMA = {
    "type": "object",
    "properties": {
        "checks": {
            "type": "array",
            "items": {"type": "string", "pattern": CHECK_PATTERN},
            "minItems": 1,
        }
    },
    "required": ["checks"],
}
HOOK = pathlib.Path(__file__).resolve().with_name("hook.py")
PROPOSE = """Propose the shell commands that decide whether the task below is done.

Read the repository to see how it is built and tested. Each command is one line, runs from the repository
root, needs no input, changes no tracked file, and exits 0 only when its part of the task is done. Prefer
the project's own test command; when the task asks for new tests, running the test suite is enough. Do not
write inline scripts. Use only tools the repository shows it already uses, in its configuration,
documentation or existing tests; do not assume that anything else is installed. Use as few commands as the
task needs. Do not do the task.

"""
PROPOSE_FOR_FIX = """The task is to fix a bug. A test that shows the bug is added first, and only then is
the bug fixed. So propose commands that pass now, before that test exists, and that will run it once it is there.

"""
RULES = """Rules:
- Commit all of the work to the current branch, and leave no uncommitted or untracked files.
- Do not change anything in .tildone/.
- Do not switch branches and do not push.{approved}
"""
APPROVED = """ The user approved only these exceptions. Run one only if the task
  needs it, alone, exactly as it is written here and from the repository root:
{commands}"""
WORK = """Do the task below in this repository.

{body}

It is done when each of these commands exits 0 on the committed work:

{checks}

""" + RULES + """- Do not weaken, skip or special-case the checks.

The commands are run again after you finish. Only their results count.
"""
REPRODUCE = """Add a test that shows the bug below in this repository. Do not fix the bug: that is a
later step.

{body}

These commands passed before any work:

{checks}

On the committed work, at least one of them must fail because of the bug. None may fail for another reason, such
as a broken import, a typo or a style rule. A timeout does not count: a test for a hang needs its own, shorter
limit.
{expected}
""" + RULES + """- Change only tests. Every file that you add, change or delete now must stay as it is while the bug
  is fixed.

The commands are run again after you finish. Only their results count.
"""
EXPECTED = """
The output of each command that fails must contain this text, as an effect of the bug:

    {text}
"""
SHOWN = """
This task fixes a bug. At commit {commit}, these commands failed because of it:

{checks}
"""
FROZEN = """
The test for the bug is part of that commit. These files must stay exactly as they are there, so fix the bug in
other files:

{files}
"""
PUBLISHED = """
The commits will be published, but this task is private. Do not quote it, its checks, an approved command or the
name of the current branch in a file or a commit message.
"""
CONTINUE = """
An earlier run of this task was interrupted, so the branch may already hold part of the work. Look at
`git log`, `git diff` and `git status` first. These problems were found just now:

{problems}
"""
AGAIN = """The task is not done yet. These problems were found after your last turn:

{problems}

Fix them. The same rules apply, including committing all of the work to the current branch.
"""
STILL_REPRODUCING = "This is still the step that shows the bug. Do not fix the bug yet.\n"


class AgentError(Exception):
    pass


def first_prompt(card, approved=()):
    return WORK.format(body=card.body or card.title, checks=bullets(card.done_when), approved=exceptions(approved))


def exceptions(approved):
    commands = dict.fromkeys(command for command, _ in approved)
    return APPROVED.format(commands=textwrap.indent(bullets(commands), "  ")) if commands else ""


def prompt(task, problems, approved):
    """What a new session gets for the step that the task is in. `problems` are those that resume found."""
    text = (
        reproduce_prompt(task, approved) if task.reproducing
        else first_prompt(replace(task.card, done_when=task.checks), approved)
    )
    if task.reproduction:
        text += shown_prompt(task.reproduction)
    if task.place and task.private:
        text += PUBLISHED
    return text + (CONTINUE.format(problems="\n\n".join(problems)) if problems else "")


def reproduce_prompt(task, approved):
    return REPRODUCE.format(
        body=task.card.body or task.card.title,
        checks=bullets(check for check, old in zip(task.card.done_when, task.before) if old.ok),
        expected="" if task.expected is None else EXPECTED.format(text=task.expected),
        approved=exceptions(approved),
    )


def shown_prompt(shown):
    text = SHOWN.format(commit=shown.commit, checks=bullets(check for check, _ in shown.failed))
    if shown.files:
        text += FROZEN.format(files=bullets(f"{how}: {path}" for how, path in shown.files))
    return text


def bullets(items):
    return "\n".join(f"- {item}" for item in items)


def again(task, problems):
    return AGAIN.format(problems="\n\n".join(problems)) + (STILL_REPRODUCING if task.reproducing else "")


def propose(request, timeout, lock, fix):
    schema = json.dumps(CHECKS_SCHEMA)
    options = ["--tools", "Read,Glob,Grep", "--json-schema", schema]
    prompt = PROPOSE + (PROPOSE_FOR_FIX if fix else "") + "Task:\n\n" + request
    reply = call(prompt, options, timeout, lock)
    output = reply.get("structured_output")
    checks = output.get("checks") if isinstance(output, dict) else None
    # The user approves what the terminal shows, so nothing in a command may be invisible.
    if not checks or not all(isinstance(check, str) and check.isprintable() for check in checks):
        raise AgentError(f"the agent proposed unusable checks: {json.dumps(output)}")
    return tuple(check.strip() for check in checks)


def work(prompt, session, first, checks, settings, lock):
    approved = [command for command, _ in settings.approved]
    allow = ["Bash(git add *)", "Bash(git commit *)", *(f"Bash({command})" for command in [*checks, *approved])]
    hooks = [{"type": "command", "command": command} for command in rule_commands(settings, approved, checks)]
    claude_settings = {
        "permissions": {"allow": allow},
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": hooks}] if hooks else []},
    }
    options = [
        "--session-id" if first else "--resume", session,
        "--permission-mode", "acceptEdits",
        "--settings", json.dumps(claude_settings),
    ]
    call(prompt, options, settings.agent_timeout, lock)


def rule_commands(settings, approved, checks):
    commands = list(settings.commands.values())
    if settings.messages:
        given = {
            "messages": settings.messages, "approved": approved, "checks": checks,
            "root": os.getcwd(), "blocked": str(state.blocked_path()),
        }
        # By path and with -I, not -m: the working directory is the user's, and may hold modules of the same name.
        built_in = [sys.executable, "-I", str(HOOK), json.dumps(given)]
        commands.insert(0, shlex.join(built_in))
    return commands


def call(prompt, options, timeout, lock):
    command = ["claude", "-p", "--output-format", "json", *options]
    result = process.run(command, timeout, stdin=prompt, keep=(lock,))
    output = f"{result.stdout}\n{result.stderr}".strip()
    try:
        reply = json.loads(result.stdout)
    except ValueError:
        raise AgentError(f"the agent stopped without a JSON result ({result.outcome}):\n{output}")
    if not isinstance(reply, dict):
        raise AgentError(f"the agent's result is not a JSON object:\n{output}")
    if not result.ok or reply.get("is_error"):
        reason = f"{reply.get('result') or result.stdout}\n{result.stderr}".strip()
        raise AgentError(f"the agent failed ({result.outcome}):\n{reason}")
    return reply
