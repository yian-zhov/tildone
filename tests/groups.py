import json
import os
import shlex
import signal
import subprocess
import sys

from tests.support import ListTestCase, work_on

BRANCH = "tdn-group/a"
LOG = 'basename "$PWD" >> {log}'

GROUP_CLAUDE = """#!{python}
import json, os, pathlib, subprocess, sys
state = pathlib.Path(os.environ["FAKE_STATE"])
kind, _, card = os.path.basename(os.getcwd()).partition(".")[2].partition(".")
name = {{"tdn": card, "tdn-group": "acceptance"}}.get(kind, "home")
calls = state / "agents" / name
number = len(calls.read_text().splitlines()) if calls.exists() else 0
with calls.open("a") as log:
    log.write(json.dumps({{"args": sys.argv[1:], "prompt": sys.stdin.read()}}) + "\\n")
steps = dict(json.loads((state / "steps").read_text())).get(name)
if steps is None:
    steps = {{number: f"echo {{name}} > {{name}}.txt; git add {{name}}.txt; git commit -qm 'feat: {{name}}'"}}
elif number >= len(steps):
    sys.exit("fake claude: unexpected call")
os.environ["FAKE_CALLS"] = str(calls)
step = subprocess.run(["sh", "-c", steps[number]], stdout=subprocess.PIPE, text=True)
print(step.stdout or json.dumps({{"is_error": False, "result": "All done!"}}))
sys.exit(step.returncode)
"""


class GroupTestCase(ListTestCase):
    def setUp(self):
        super().setUp()
        (self.temp / "agents").mkdir()
        (self.bin / "claude").write_text(GROUP_CLAUDE.format(python=sys.executable))

    def given(self, names="abc", deps=None, done_when=None, **project):
        for name in names:
            self.card(name, *(deps or {}).get(name, ""), check=(done_when or {}).get(name))
        self.write(".tildone/config.json", json.dumps({"groups": True, **project}))
        self.commit_cards()

    def group(self, *args, steps=None):
        return self.tdn(*args, steps=self.from_now(steps), verb="group")

    def resume(self, *args, steps=None):
        return self.tdn(*args, steps=self.from_now(steps), verb="resume")

    def from_now(self, steps):
        return {name: ["exit 99"] * len(self.calls_of(name)) + list(each) for name, each in (steps or {}).items()}

    def started(self, *args, steps=None, verb="group", cwd=None, ignored=()):
        def as_from_a_terminal():
            for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                signal.signal(number, signal.SIG_IGN if number in ignored else signal.SIG_DFL)

        with (self.temp / "output").open("w") as output:
            process = subprocess.Popen(
                self.command(*args, steps=self.from_now(steps), verb=verb), cwd=cwd or self.repo, env=self.env,
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, start_new_session=True,
                preexec_fn=as_from_a_terminal,
            )
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def ended(self, process):
        code = process.wait(timeout=30)
        return subprocess.CompletedProcess(process.args, code, (self.temp / "output").read_text(), "")

    def calls_of(self, name):
        path = self.temp / "agents" / name
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def calls(self):
        return [call for path in sorted((self.temp / "agents").iterdir()) for call in self.calls_of(path.name)]

    def touch(self, name):
        return f"touch {shlex.quote(str(self.temp / name))}"

    def until(self, condition):
        return f"n=0; until {condition}; do n=$((n+1)); test $n -lt 600 || exit 98; sleep 0.05; done"

    def until_file(self, name):
        return self.until(f"test -e {shlex.quote(str(self.temp / name))}")

    def until_added(self, name):
        return self.until(f"git cat-file -e {BRANCH}:{name}.txt 2> /dev/null")

    def a_waits_for_the_checks_of_b(self, check, **project):
        slow = f"test -f b.txt || exit 1; {self.touch('checking')}; {self.until_added('a')}; {check}"
        self.given("ab", done_when={"b": slow}, **project)
        return {"a": [f"{self.until_file('checking')}; {work_on('a')}"]}

    def log(self):
        return LOG.format(log=shlex.quote(str(self.temp / "ran")))

    def ran(self):
        path = self.temp / "ran"
        return path.read_text().splitlines() if path.exists() else []

    def tree(self, name):
        return self.temp / f"repo.tdn.{name}"

    @property
    def acceptance(self):
        return self.temp / "repo.tdn-group.a"

    def trees(self):
        return sorted(path.name for path in self.temp.glob("repo.*"))

    def in_tree(self, path, *args):
        return self.git("-C", str(path), *args)

    def commit_in(self, path, name, text="more\n"):
        (path / name).write_text(text)
        self.in_tree(path, "add", name)
        self.in_tree(path, "commit", "-qm", f"feat: {name}")
        return self.in_tree(path, "rev-parse", "HEAD")

    def branches(self):
        return self.git("for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads").splitlines()

    def on_branch(self, revision, name):
        text = self.git("show", f"{revision}:.tildone/tasks/{name}.md")
        return next(line for line in text.splitlines() if line.startswith("status: "))[len("status: "):]

    def snapshot(self):
        return self.git("for-each-ref"), self.trees(), self.states(), self.list_file().exists(), len(self.calls())

    def assert_unchanged(self, run, code, *messages):
        before = self.snapshot()
        result = run()
        self.assert_exit(result, code)
        for message in messages:
            self.assertIn(message, result.stderr)
        self.assertEqual(self.snapshot(), before)
        return result

    def assert_delivered(self, result, *names):
        self.assert_exit(result, 0)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assert_cleaned_up()
        for name in names:
            self.assertIn("status: done\n", self.read(f".tildone/tasks/{name}.md"))
            receipt = self.read(f".tildone/receipts/{name}.md")
            self.assertIn(f"- Target branch: {BRANCH}\n", receipt)
            self.assertIn("after: exit 0", receipt)
        self.assertEqual(self.git("log", "-1", "--format=%s"), "chore: close group a")
        return self.read(".tildone/receipts/group.a.md")

    def assert_cleaned_up(self):
        self.assertEqual([name for name in self.branches() if name.startswith("tdn")], [])
        self.assertEqual(self.trees(), [])
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
        self.assertEqual(self.states(), [])
        self.assertFalse(self.list_file().exists())

    def assert_group_stopped(self, result, code, done, left):
        self.assert_exit(result, code)
        self.assertIn(f"On {BRANCH}: {done or 'none'}. Left: {left or 'none'}.\n", result.stdout)
        self.assertIn("To continue: tdn resume a\n", result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertTrue(self.list_file().exists())

    def wait_until_free(self):
        self.wait_for(self.unlocked, "the tasks to end")

    def is_running(self, name):
        try:
            os.kill(int((self.temp / name).read_text()), 0)
        except ProcessLookupError:
            return False
        return True
