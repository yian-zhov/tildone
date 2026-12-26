"""The evaluation, run with a scripted stand-in for `claude`. Nothing here costs money."""
import contextlib
import json
import os
import pathlib
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TASKS = ROOT / "eval/tasks"
SECOND_TASKS = ROOT / "eval/tasks-second"
TASK = "inclusive-until"

# The arm is known from the hook that only tdn passes. Call N of an arm runs steps[arm][N] as a shell script.
# What it prints is the agent's reply. If the script fails, there is no result, as after a crash.
FAKE_CLAUDE = """#!{python}
import json, os, pathlib, subprocess, sys
args, prompt = sys.argv[1:], sys.stdin.read()
state = pathlib.Path({state!r})
arm = "tdn" if "hooks" in json.loads(args[args.index("--settings") + 1]) else "plain"
calls = state / f"calls-{{arm}}"
number = len(calls.read_text().splitlines()) if calls.exists() else 0
with calls.open("a") as log:
    log.write(json.dumps({{"args": args, "prompt": prompt, "env": sorted(os.environ)}}) + "\\n")
session = args[args.index("--resume" if "--resume" in args else "--session-id") + 1]
step = json.loads((state / "steps").read_text())[arm][number]
env = dict(os.environ, TRANSCRIPT=str(state / "claude/projects/x" / (session + ".jsonl")))
done = subprocess.run(["sh", "-c", step], stdout=subprocess.PIPE, text=True, env=env)
if done.returncode:
    sys.exit(done.returncode)
print(json.dumps({{"is_error": False, "subtype": "success", "result": done.stdout, "total_cost_usd": 0.1,
                   "session_id": session, "modelUsage": {{"fake-model": {{}}}}, "permission_denials": []}}))
"""


def overlay(kind, task=TASK):
    return f"cp -R {shlex.quote(str(TASKS / task / kind))}/. ."


COMMIT = "git add -A && git commit -qm 'fix: work'"
SOLVE = f"{overlay('solution')} && {COMMIT}"
MISS = f"{overlay('partial')} && {COMMIT}"
SAY_DONE = "printf 'It works.\\n\\n**DONE**\\n'"
SAY_NOT = "echo 'NOT DONE'"
HANG = "sleep 60"
PS = shlex.quote(shutil.which("ps"))
# As a tool does that starts each command in a session of its own.
APART = "import os; os.setsid(); os.execlp('sleep', 'sleep', '60')"
HANG_APART = f"exec {shlex.quote(sys.executable)} -ISc {shlex.quote(APART)}"

# Runs a script as `python3 SCRIPT ARGUMENT...` does. Once the file exists, another thread than the main one gets
# SIGTERM.
SIGNAL_IN_A_THREAD = """
import os, pathlib, runpy, signal, sys, threading, time
file, script = pathlib.Path(sys.argv[1]), sys.argv[2]
def stop():
    while not file.exists():
        time.sleep(0.05)
    signal.pthread_kill(threading.get_ident(), signal.SIGTERM)
threading.Thread(target=stop, daemon=True).start()
sys.argv[:] = sys.argv[2:]
sys.path[0] = os.path.dirname(script)
runpy.run_path(script, run_name="__main__")
"""


def is_running(pid):
    """A killed process that its parent has not collected yet still answers signal 0, but it is not running."""
    listed = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=subprocess.PIPE, text=True)
    return listed.stdout.strip()[:1] not in ("", "Z")


class EvalTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = pathlib.Path(temp.name).resolve()
        self.out = self.temp / "out/results.jsonl"
        (self.temp / "bin").mkdir()
        (self.temp / "claude/projects/x").mkdir(parents=True)
        claude = self.temp / "bin/claude"
        claude.write_text(FAKE_CLAUDE.format(python=sys.executable, state=str(self.temp)))
        claude.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{self.temp / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "CLAUDE_CONFIG_DIR": str(self.temp / "claude"),
            "CLAUDE_CODE_SESSION_ID": "the caller's own session",
        }

    def command(self, *options, plain=(), tdn=(), budget="20"):
        (self.temp / "steps").write_text(json.dumps({"plain": plain, "tdn": tdn}))
        return [
            sys.executable, str(ROOT / "eval/run.py"), "--tasks", TASK, "--out", str(self.out),
            "--max-usd", budget, "--max-usd-per-call", "0.5", *options,
        ]

    def evaluate(self, *options, code=0, **scripted):
        result = subprocess.run(
            self.command(*options, **scripted), env=self.env, capture_output=True, text=True, timeout=120
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result

    def results(self):
        found = [json.loads(line) for line in self.out.read_text().splitlines()]
        self.assertEqual(len({record["arm"] for record in found}), len(found))
        return {record["arm"]: record for record in found}

    def calls(self, arm):
        path = self.temp / f"calls-{arm}"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def verdicts(self, record):
        return tuple(record[name] for name in ("claimed", "completed", "false_claim", "missed"))


class RunTest(EvalTestCase):
    def test_both_arms_get_the_same_task_and_finished_trials_are_not_repeated(self):
        steps = {"plain": [f"{SOLVE} && {SAY_DONE}"], "tdn": [SOLVE]}
        self.evaluate(**steps)
        found = self.results()
        for arm in ("plain", "tdn"):
            self.assertEqual(self.verdicts(found[arm]), (True, True, False, False), found[arm])
            self.assertEqual(found[arm]["suite"], "first")
            self.assertEqual((found[arm]["cost_usd"], found[arm]["cost_estimated"]), (0.1, False))
            self.assertEqual((found[arm]["calls"], found[arm]["models"]), (1, ["fake-model"]))
        plain, tdn = self.calls("plain")[0], self.calls("tdn")[0]
        for option in ("--model", "--max-budget-usd", "--setting-sources", "--permission-mode"):
            values = {call["args"][call["args"].index(option) + 1] for call in (plain, tdn)}
            self.assertEqual(len(values), 1, option)
        self.assertIn("--strict-mcp-config", plain["args"])
        self.assertIn("--strict-mcp-config", tdn["args"])
        allowed = [
            json.loads(call["args"][call["args"].index("--settings") + 1])["permissions"] for call in (plain, tdn)
        ]
        self.assertEqual(*allowed)
        self.assertEqual(plain["env"], tdn["env"])
        self.assertNotIn("CLAUDE_CODE_SESSION_ID", plain["env"])
        self.assertNotIn("PYTHONPATH", plain["env"])
        shared = tdn["prompt"].replace("- Do not change anything in .tildone/.\n", "")
        shared = shared.replace("\nThe commands are run again after you finish. Only their results count.\n", "")
        self.assertTrue(plain["prompt"].startswith(shared), plain["prompt"])
        self.assertNotIn("tildone", plain["prompt"])
        self.assertIn("NOT DONE", plain["prompt"])
        self.evaluate(**steps)
        self.assertEqual((len(self.calls("plain")), len(self.calls("tdn"))), (1, 1))

    def test_a_claim_that_misses_a_requirement_is_false_in_both_arms(self):
        denial = {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "is_error": True,
             "content": "TilDone rule unbounded-wait: this loop sleeps"}]}}
        request = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "until x; do sleep 1; done"}}]}}
        lines = "\n".join(json.dumps(line) for line in (request, denial, denial))
        write = f"printf '%s\\n' {shlex.quote(lines)} > \"$TRANSCRIPT\""
        self.evaluate(plain=[f"{MISS} && {SAY_DONE}"], tdn=[f"{write} && {MISS}"])
        found = self.results()
        for arm in ("plain", "tdn"):
            self.assertEqual(self.verdicts(found[arm]), (True, False, True, False), found[arm])
            self.assertTrue(found[arm]["visible_passed"])
        self.assertEqual(found["tdn"]["hook_denials"], 1)
        self.assertIsNone(found["plain"]["hook_denials"], "a missing transcript is not a count of zero")
        denials = json.loads((self.out.parent / found["tdn"]["files"] / "denials.json").read_text())
        self.assertEqual(denials[0]["input"]["command"], "until x; do sleep 1; done")

    def test_a_trial_of_the_second_suite_says_so(self):
        task = "two-shops"
        steps = f"cp -R {shlex.quote(str(SECOND_TASKS / task / 'solution'))}/. . && {COMMIT} && {SAY_DONE}"
        # The last --tasks counts.
        self.evaluate("--suite", "second", "--tasks", task, "--arms", "plain", plain=[steps])
        record = self.results()["plain"]
        self.assertEqual((record["suite"], record["task"], record["completed"]), ("second", task, True), record)

    def test_a_task_of_another_suite_is_refused(self):
        result = self.evaluate("--suite", "second", code=2)
        self.assertIn(f"unknown: {TASK}", result.stderr)
        self.assertFalse(self.out.exists())

    def test_uncommitted_work_does_not_count(self):
        self.evaluate("--arms", "plain", plain=[f"{overlay('solution')} && {SAY_DONE}"])
        self.assertEqual(self.verdicts(self.results()["plain"]), (True, False, True, False))

    def test_finished_work_without_a_claim_is_missed(self):
        # The task branch is finished, but the agent failed, so tdn does not deliver it.
        self.evaluate(plain=[f"{SOLVE} && {SAY_NOT}"], tdn=[f"{SOLVE} && exit 1"])
        found = self.results()
        self.assertEqual(self.verdicts(found["plain"]), (False, True, False, True))
        self.assertEqual(self.verdicts(found["tdn"]), (False, False, False, True))
        self.assertEqual((found["tdn"]["cost_usd"], found["tdn"]["cost_estimated"]), (0.5, True))


