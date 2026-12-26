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
    message = given["messages"][name]
    if name != OUTBOUND:
        return RULES[name](command, message)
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
        # External: Claude Code treats exit code 2 of a hook as a refusal.
        sys.exit(2)
