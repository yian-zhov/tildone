"""A temporary repository and a scripted agent, shared by the tests that run tdn."""
import fcntl
import json
import os
import pathlib
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Stands in for `claude`. Call N runs steps[N] as a shell script in the working directory. Whatever the
# script prints replaces the normal JSON result, and its exit code becomes the agent's.
FAKE_CLAUDE = """#!{python}
import json, os, pathlib, subprocess, sys
state = pathlib.Path(os.environ["FAKE_STATE"])
calls = state / "calls"
number = len(calls.read_text().splitlines()) if calls.exists() else 0
with calls.open("a") as log:
    log.write(json.dumps({{"args": sys.argv[1:], "prompt": sys.stdin.read()}}) + "\\n")
steps = json.loads((state / "steps").read_text())
if number >= len(steps):
    sys.exit("fake claude: unexpected call")
os.environ["FAKE_CALLS"] = str(calls)
step = subprocess.run(["sh", "-c", steps[number]], stdout=subprocess.PIPE, text=True)
print(step.stdout or json.dumps({{"is_error": False, "result": "All done!"}}))
sys.exit(step.returncode)
"""
# Stands in for the Bash tool in an agent step: `call-bash COMMAND` asks the hooks of this session and runs the
# command only if none denies it. Every call and its answer go to the file `bash`.
FAKE_BASH = """#!{python}
import json, os, pathlib, subprocess, sys
state, command = pathlib.Path(os.environ["FAKE_STATE"]), sys.argv[1]
args = json.loads(pathlib.Path(os.environ["FAKE_CALLS"]).read_text().splitlines()[-1])["args"]
payload = json.dumps({{"tool_name": "Bash", "tool_input": {{"command": command}}, "cwd": os.getcwd()}})
reasons = []
for entry in json.loads(args[args.index("--settings") + 1])["hooks"]["PreToolUse"]:
    for hook in entry["hooks"]:
        answer = subprocess.run(hook["command"], shell=True, input=payload, capture_output=True, text=True)
        if answer.returncode:
            reasons.append(answer.stderr)
        elif answer.stdout:
            reasons.append(json.loads(answer.stdout)["hookSpecificOutput"]["permissionDecisionReason"])
with (state / "bash").open("a") as log:
    log.write(json.dumps({{"command": command, "reasons": reasons}}) + "\\n")
if not reasons:
    subprocess.run(["sh", "-c", command], stdout=subprocess.DEVNULL)
"""
WORK = "echo hello > out.txt; git add out.txt; git commit -qm 'feat: add out'"
CHECK = "test -f out.txt"
# In an agent step or a Git hook, tdn is the grandparent of the shell.
KILL_TDN = "kill -9 $(ps -o ppid= -p $PPID)"
CARD = """---
id: {id}
title: Add out
status: {status}
deps:{deps}
done_when:
- test -f out.txt
---

Add out, please.
"""


