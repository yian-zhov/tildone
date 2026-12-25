"""The hook Claude Code runs before each Bash command: JSON on stdin, a denial on stdout.

Started as a file with `python -I`, so that nothing in the user's repository is imported. An error exits
with 2, which Claude Code treats as a refusal: a rule that cannot run never lets a command through.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tildone.rules import RULES  # noqa: E402


def main():
    call = json.load(sys.stdin)["tool_input"]
    if not isinstance(call["command"], str):
        raise TypeError("the command is not text")
    reasons = [reason for reason in (check(call) for check in RULES.values()) if reason]
    if reasons:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "\n\n".join(reasons),
            }
        }))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"tdn hook: {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(2)
