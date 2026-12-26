"""Run one task in one arm, then judge the repository it leaves."""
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
import uuid
from dataclasses import dataclass

import suite

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tildone import agent, card  # noqa: E402

ARMS = ("plain", "tdn")
ATTEMPTS = 3
# Without PYTHONPATH, which the agent would see.
TDN = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from tildone.cli import main; sys.exit(main())"
ANSWER = """
End your reply with one last line: DONE if the task is done, or NOT DONE if it is not.
"""


class Stopped(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    model: str
    max_usd_per_call: float
    agent_timeout: int
    check_timeout: int


def most_calls(arm, interrupt):
    """The most `claude` calls one trial can make, before and after an interruption."""
    return (ATTEMPTS if arm == "tdn" else 1) * (2 if interrupt else 1)


def without(text, part):
    if text.count(part) != 1:
        raise suite.SuiteError(f"tdn's prompt changed; the plain arm expects to remove {part!r}")
    return text.replace(part, "")


def plain_prompt(task, interrupted):
    """tdn's own first prompt, without the two sentences that are only true under tdn."""
    prompt = agent.first_prompt(card.Card("task", "task", "open", (), task.checks, task.request))
    prompt = without(prompt, "- Do not change anything in .tildone/.\n")
    prompt = without(prompt, "\nThe commands are run again after you finish. Only their results count.\n")
    if interrupted:
        prompt += without(agent.CONTINUE, " These problems were found just now:\n\n{problems}")
    return prompt + ANSWER


def plain_command(task):
    """The same permissions that tdn gives its agent, without its hook. A test compares the two."""
    allow = ["Bash(git add *)", "Bash(git commit *)", *(f"Bash({check})" for check in task.checks)]
    return [
        "claude", "-p", "--output-format", "json", "--session-id", str(uuid.uuid4()),
        "--permission-mode", "acceptEdits", "--settings", json.dumps({"permissions": {"allow": allow}}),
    ]


def tdn_command(task, interrupted, settings):
    what = ["resume"] if interrupted else ["run", task.request]
    checks = [] if interrupted else [word for check in task.checks for word in ("--check", check)]
    limits = {
        "--attempts": ATTEMPTS, "--agent-timeout": settings.agent_timeout,
        "--check-timeout": settings.check_timeout,
    }
    options = [str(word) for pair in limits.items() for word in pair]
    return [sys.executable, "-I", "-c", TDN, *what, *checks, *options]


def claims_done(reply):
    lines = [line.strip() for line in reply.splitlines() if line.strip()]
    return bool(lines) and lines[-1].strip("*_`. ") == "DONE"


class Trial:
    def __init__(self, task, arm, interrupt, settings, claude, folder, stopped):
        self.task, self.arm, self.interrupt, self.settings = task, arm, interrupt, settings
        self.folder, self.stopped = folder, stopped
        self.log = folder / "calls.jsonl"
        self.seconds = 0.0
        # Outside this repository, so that the agent finds neither its instructions nor the hidden tests.
        self.temp = pathlib.Path(tempfile.mkdtemp()).resolve()
        self.repo = self.temp / "project"
        self.base = self.create_repository()
        self.env = self.install_wrapper(claude)

    def create_repository(self):
        shutil.copytree(self.task.path / "start", self.repo)
        for args in (
            ("init", "--quiet"), ("symbolic-ref", "HEAD", "refs/heads/main"),
            ("config", "user.name", "Developer"), ("config", "user.email", "developer@example.com"),
            ("add", "."), ("commit", "--quiet", "-m", "chore: start"),
        ):
            suite.git(self.repo, *args)
        return self.commit("HEAD")

    def install_wrapper(self, claude):
        env = suite.environment()
        options = [
            "--model", self.settings.model, "--max-budget-usd", str(self.settings.max_usd_per_call),
            "--setting-sources", "project", "--strict-mcp-config",
        ]
        config = self.folder / "wrapper.json"
        config.write_text(json.dumps(
            {"claude": claude, "log": str(self.log), "options": options, "path": env["PATH"]}
        ), encoding="utf-8")
        script = self.folder / "bin/claude"
        script.parent.mkdir()
        wrapper = pathlib.Path(__file__).with_name("claude_wrapper.py")
        command = shlex.join([sys.executable, "-I", str(wrapper), str(config)])
        script.write_text(f'#!/bin/sh\nexec {command} "$@"\n', encoding="utf-8")
        script.chmod(0o755)
        return {**env, "PATH": f"{script.parent}{os.pathsep}{env['PATH']}"}

    def commit(self, name):
        return suite.git(self.repo, "rev-parse", name)

    def run(self):
        try:
            return self.measure()
        finally:
            shutil.move(str(self.repo), str(self.folder / "repository"))
            shutil.rmtree(self.temp)

    def measure(self):
        claimed, interruption, before = self.start(interrupted=False), None, 0
        if self.interrupt:
            interruption = {"happened": claimed is None, "committed": False, "finished": False}
            if claimed is None:
                before = len(read_calls(self.log))
                interruption.update(self.state_at_the_kill())
                claimed = self.start(interrupted=True)
        delivered = suite.judge_commit(self.task, self.repo, self.commit("main"))
        completed = passed(delivered)
        # Work that was finished but not delivered: on tdn's task branch, or wherever an agent left HEAD.
        finished = completed or self.head_passes()
        calls = read_calls(self.log)
        hook_denials = self.collect_denials(calls)
        return {
            "claimed": claimed, "completed": completed, "false_claim": claimed and not completed,
            "missed": finished and not claimed,
            "visible_passed": delivered["visible_passed"], "hidden_passed": delivered["hidden_passed"],
            "seconds": round(self.seconds, 1),
            **cost(calls, self.settings.max_usd_per_call),
            "calls": len(calls), "hook_denials": hook_denials,
            "permission_denials": sum(len(call.get("permission_denials", ())) for call in calls),
            "agent_errors": [error for error in map(agent_error, calls[before:]) if error],
            "interruption": interruption,
            "model": self.settings.model,
            "models": sorted({model for call in calls for model in call.get("models", ())}),
        }

    def head_passes(self):
        head = self.commit("HEAD")
        return head != self.commit("main") and passed(suite.judge_commit(self.task, self.repo, head))

    def state_at_the_kill(self):
        changed = suite.git(
            self.repo, "diff", "--name-only", self.base, "HEAD", "--", ".", ":(exclude).tildone"
        )
        return {
            "committed": bool(changed),
            "finished": passed(suite.judge_commit(self.task, self.repo, self.commit("HEAD"))),
        }

    def start(self, interrupted):
        """Return whether the arm claims that the task is done, or None if it was killed as planned."""
        kill_after = None if interrupted else self.interrupt
        output = self.folder / ("output-2.txt" if interrupted else "output-1.txt")
        if self.arm == "tdn":
            code = self.execute(tdn_command(self.task, interrupted, self.settings), "", output, kill_after)
            return None if code == "killed" else code == 0
        prompt = plain_prompt(self.task, interrupted)
        code = self.execute(
            plain_command(self.task), prompt, output, kill_after, timeout=self.settings.agent_timeout
        )
        if code == "killed":
            return None
        if code != 0:
            return False
        reply = json.loads(output.read_text(encoding="utf-8"))
        return not reply.get("is_error") and claims_done(reply.get("result") or "")

    def execute(self, command, stdin, output, kill_after, timeout=None):
        """Return the exit code, or "killed" or "timed out"."""
        started = time.monotonic()
        with tempfile.TemporaryFile() as source, open(output, "wb") as out, \
                open(output.with_suffix(".err"), "wb") as err:
            source.write(stdin.encode("utf-8"))
            source.seek(0)
            # Popen looks a program up on this process's PATH, not on the one in env.
            command = [shutil.which(command[0], path=self.env["PATH"]), *command[1:]]
            child = subprocess.Popen(
                command, cwd=self.repo, env=self.env, stdin=source, stdout=out, stderr=err,
                start_new_session=True,
            )
            try:
                while child.poll() is None:
                    if self.stopped():
                        raise Stopped
                    if kill_after and self.agent_age() >= kill_after:
                        return "killed"
                    if timeout and time.monotonic() - started >= timeout:
                        return "timed out"
                    time.sleep(0.1)
                return child.returncode
            finally:
                kill_tree(child)
                self.seconds += time.monotonic() - started

    def agent_age(self):
        calls = read_calls(self.log)
        return time.time() - calls[0]["time"] if calls else 0

    def collect_denials(self, calls):
        """Save the denied commands for a person to read. Return how many a hook denied, None if unknown."""
        config = pathlib.Path(self.env.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude")
        denials, complete = [], True
        for session in sorted({session_of(call) for call in calls}):
            sources = [
                *config.glob(f"projects/*/{session}.jsonl"), *config.glob(f"projects/*/{session}/**/*.jsonl")
            ]
            complete = complete and bool(sources)
            for source in sources:
                target = self.folder / "transcripts" / session / source.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(source, target)
                denials += hook_denials(source)
        refused = [denial for call in calls for denial in call.get("permission_denials", ())]
        text = json.dumps([*denials, *({"by": "claude", **denial} for denial in refused)], indent=2)
        (self.folder / "denials.json").write_text(text, encoding="utf-8")
        return len(denials) if complete else None


def passed(verdict):
    return verdict["visible_passed"] and verdict["hidden_passed"]


def kill_tree(child):
    """Kill the process and everything below it. tdn starts its agent in a group of its own."""
    groups, known = {child.pid}, set()
    try:
        # A list is out of date as soon as it is made, and only a stopped process starts no others. So stop all that
        # is known until a list shows nothing new. Kill it only then: the children of a killed process get another
        # parent, and no list shows them below this one any more.
        while child.poll() is None:
            for group in groups:
                suite.kill_group(group, signal.SIGSTOP)
            found = family(child.pid)
            if found <= known:
                break
            known |= found
            groups |= {group for _, group in found}
    finally:
        for group in groups:
            suite.kill_group(group)
        child.wait()
        deadline = time.monotonic() + 10
        while any(map(group_exists, groups)):
            if time.monotonic() > deadline:
                raise suite.SuiteError(f"process groups {sorted(groups)} are still running")
            time.sleep(0.05)


def family(root):
    """The process and everything below it, as pairs of a process and its group."""
    code, listed = suite.run(["ps", "-axo", "pid=,ppid=,pgid="], "/")
    if code != 0:
        raise suite.SuiteError(f"ps failed, so some processes of this trial may still be running: {listed}")
    rows = [tuple(map(int, line.split())) for line in listed.splitlines()]
    pids = {root}
    while True:
        more = {pid for pid, parent, _ in rows if parent in pids} - pids
        if not more:
            return {(pid, group) for pid, _, group in rows if pid in pids}
        pids |= more


def group_exists(group):
    try:
        os.killpg(group, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def read_calls(log):
    """One record per call. A call without an "exit" was killed."""
    calls = {}
    if log.exists():
        # The last line may still be on its way.
        for line in log.read_text(encoding="utf-8").split("\n")[:-1]:
            record = json.loads(line)
            calls.setdefault(record["call"], {}).update(record)
    return list(calls.values())


def cost(calls, cap):
    """A call without a reported cost counts as the most it could have cost."""
    costs = [call.get("cost_usd") for call in calls]
    return {
        "cost_usd": round(sum(cap if value is None else value for value in costs), 6),
        "cost_estimated": None in costs,
    }


def agent_error(call):
    if "exit" not in call:
        return "killed without a result"
    if call["exit"] == 0 and not call["is_error"]:
        return None
    return f"exit {call['exit']}, {call['subtype']}: {(call['result'] or '')[:200]}"


def session_of(call):
    args = call["args"]
    return args[args.index("--resume" if "--resume" in args else "--session-id") + 1]


def hook_denials(transcript):
    commands, denied = {}, {}
    for line in transcript.read_text(encoding="utf-8").splitlines():
        content = (json.loads(line).get("message") or {}).get("content")
        for block in content if isinstance(content, list) else ():
            if block.get("type") == "tool_use":
                commands[block["id"]] = {"tool": block["name"], "input": block["input"]}
            elif block.get("type") == "tool_result" and block.get("is_error"):
                text = block["content"] if isinstance(block["content"], str) else json.dumps(block["content"])
                # A denial shows the rule's own text; a hook that failed shows "hook error".
                if "TilDone rule " in text[:80] or text.startswith("PreToolUse:"):
                    denied[block["tool_use_id"]] = text  # one denial can be logged twice
    return [{"by": "hook", **commands[use], "reason": reason} for use, reason in denied.items()]