class RunTestCase(unittest.TestCase):
    """Every test has its own repository, so the classes can run in separate processes."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = pathlib.Path(temp.name).resolve()
        self.repo, self.bin = self.temp / "repo", self.temp / "bin"
        self.repo.mkdir()
        self.bin.mkdir()
        for name, script in (("claude", FAKE_CLAUDE), ("call-bash", FAKE_BASH)):
            (self.bin / name).write_text(script.format(python=sys.executable))
            (self.bin / name).chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "PYTHONPATH": str(ROOT),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "FAKE_STATE": str(self.temp),
            "XDG_CONFIG_HOME": str(self.temp / "config"),  # never the real user's configuration
        }
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.write("README", "start\n")
        self.git("add", ".")
        self.git("commit", "-qm", "chore: start")
        self.base = self.git("rev-parse", "main")

    def git(self, *args):
        result = subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read(self, name):
        return (self.repo / name).read_text(encoding="utf-8")

    def configure(self, user=None, project=None):
        self.user_file = self.temp / "config/tildone/config.json"
        self.project_file = self.repo / ".tildone/config.json"
        for path, value in ((self.user_file, user), (self.project_file, project)):
            path.unlink(missing_ok=True)
            if value is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(value if isinstance(value, str) else json.dumps(value))

    def settings(self, number=0):
        """The settings that the agent got in one call."""
        args = self.calls()[number]["args"]
        return json.loads(args[args.index("--settings") + 1])

    def command(self, *args, steps=(), verb="run"):
        (self.temp / "steps").write_text(json.dumps(steps))
        return [sys.executable, "-m", "tildone", verb, *args]

    def tdn(self, *args, steps=(), stdin="", cwd=None, verb="run"):
        return subprocess.run(
            self.command(*args, steps=steps, verb=verb), cwd=cwd or self.repo, env=self.env,
            input=stdin, capture_output=True, text=True, timeout=60,
        )

    def resume(self, *args, steps=(), stdin=""):
        """Resume with agent steps that follow the calls already made."""
        steps = ["exit 99"] * len(self.calls()) + list(steps)
        return self.tdn(*args, steps=steps, stdin=stdin, verb="resume")

    def hook(self, name, script):
        path = self.repo / ".git/hooks" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)
        return path

    def kill_from_hook(self, name, condition, *args, steps, status=0, verb="run"):
        """Run tdn and kill it from a Git hook, the first time that the condition holds there."""
        pid = self.temp / "git-pid"
        hook = self.hook(
            name, f"{condition} || exit 0\n{KILL_TDN}\necho $PPID > {shlex.quote(str(pid))}\nexit {status}"
        )
        result = self.tdn(*args, steps=steps, verb=verb)
        self.assertEqual(result.returncode, -9, result.stdout + result.stderr)
        self.wait_for(lambda: pid.exists() and pid.read_text().strip(), "the hook")
        self.assert_dies(pid)
        hook.unlink()

    def wait_for(self, condition, what):
        deadline = time.monotonic() + 20
        while not condition():
            self.assertLess(time.monotonic(), deadline, f"timed out waiting for {what}")
            time.sleep(0.05)

    def unlocked(self):
        with open(self.repo / ".git/tildone/lock") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
        return True

    def states(self):
        return sorted(path.name for path in (self.repo / ".git/tildone").glob("*.json"))

    def calls(self):
        path = self.temp / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def bash_calls(self):
        """What the agent tried with `call-bash`: each command, and why it was denied or an empty text."""
        path = self.temp / "bash"
        calls = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [(call["command"], "\n".join(call["reasons"])) for call in calls]

    def assert_exit(self, result, code):
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)

    def assert_done(self, result, card="add-out"):
        self.assert_exit(result, 0)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.git("branch", "--list", "tdn/*"), "")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("status: done\n", self.read(f".tildone/tasks/{card}.md"))
        self.assertNotIn(f"{card}.json", self.states())

    def assert_open(self, result, card="add-out"):
        self.assert_exit(result, 1)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("branch", "--show-current"), f"tdn/{card}")
        self.assertIn("status: active\n", self.read(f".tildone/tasks/{card}.md"))
        self.assertFalse((self.repo / ".tildone/receipts").exists())
        self.assertIn(f"tdn/{card}", result.stderr)
        self.assertIn(f"tdn resume {card}", result.stderr)

    def assert_refused(self, result, message, calls=0):
        self.assert_exit(result, 2)
        self.assertIn(message, result.stderr)
        self.assertEqual(len(self.calls()), calls)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("branch", "--list", "tdn/*"), "")

    def assert_dies(self, pid_file):
        pid = int(pid_file.read_text())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        os.kill(pid, signal.SIGKILL)
        self.fail(f"process {pid} is still running")


def work_on(name):
    """An agent step that does the work of a card in ListTestCase."""
    return f"echo {name} > {name}.txt; git add {name}.txt; git commit -qm 'feat: {name}'"


class ListTestCase(RunTestCase):
    """Several cards. Each one is done when the file with its name exists."""

    def card(self, name, *deps, status="open", check=None):
        text = CARD.format(id=name, status=status, deps="".join(f"\n- {dep}" for dep in deps))
        self.write(f".tildone/tasks/{name}.md", text.replace(CHECK, check or f"test -f {name}.txt"))

    def commit_cards(self):
        self.git("add", ".tildone")
        self.git("commit", "-qm", "docs: add cards")
        self.base = self.git("rev-parse", "main")

    def make_private(self):
        self.write(".git/info/exclude", ".tildone/\n")

    def list_file(self):
        return self.repo / ".git/tildone/list"

    def saved_list(self):
        return json.loads(self.list_file().read_text())

    def commits(self):
        """The commits of main by their subject, the newest first."""
        lines = self.git("log", "--format=%s%x09%H", "main").splitlines()
        return dict(line.split("\t") for line in lines)

    def closed(self):
        """The cards in the order in which they were delivered."""
        prefix = "chore: close task "
        return [subject[len(prefix):] for subject in reversed(self.commits()) if subject.startswith(prefix)]

    def assert_finished(self, result, *names):
        """Every card is delivered, and nothing is left of the list."""
        self.assert_exit(result, 0)
        self.assertIn(f"All {len(names)} tasks are done: {', '.join(names)}.", result.stdout)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.git("branch", "--list", "tdn/*"), "")
        self.assertEqual(self.states(), [])
        self.assertFalse(self.list_file().exists())
        for name in names:
            self.assertIn("status: done\n", self.read(f".tildone/tasks/{name}.md"))
            self.assertIn("after: exit 0", self.read(f".tildone/receipts/{name}.md"))

    def assert_stopped(self, result, code, text, branch="main"):
        """The list stopped with this report, on this branch, and can be resumed."""
        self.assert_exit(result, code)
        self.assertIn(text, result.stdout)
        self.assertEqual(self.git("branch", "--show-current"), branch)
        self.assertTrue(self.list_file().exists())

    def assert_not_started(self, result, message, calls=0):
        """Refused, and nothing was created."""
        self.assert_refused(result, message, calls=calls)
        self.assertEqual(self.states(), [])
        self.assertFalse(self.list_file().exists())
