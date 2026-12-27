import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass


STOP = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
LISTING_LIMIT = 30  # seconds


@dataclass(frozen=True)
class Result:
    outcome: str
    stdout: str
    stderr: str
    seconds: float

    @property
    def ok(self):
        return self.outcome == "exit 0"

    @property
    def timed_out(self):
        return self.outcome.startswith("timed out")


def run(command, timeout, stdin="", merge=False, keep=(), env=None):
    # External: a child in the background can keep a pipe open, which would block its reader.
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as out, \
            tempfile.TemporaryFile() as err, undisturbed() as came:
        source.write(stdin.encode("utf-8"))
        source.seek(0)
        started = time.monotonic()
        child = subprocess.Popen(
            command,
            shell=isinstance(command, str),
            stdin=source,
            stdout=out,
            stderr=subprocess.STDOUT if merge else err,
            start_new_session=True,
            pass_fds=keep,
            env=env,
        )
        # Signals wait until the end: one that raises here could keep the child from being killed.
        while child.poll() is None and not came and time.monotonic() - started < timeout:
            time.sleep(0.02)
        if child.returncode is None:
            outcome = f"timed out after {timeout}s"
            _, missed = kill_tree(child)
            if missed:
                print(f"tdn: some commands may still be running, because {missed}", file=sys.stderr)
        else:
            outcome = f"exit {child.returncode}"
            kill_group(child.pid)
        return Result(outcome, read(out), read(err), time.monotonic() - started)


def kill_tree(child):
    """Kill the process and everything below it. Return their groups, and why some may be missing, or None."""
    groups, known, missed = {child.pid}, set(), None
    deadline = time.monotonic() + LISTING_LIMIT
    try:
        # A list is out of date as soon as it is made, and only a stopped process starts no others. So stop all that
        # is known until a list shows nothing new. Kill it only then: the children of a killed process get another
        # parent, and no list shows them below this one any more.
        while child.poll() is None:
            for group in groups:
                kill_group(group, signal.SIGSTOP)
            found = family(child.pid)
            if found <= known:
                break
            known |= found
            groups |= {group for _, group in found}
            # A process of another user cannot be stopped, so it can start new ones without end.
            if time.monotonic() > deadline:
                missed = "new ones kept starting"
                break
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        missed = f"`ps` failed: {error}"
    finally:
        for group in groups:
            kill_group(group)
        child.wait()
    return groups, missed


def family(root):
    """The process and everything below it, as pairs of a process and its group."""
    listed = subprocess.run(
        ["ps", "-axo", "pid=,ppid=,pgid="], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, check=True,
        timeout=LISTING_LIMIT, start_new_session=True,  # a Ctrl-C in the terminal must not end it
    )
    rows = [tuple(map(int, line.split())) for line in listed.stdout.splitlines()]
    pids = {root}
    while True:
        more = {pid for pid, parent, _ in rows if parent in pids} - pids
        if not more:
            return {(pid, group) for pid, _, group in rows if pid in pids}
        pids |= more


def kill_group(group, number=signal.SIGKILL):
    try:
        os.killpg(group, number)
    except (ProcessLookupError, PermissionError):
        # External: macOS reports a group of only zombies as a permission error.
        pass


@contextlib.contextmanager
def undisturbed():
    came = []
    before = {number: signal.getsignal(number) for number in STOP}
    before = {number: handler for number, handler in before.items() if handler is not signal.SIG_IGN}
    for number in before:
        signal.signal(number, lambda number, frame: came.append(number))
    try:
        yield came
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
        if came:
            signal.raise_signal(came[0])


def read(handle):
    handle.seek(0)
    return handle.read().decode("utf-8", "replace")
