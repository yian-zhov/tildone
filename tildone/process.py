"""Run one command in its own process group, with a time limit."""
import contextlib
import os
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass


STOP = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


@dataclass(frozen=True)
class Result:
    outcome: str  # "exit N" or "timed out after Ns"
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
    """Run an argument list, or a string as a shell command. Nothing it started outlives this call.

    The command inherits the file descriptors in `keep`.
    """
    # Files, not pipes: a background child that keeps a pipe open would block the reader.
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as out, \
            tempfile.TemporaryFile() as err:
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
        try:
            outcome = f"exit {child.wait(timeout)}"
        except subprocess.TimeoutExpired:
            outcome = f"timed out after {timeout}s"
        finally:
            kill_group(child.pid)
            child.wait()
        return Result(outcome, read(out), read(err), time.monotonic() - started)


def kill_group(group, number=signal.SIGKILL):
    try:
        os.killpg(group, number)
    except (ProcessLookupError, PermissionError):
        # Nothing is left to kill. macOS reports a group of only zombies as a permission error.
        pass


@contextlib.contextmanager
def undisturbed():
    """Let a signal wait for the end of the block, so that it leaves nothing half done."""
    came = []
    before = {number: signal.getsignal(number) for number in STOP}
    before = {number: handler for number, handler in before.items() if handler is not signal.SIG_IGN}
    for number in before:
        signal.signal(number, lambda number, frame: came.append(number))
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
        if came:
            signal.raise_signal(came[0])


def read(handle):
    handle.seek(0)
    return handle.read().decode("utf-8", "replace")
