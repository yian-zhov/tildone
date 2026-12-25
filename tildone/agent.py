"""Start Claude Code and read its answer. Nothing it says counts as evidence."""
import json
import pathlib
import shlex
import sys

from tildone import process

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

Task:

"""
WORK = """Do the task below in this repository.

{body}

It is done when each of these commands exits 0 on the committed work:

{checks}

Rules:
- Commit all of the work to the current branch, and leave no uncommitted or untracked files.
- Do not change anything in .tildone/.
- Do not switch branches and do not push.
- Do not weaken, skip or special-case the checks.

The commands are run again after you finish. Only their results count.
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


class AgentError(Exception):
    pass


def first_prompt(card):
    checks = "\n".join(f"- {check}" for check in card.done_when)
    return WORK.format(body=card.body or card.title, checks=checks)


def continue_prompt(card, problems):
    return first_prompt(card) + CONTINUE.format(problems="\n\n".join(problems))


def again(problems):
    return AGAIN.format(problems="\n\n".join(problems))


def propose(request, timeout, lock):
    schema = json.dumps(CHECKS_SCHEMA)
    options = ["--tools", "Read,Glob,Grep", "--json-schema", schema]
    reply = call(PROPOSE + request, options, timeout, lock)
    output = reply.get("structured_output")
    checks = output.get("checks") if isinstance(output, dict) else None
    # The user approves what the terminal shows, so nothing in a command may be invisible.
    if not checks or not all(isinstance(check, str) and check.isprintable() for check in checks):
        raise AgentError(f"the agent proposed unusable checks: {json.dumps(output)}")
    return tuple(check.strip() for check in checks)


def work(prompt, session, first, checks, settings, lock):
    allow = ["Bash(git add *)", "Bash(git commit *)", *(f"Bash({check})" for check in checks)]
    hooks = [{"type": "command", "command": command} for command in rule_commands(settings)]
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


def rule_commands(settings):
    commands = list(settings.commands.values())
    if settings.messages:
        # By path and with -I, not -m: the working directory is the user's, and may hold modules of the same name.
        built_in = [sys.executable, "-I", str(HOOK), json.dumps(settings.messages)]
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