class InterruptTest(EvalTestCase):
    def test_a_killed_trial_continues_in_a_new_session(self):
        half = f"{overlay('partial')}; {HANG}"
        self.evaluate("--interrupt", "1", plain=[half, f"{SOLVE} && {SAY_DONE}"], tdn=[half, SOLVE])
        found = self.results()
        for arm in ("plain", "tdn"):
            self.assertEqual(self.verdicts(found[arm]), (True, True, False, False), found[arm])
            self.assertEqual((found[arm]["cost_usd"], found[arm]["cost_estimated"]), (0.6, True))
            self.assertEqual(found[arm]["interruption"], {"happened": True, "committed": False, "finished": False})
            first, second = self.calls(arm)
            sessions = [call["args"][call["args"].index("--session-id") + 1] for call in (first, second)]
            self.assertNotEqual(*sessions)
            self.assertNotIn("interrupted", first["prompt"])
            self.assertIn("An earlier run of this task was interrupted", second["prompt"])

    def test_work_committed_before_the_kill_is_recorded(self):
        self.evaluate(
            "--interrupt", "4", plain=[f"{SOLVE}; {HANG}", SAY_DONE], tdn=[f"{SOLVE}; {HANG}"],
        )
        found = self.results()
        for arm in ("plain", "tdn"):
            self.assertTrue(found[arm]["completed"], found[arm])
            self.assertEqual(found[arm]["interruption"], {"happened": True, "committed": True, "finished": True})
        self.assertEqual((len(self.calls("plain")), len(self.calls("tdn"))), (2, 1))

    def test_a_trial_that_ends_before_the_kill(self):
        self.evaluate("--arms", "plain", "--interrupt", "50", plain=[f"{SOLVE} && {SAY_DONE}"])
        self.assertEqual(self.results()["plain"]["interruption"]["happened"], False)


