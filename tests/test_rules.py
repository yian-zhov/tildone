import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from tests.support import ROOT
from tildone.rules import unbounded_wait

HOOK = ROOT / "tildone/hook.py"
LOOP = "until test -f done.txt; do sleep 5; done"

BLOCKED = {
    "until": LOOP,
    "while true": "while true; do curl -s localhost:80; sleep 1; done",
    "only a success ends it": "while true; do test -f x && break; sleep 5; done",
    "sleep in the condition": "while sleep 5; do git fetch; done",
    "several lines": "cd app\nwhile ! grep -q DONE run.log\ndo\n  # wait\n  sleep 5\ndone\necho ok",
    "after &&": f"make && {LOOP} && echo ready",
    "in the background": f"({LOOP}; echo ready) &",
    "in a pipeline": f"{LOOP} | tail -5",
    "in a function": f"ready() {{ {LOOP}; }}; ready",
    "in an if": f"if test -d app; then {LOOP}; else echo no; fi",
    "in a case": f"case $1 in a|b) {LOOP};; *) echo no;; esac",
    "in a substitution": f'out="$({LOOP}; cat done.txt)"',
    "in backquotes": f"out=`{LOOP}`",
    "in a for loop": "for f in a b; do until test -f $f; do sleep 1; done; done",
    "bash -c": f"bash -c '{LOOP}'",
    "nested shells": f"""sh -c "bash -euo pipefail -c '{LOOP}'" """,
    "shell with options": f"nohup env A=1 /bin/bash -lc '{LOOP}' > log 2>&1 &",
    "timeout of zero": f"timeout 0 bash -c '{LOOP}'",
    "timeout around something else": f"timeout 60 make; {LOOP}",
    "timeout inside": "until timeout 5 curl -s localhost; do sleep 1; done",
    "heredoc for a shell": f"bash <<'EOF'\n{LOOP}\nEOF\n",
    "after a heredoc": f"cat > note <<EOF\nit's text\nEOF\n{LOOP}",
    "waiting for equality": 'until [ "$(curl -so x -w %{http_code} localhost)" -eq 200 ]; do sleep 1; done',
    "a count that ends nothing": "while true; do i=$((i+1)); echo $i; sleep 1; done",
    "a clock that ends nothing": "while true; do echo $SECONDS; sleep 1; done",
    "a bound on the inner loop only":
        "while true; do i=0; until [ $i = 3 ]; do i=$((i+1)); [ $i -ge 3 ] && break; sleep 1; done; done",
    "waiting for a process to start": "while ! kill -0 $(cat pid); do sleep 1; done",
    "waiting for a process to start, with ps": "until ps -p $pid; do sleep 1; done",
    "waiting for a process by name": "while pgrep -f '[m]ake test' >/dev/null; do sleep 5; done",
    "a number that a command reports": "until [ $(grep -c DONE run.log) -ge 3 ]; do sleep 5; done",
    "the same in arithmetic": "while (( $(wc -l < out.txt) < 3 )); do sleep 5; done",
    "a comment about a bound": "while true; do # until [ $i -lt 5 ]\nsleep 1; done",
}

ALLOWED = {
    "timeout": f"timeout 600 bash -c '{LOOP}'",
    "gtimeout with options": f"cd app && gtimeout -k 5 --signal=KILL 10m bash -c '{LOOP}'",
    "timeout around nested shells": f"""timeout 60 sh -c "bash -c '{LOOP}'" """,
    "timeout around a heredoc": f"timeout 60 bash <<'EOF'\n{LOOP}\nEOF",
    "deadline in the condition": "while [ $SECONDS -lt 60 ]; do test -f x && break; sleep 1; done",
    "deadline in the body":
        "end=$(($(date +%s)+60)); while ! test -f x; do [ $(date +%s) -gt $end ] && exit 1; sleep 1; done",
    "clock read into a variable":
        "while true; do now=$(date +%s); if (( now > end )); then break; fi; sleep 1; done",
    "counter in the condition": "i=0; while [ $i -lt 9 ]; do i=$((i+1)); sleep 1; done",
    "counter beside the condition": "until test -f x || [ $((n++)) -ge 9 ]; do sleep 1; done",
    "arithmetic condition": "while (( tries-- )); do sleep 1; done",
    "counter compared for equality": "until [ $i -eq 9 ]; do i=$((i+1)); sleep 1; done",
    "counter in the body":
        "until test -f x; do ((n+=1)); if [[ $n -gt 9 ]]; then echo late; exit 1; fi; sleep 1; done",
    "counter with expr": "while :; do n=`expr $n + 1`; test $n -ge 9 && break; sleep 1; done",
    "reads input": "while read -r line; do echo $line; sleep 1; done < list",
    "reads input with IFS": "cat list | while IFS= read -r line; do sleep 1; done",
    "getopts": "while getopts ab o; do sleep 1; done",
    "waits for a process to end": "while kill -0 $pid 2>/dev/null; do sleep 1; done",
    "until a process ends": "until ! kill -0 $pid; do sleep 1; done",
    "waits for a process to end, with ps": "until ! ps -p 123 >/dev/null; do sleep 1; done",
    "clock in the condition": "while [ $(date +%s) -lt $end ]; do sleep 1; done",
    "counter up to a command's output":
        "while [ $i -lt $(wc -l < list) ]; do i=$((i+1)); sleep 1; done",
    "for loop": "for i in $(seq 60); do test -f x && break; sleep 1; done",
    "arithmetic for loop": "for ((i=0; i<9; i++)); do sleep 1; done",
    "no sleep": "while ! make; do git pull; done",
    "sleep outside the loop": "while pop; do run; done; sleep 5",
    "sleep as an argument": "while next; do echo sleep 5; done",
    "double quotes": f'git commit -m "fix: {LOOP}"',
    "single quotes": f"grep -rn '{LOOP}' .",
    "a comment": f"make # {LOOP}\n# {LOOP}\necho ok",
    "heredoc for a file": f"cat > wait.sh <<'EOF'\n{LOOP}\nEOF\nchmod +x wait.sh",
    "indented heredoc": f"cat > wait.sh <<-EOF\n\t{LOOP}\n\tEOF\necho ok",
    "text for another program": f"python3 -c '{LOOP}'",
    "a script file": "bash wait.sh -c",
    "unclosed quote": f"{LOOP}; echo 'oops",
    "unclosed loop": "until test -f x; do sleep 5;",
    "unclosed heredoc": f"cat <<EOF\n{LOOP}",
    "stray done": f"{LOOP}; done",
    "unreadable inner text": """bash -c "until test -f x; do sleep 5; done; echo 'oops" """,
    "empty": "",
}


