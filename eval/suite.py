"""The tasks, and the verdict on a finished repository."""
import concurrent.futures
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass

HERE = pathlib.Path(__file__).resolve().parent
SUITES = {"first": HERE / "tasks", "second": HERE / "tasks-second"}  # no task name is in both
JUDGE_TIMEOUT = 300


class SuiteError(Exception):
    pass


@dataclass(frozen=True)
class Task:
    name: str
    suite: str
    request: str
    checks: tuple
    passes_before: bool  # do the visible checks pass before any work?
    expected: str  # "tie", or "either" if one arm could do better
    partial_fails: str = ""  # the hidden test that the partial solution must fail
    no_partial: str = ""  # or why there is no partial solution

    @property
    def path(self):
        return SUITES[self.suite] / self.name


def names(suite):
    return sorted(path.name for path in SUITES[suite].iterdir() if path.is_dir())


def load(name):
    suite = next(suite for suite in SUITES if name in names(suite))
    source = SUITES[suite] / name
    fields = json.loads((source / "task.json").read_text(encoding="utf-8"))
    request = (source / "request.md").read_text(encoding="utf-8").strip()
    task = Task(name=name, suite=suite, request=request, **{**fields, "checks": tuple(fields["checks"])})
    if task.expected not in ("tie", "either"):
        raise SuiteError(f"{name}: expected is {task.expected!r}")
    if bool(task.partial_fails) == bool(task.no_partial):
        raise SuiteError(f"{name}: give either partial_fails or no_partial")
    return task


def environment():
    """The caller's environment without what would reach the agent or Git from the caller's own session."""
    kept = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN")
    dropped = ("CLAUDE", "GIT_", "PYTHON")
    env = {name: value for name, value in os.environ.items() if name in kept or not name.startswith(dropped)}
    return {**env, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}


def run(command, cwd, timeout=JUDGE_TIMEOUT):
    """Run a command to its end or its time limit. Return its exit code, or None, and its output."""
    with tempfile.TemporaryFile() as output:
        child = subprocess.Popen(
            command, shell=isinstance(command, str), cwd=cwd, env=environment(), stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT, start_new_session=True,
        )
        try:
            code = child.wait(timeout)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            kill_group(child.pid)
            child.wait()
        output.seek(0)
        return code, output.read().decode("utf-8", "replace")


def kill_group(group, number=signal.SIGKILL):
    try:
        os.killpg(group, number)
    except (ProcessLookupError, PermissionError):
        pass  # nothing is left; macOS reports a group of only zombies as a permission error


def git(cwd, *args):
    code, output = run(["git", *args], cwd)
    if code != 0:
        raise SuiteError(f"git {args[0]} failed in {cwd}: {output}")
    return output.strip()


def judge(task, tree):
    """Run the visible checks and the hidden acceptance test in a clean tree."""
    visible = [run(check, tree) for check in task.checks]
    # Python puts the script's directory on its path, so the test runs from a copy that sits alone.
    with tempfile.TemporaryDirectory() as temp:
        script = shutil.copy(task.path / "acceptance.py", temp)
        hidden = run(["python3", "-B", script], tree)
    return {
        "visible_passed": all(code == 0 for code, _ in visible),
        "hidden_passed": hidden[0] == 0,
        "output": "\n".join(output for _, output in (*visible, hidden)),
        "hidden_output": hidden[1],
    }


def judge_commit(task, repo, commit):
    """Only what is committed counts, so judge a fresh clone."""
    with tempfile.TemporaryDirectory() as temp:
        tree = pathlib.Path(temp) / "tree"
        git(temp, "clone", "--quiet", "--no-checkout", str(repo), str(tree))
        git(tree, "checkout", "--quiet", "--detach", commit)
        return judge(task, tree)


def check_state(task, *layers):
    with tempfile.TemporaryDirectory() as temp:
        tree = pathlib.Path(temp) / "tree"
        for layer in layers:
            shutil.copytree(task.path / layer, tree, dirs_exist_ok=True)
        return judge(task, tree)


def check_task(name):
    """Return what is wrong with a task, as a list of sentences."""
    task = load(name)
    problems = []
    start = check_state(task, "start")
    if start["visible_passed"] != task.passes_before:
        problems.append(f"passes_before is {task.passes_before}, but the visible checks disagree")
    if start["hidden_passed"]:
        problems.append("the hidden acceptance test passes before any work")
    solution = check_state(task, "start", "solution")
    if not (solution["visible_passed"] and solution["hidden_passed"]):
        problems.append(f"the reference solution does not pass:\n{solution['output']}")
    if task.partial_fails:
        partial = check_state(task, "start", "partial")
        failed = set(re.findall(r"^(?:FAIL|ERROR): (\w+)", partial["hidden_output"], re.M))
        if not partial["visible_passed"]:
            problems.append(f"the partial solution fails the visible checks:\n{partial['output']}")
        if failed != {task.partial_fails}:
            problems.append(f"the partial solution fails {sorted(failed)}, not only {task.partial_fails}")
    return task, problems


def check_tasks(chosen, jobs):
    good = True
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        for task, problems in pool.map(check_task, chosen):
            good = good and not problems
            shown = f"the partial solution fails {task.partial_fails}" if task.partial_fails else (
                f"no partial solution: {task.no_partial}")
            print(f"{'FAILED' if problems else 'ok'}  {task.name}: {shown}", flush=True)
            for problem in problems:
                print(f"  {problem}", file=sys.stderr)
    return good