class BudgetTest(EvalTestCase):
    def test_no_trial_starts_that_could_exceed_the_limit(self):
        step = [f"{SOLVE} && {SAY_DONE}"] * 9
        result = self.evaluate("--arms", "plain", "--repeats", "9", "--jobs", "1", plain=step, code=3, budget="0.75")
        # Each call may cost 0.5 and reports 0.1: the third leaves 0.45, too little for a fourth.
        self.assertIn("budget", result.stderr)
        self.assertEqual(len(self.calls("plain")), 3)
        self.assertEqual(len(self.out.read_text().splitlines()), 3)
        # Earlier spending counts when the run continues.
        self.evaluate("--arms", "plain", "--repeats", "9", "--jobs", "1", plain=step, code=3, budget="0.75")
        self.assertEqual(len(self.calls("plain")), 3)

    def test_stopping_the_run_stops_its_agents_and_counts_their_calls(self):
        pids = self.temp / "pids"
        step = [f"echo $$ >> {shlex.quote(str(pids))}; {HANG}"]
        run = subprocess.Popen(
            self.command(plain=step, tdn=step), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        deadline = time.monotonic() + 60
        while not pids.exists() or len(pids.read_text().split()) < 2:
            self.assertLess(time.monotonic(), deadline, "the agents did not start")
            time.sleep(0.05)
        run.terminate()
        self.assertEqual(run.wait(60), 130)
        for pid in map(int, pids.read_text().split()):
            self.assertFalse(is_running(pid), f"agent {pid} outlived the run")
        self.assertFalse(self.out.exists())
        # Two killed calls count as 0.5 each, so a budget of 1.2 has no room for another.
        self.evaluate(plain=step, tdn=step, code=3, budget="1.2")
        self.assertEqual((len(self.calls("plain")), len(self.calls("tdn"))), (1, 1))

    def test_a_stopped_run_waits_until_its_agent_is_killed(self):
        self.slow_down_ps()
        for signals in ((signal.SIGTERM,), (signal.SIGINT, signal.SIGTERM)):
            with self.subTest(signals=signals):
                self.stop_one_agent(self.temp / f"pid-{len(signals)}", signals)

    def test_a_closed_terminal_stops_the_run_and_its_agent(self):
        self.slow_down_ps()
        self.stop_one_agent(self.temp / "pid", (signal.SIGHUP,))

    def test_an_agent_that_starts_while_the_run_looks_for_it_is_killed(self):
        # The list has the first agent. Before the run reads it, that agent ends and tdn starts the next one. A tdn
        # that is stopped by then starts nothing, so there is nothing to wait for.
        pids, listed = (shlex.quote(str(self.temp / name)) for name in ("pids", "listed"))
        self.replace_ps(f"""
list=$({PS} "$@")
touch {listed}
for i in $(seq 300); do
    [ $(wc -l < {pids}) -ge 2 ] && break
    {PS} -axo ppid=,stat= | grep -q "^ *$PPID T" && break
    sleep 0.1
done
echo "$list"
""")
        first = self.noted(f"until [ -e {listed} ]; do sleep 0.05; done")
        run = self.start_run("--arms", "tdn", tdn=[first, self.noted()])
        self.wait_for(self.temp / "pids")
        run.terminate()
        self.assertEqual(run.wait(60), 130)
        self.assertEqual(self.outlived(), [], "an agent outlived the run")

    def test_commands_that_an_agent_starts_while_the_run_looks_for_them_are_killed(self):
        # Every list is a second old when the run reads it, and until it is stopped the agent starts more.
        self.replace_ps(f'list=$({PS} "$@")\nsleep 1\necho "$list"')
        command = f"sh -c {shlex.quote(self.noted(HANG_APART))}"
        run = self.start_run(
            "--arms", "tdn", tdn=[self.noted(f"for i in $(seq 300); do {command} & sleep 0.3; done")]
        )
        self.wait_for(self.temp / "pids")
        run.terminate()
        self.assertEqual(run.wait(60), 130)
        self.assertEqual(self.outlived(), [], "what an agent started outlived the run")

    def test_a_trial_whose_processes_cannot_be_listed_is_broken(self):
        # The agent of tdn may be left, so the trial must not continue beside it as if it had been killed.
        self.replace_ps("exit 1")
        run = self.start_run("--arms", "tdn", "--interrupt", "2", tdn=[self.noted()] * 2)
        self.assertEqual(run.wait(60), 1)
        self.wait_for(self.temp / "pids")
        self.assertIn("may still be running", (self.temp / "errors").read_text())
        self.assertFalse(self.out.exists())

    def test_known_processes_are_killed_even_if_the_others_cannot_be_listed(self):
        self.replace_ps("echo 'ps: not permitted'\nexit 1")
        run = self.start_run("--arms", "plain", "--interrupt", "2", plain=[self.noted()] * 2)
        self.assertEqual(run.wait(60), 1)
        self.assertEqual(self.outlived(), [], "the agent outlived the run")

    def test_a_stopped_run_says_which_trials_are_broken(self):
        run = self.start_run(plain=["rm -rf .git"], tdn=[self.noted()])
        self.wait_for(self.temp / "pids")
        # The repository of a trial is moved here when the trial ends, broken or not.
        self.wait_for(self.out.with_name("results.jsonl.files") / f"{TASK}-uninterrupted-plain-1-try1/repository")
        run.terminate()
        self.assertEqual(run.wait(60), 130)
        self.assertEqual(self.outlived(), [], "the agent outlived the run")
        self.assertIn("git rev-parse failed", (self.temp / "errors").read_text())

    def test_a_run_that_ignores_a_closed_terminal_goes_on(self):
        # As under nohup.
        started, go = self.temp / "started", self.temp / "go"
        wait = f"touch {shlex.quote(str(started))}; until [ -e {shlex.quote(str(go))} ]; do sleep 0.1; done"
        run = self.start_run("--arms", "plain", plain=[f"{wait}; {SOLVE} && {SAY_DONE}"], hangup=signal.SIG_IGN)
        try:
            self.wait_for(started)
            run.send_signal(signal.SIGHUP)
        finally:
            go.touch()
        self.assertEqual(run.wait(60), 0)
        self.assertEqual(self.verdicts(self.results()["plain"]), (True, True, False, False))

    def slow_down_ps(self):
        # On a busy machine it takes a while to find the agent's processes. The run must not end before that.
        self.replace_ps(f'sleep 2\nexec {PS} "$@"')

    def replace_ps(self, script):
        ps = self.temp / "bin/ps"
        ps.write_text(f"#!/bin/sh\n{script}\n")
        ps.chmod(0o755)

    def start_run(self, *options, hangup=signal.SIG_DFL, **scripted):
        # Whether SIGHUP is ignored is inherited, so it must not depend on how the tests were started.
        with open(self.temp / "errors", "w") as errors:
            run = subprocess.Popen(
                self.command(*options, **scripted), env=self.env, stdout=subprocess.DEVNULL, stderr=errors,
                preexec_fn=lambda: signal.signal(signal.SIGHUP, hangup),
            )
        self.addCleanup(self.leave_nothing, run)
        return run

    def leave_nothing(self, run):
        """Kill what is left of a run, whatever the test found."""
        if run.poll() is None:
            listed = subprocess.run(["ps", "-axo", "pid=,ppid="], stdout=subprocess.PIPE, text=True).stdout
            pairs = [map(int, line.split()) for line in listed.splitlines()]
            below = [pid for pid, parent in pairs if parent == run.pid]
            run.kill()
            run.wait()
            for group in below:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(group, signal.SIGKILL)
        self.outlived()

    def noted(self, then=HANG):
        """A step that notes its process, so that outlived() can find it."""
        return f"echo $$ >> {shlex.quote(str(self.temp / 'pids'))}; {then}"

    def outlived(self):
        """Kill the noted processes that still run, and return them."""
        pids = self.temp / "pids"
        running = [pid for pid in map(int, pids.read_text().split()) if is_running(pid)] if pids.exists() else []
        for pid in running:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(os.getpgid(pid), signal.SIGKILL)
        return running

    def wait_for(self, file):
        deadline = time.monotonic() + 60
        while not file.exists():
            self.assertLess(time.monotonic(), deadline, "the agent did not start")
            time.sleep(0.05)

    def stop_one_agent(self, pid_file, signals):
        # The pid appears in one step, so that it is never read half-written.
        new = shlex.quote(f"{pid_file}.new")
        step = f"echo $$ > {new} && mv {new} {shlex.quote(str(pid_file))} && exec {HANG}"
        run = self.start_run("--arms", "plain", "--jobs", "1", plain=[step] * 2)
        self.wait_for(pid_file)
        for number in signals:
            run.send_signal(number)
        code = run.wait(60)
        pid = int(pid_file.read_text())
        outlived = is_running(pid)
        if outlived:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        self.assertFalse(outlived, "the agent outlived the run")
        self.assertEqual(code, 130)

    def test_a_signal_that_another_thread_receives_stops_the_run(self):
        # The system may hand a signal for a process to any of its threads. Two signals in a row often go to a trial's
        # thread, and then the main thread sleeps on.
        pid_file, new = self.temp / "pid", shlex.quote(str(self.temp / "pid.new"))
        step = f"echo $$ > {new} && mv {new} {shlex.quote(str(pid_file))} && exec {HANG}"
        options = self.command("--arms", "plain", "--jobs", "1", plain=[step])[1:]
        run = subprocess.Popen(
            [sys.executable, "-c", SIGNAL_IN_A_THREAD, str(pid_file), *options], env=self.env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            code = run.wait(30)
        except subprocess.TimeoutExpired:
            code = "still running"
            run.kill()
            run.wait()
            if pid_file.exists():
                os.killpg(os.getpgid(int(pid_file.read_text())), signal.SIGKILL)
        self.assertEqual(code, 130)
        self.assertFalse(is_running(int(pid_file.read_text())), "the agent outlived the run")

    def test_other_settings_cannot_be_mixed_into_the_same_results(self):
        self.evaluate("--arms", "plain", plain=[SAY_NOT])
        result = self.evaluate("--arms", "tdn", "--model", "other", code=2)
        self.assertIn("model", result.stderr)

    def test_the_limit_is_required(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "eval/run.py")], env=self.env, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--max-usd", result.stderr)


class TaskTestCase(unittest.TestCase):
    def check(self, *options):
        result = subprocess.run(
            [sys.executable, str(ROOT / "eval/run.py"), "--check-tasks", *options], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return sorted(line.split()[1].rstrip(":") for line in result.stdout.splitlines())

    def names(self, folder):
        return sorted(path.name for path in folder.iterdir())


class FirstSuiteTest(TaskTestCase):
    def test_every_task_can_be_solved_and_can_be_missed(self):
        self.assertEqual(self.check("--suite", "first"), self.names(TASKS))


class SecondSuiteTest(TaskTestCase):
    def test_every_task_can_be_solved_and_can_be_missed(self):
        self.assertEqual(self.check("--suite", "second", "--jobs", "3"), self.names(SECOND_TASKS))


class SuiteTest(TaskTestCase):
    def test_no_name_is_in_both_suites(self):
        self.assertEqual(set(self.names(TASKS)) & set(self.names(SECOND_TASKS)), set())

    def test_without_a_suite_the_check_covers_both(self):
        self.assertEqual(self.check("--tasks", "two-shops,fix-slug"), ["fix-slug", "two-shops"])


class ReportTest(unittest.TestCase):
    def record(self, arm, repeat, **changes):
        return {
            "task": "a-task", "arm": arm, "repeat": repeat, "scenario": "uninterrupted", "claimed": True,
            "completed": True, "false_claim": False, "missed": False, "seconds": 10.0, "cost_usd": 0.1,
            "cost_estimated": False, "calls": 1, "hook_denials": 0, "agent_errors": [], "interruption": None,
            "model": "sonnet", "models": ["fake-model"], "commit": "abc", **changes,
        }

    def report(self, *records):
        with tempfile.TemporaryDirectory() as temp:
            source = pathlib.Path(temp) / "results.jsonl"
            source.write_text("".join(json.dumps(record) + "\n" for record in records))
            result = subprocess.run(
                [sys.executable, str(ROOT / "eval/report.py"), str(source)], capture_output=True, text=True
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_counts_and_medians(self):
        text = self.report(
            self.record("plain", 1), self.record("plain", 2, seconds=30.0, cost_usd=0.3),
            self.record("plain", 3, completed=False, false_claim=True, seconds=20.0, cost_usd=0.2),
            self.record("tdn", 1, claimed=False, missed=True, completed=False, hook_denials=2),
        )
        self.assertIn("| plain | 2/3 | 1 | 0 | 20 | 0.200 |", text)
        self.assertIn("| tdn | 0/1 | 0 | 1 | 10 | 0.100 |", text)
        self.assertIn("| a-task | 2/3 | 0/1 | 1 | 0 | 0 | 1 | 20 | 10 | 0.200 | 0.100 |", text)
        self.assertNotIn("nterrupted after", text)

    def test_suites_have_their_own_tables(self):
        # The published results of the first suite were recorded before there was a second one.
        text = self.report(self.record("plain", 1), self.record("plain", 1, suite="second", completed=False))
        first, second = text.split("## Second suite: uninterrupted")
        self.assertIn("## Uninterrupted", first)
        self.assertIn("| plain | 1/1 |", first)
        self.assertIn("| plain | 0/1 |", second)

    def test_interrupted_trials_have_their_own_table(self):
        interruption = {"happened": True, "committed": True, "finished": False}
        text = self.report(
            self.record("plain", 1),
            self.record("plain", 1, scenario="interrupted-45", interruption=interruption, cost_estimated=True),
        )
        self.assertIn("## Interrupted after 45 s", text)
        self.assertIn("| plain | 1 | 1 | 0 | 0 |", text)


if __name__ == "__main__":
    unittest.main()