class UnboundedWaitTest(unittest.TestCase):
    def test_a_wait_without_a_bound_is_blocked(self):
        for name, command in BLOCKED.items():
            with self.subTest(name):
                self.assertIsNotNone(unbounded_wait.check(command))

    def test_everything_else_is_allowed(self):
        for name, command in ALLOWED.items():
            with self.subTest(name):
                self.assertIsNone(unbounded_wait.check(command))

    def test_the_message_names_the_loop_and_a_way_out(self):
        message = unbounded_wait.check(f"make; {LOOP}; echo ready")
        self.assertIn(f"\n    {LOOP}\n", message)
        self.assertIn("timeout 600 bash -c '", message)
        for line in message.splitlines():
            if line.startswith("    ") and line.strip() != LOOP:
                self.assertIsNone(unbounded_wait.check(line))

    def test_a_long_loop_is_shortened(self):
        command = f"while true; do echo {'x' * 5000}; sleep 1; done"
        message = unbounded_wait.check(command)
        self.assertLess(len(message), 1000)


class HookTest(unittest.TestCase):
    """The hook as Claude Code starts it: one process, JSON on stdin."""

    def hook(self, stdin, cwd=None, env=None, messages={"unbounded-wait": None}):
        given = {"messages": messages, "approved": [], "checks": [], "root": "/", "blocked": "/nowhere/blocked"}
        return subprocess.run(
            [sys.executable, "-I", str(HOOK), json.dumps(given)], input=stdin, cwd=cwd, env=env,
            capture_output=True, text=True, timeout=20,
        )

    def payload(self, command, **options):
        return json.dumps({"tool_name": "Bash", "tool_input": {"command": command, **options}, "cwd": "/"})

    def assert_denied(self, result, loop=LOOP):
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        self.assertEqual(output["permissionDecision"], "deny")
        self.assertIn(loop, output["permissionDecisionReason"])

    def test_a_blocked_command_is_denied_with_the_reason(self):
        self.assert_denied(self.hook(self.payload(LOOP)))

    def test_an_allowed_command_gets_no_answer(self):
        result = self.hook(self.payload("make test"))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_a_rule_that_is_not_named_does_not_run(self):
        result = self.hook(self.payload(LOOP), messages={})
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_a_monitor_looks_like_any_other_bash_call(self):
        loop = "while true; do echo tick; sleep 1; done"
        self.assert_denied(self.hook(self.payload(loop, description="Count ticks")), loop)
        result = self.hook(self.payload(f"timeout 600 bash -c '{loop}'", description="Count ticks"))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_the_timeout_of_a_bash_call_is_not_a_bound(self):
        self.assert_denied(self.hook(self.payload(LOOP, timeout=60000)))
        self.assert_denied(self.hook(self.payload(LOOP, timeout=60000, run_in_background=True)))

    def test_input_it_cannot_use_is_an_error(self):
        for stdin in (
            "", "{", "[]", "{}", '{"tool_input": {}, "cwd": "/"}', '{"tool_input": {"command": 1}, "cwd": "/"}',
            '{"tool_input": {"command": "make"}}',
        ):
            with self.subTest(stdin):
                result = self.hook(stdin)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertIn("tdn hook", result.stderr)

    def test_files_in_the_users_repository_are_not_imported(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = pathlib.Path(temp)
            trap = "import pathlib; pathlib.Path(__file__).with_suffix('.ran').touch()\n"
            (repo / "tildone/rules").mkdir(parents=True)
            for name in ("json.py", "re.py", "tildone/__init__.py", "tildone/rules/__init__.py"):
                (repo / name).write_text(trap)
            env = {**os.environ, "PYTHONPATH": str(repo)}
            self.assert_denied(self.hook(self.payload(LOOP), cwd=repo, env=env))
            self.assertEqual(list(repo.rglob("*.ran")), [])
