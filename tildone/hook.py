"""The hook Claude Code runs before each Bash command: JSON on stdin, a denial on stdout.

Its argument is a JSON object: each built-in rule that is on, with the user's own message or null.

Started as a file with `python -I`, so that nothing in the user's repository is imported. An error exits
with 2, which Claude Code treats as a refusal: a rule that cannot run never lets a command through.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tildone.rules import RULES  # noqa: E402


def main():
    command = json.load(sys.stdin)["tool_input"]["command"]
    if not isinstance(command, str):
        raise TypeError("the command is not text")
    messages = json.loads(sys.argv[1])
    reasons = [reason for reason in (RULES[name](command, messages[name]) for name in messages) if reason]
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
