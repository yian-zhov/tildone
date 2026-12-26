"""The hook Claude Code runs before each Bash command: JSON on stdin, a denial on stdout.

Its argument is a JSON object that agent.py writes: each built-in rule that is on, with the user's own message
or null, the commands that the user approved, the checks of the task, the root of the working tree, and the file
for the outbound commands that are blocked.

Started as a file with `python -I`, so that nothing in the user's repository is imported. An error exits
with 2, which Claude Code treats as a refusal: a rule that cannot run never lets a command through.
"""
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tildone import blocked  # noqa: E402
from tildone.rules import OUTBOUND, RULES, unapproved_outbound  # noqa: E402


def main():
    call, given = json.load(sys.stdin), json.loads(sys.argv[1])
    command = call["tool_input"]["command"]
    if not isinstance(command, str):
        raise TypeError("the command is not text")
    in_root = os.path.realpath(call["cwd"]) == os.path.realpath(given["root"])
    judged = (judge(name, command, in_root, given) for name in given["messages"])
    reasons = [reason for reason in judged if reason]
    if reasons:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "\n\n".join(reasons),
            }
        }))


def judge(name, command, in_root, given):
    """Return why one rule blocks the command, or None."""
    message = given["messages"][name]
    if name != OUTBOUND:
        return RULES[name](command, message)
    # Only the whole call counts, and tdn runs the checks itself in any case.
    if in_root and command.strip() in [*given["approved"], *given["checks"]]:
        return None
    reason = RULES[name](command, message, given["approved"])
    if reason:
        blocked.record(given["blocked"], unapproved_outbound.find(command))
    return reason


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"tdn hook: {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(2)
