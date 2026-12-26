"""The tasks of a group that run at this moment: a process for each one, what it says, and how it is stopped."""
import contextlib
import os
import selectors
import signal
import subprocess
import sys

from tildone.process import kill_group

STOP = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class Children:
    """Each process has a session of its own, so a signal from the terminal reaches only tdn, which passes it on."""

    def __init__(self, keep):
        self.keep = keep  # file descriptors that every process inherits
        self.processes = {}
        self.outputs = selectors.DefaultSelector()
        self.starting = False
        self.interrupted = False

    def start(self, name, command, directory):
        self.starting = True
        try:
            process = subprocess.Popen(
                command, cwd=directory, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                start_new_session=True, pass_fds=self.keep,
            )
            self.processes[name] = process
            self.outputs.register(process.stdout, selectors.EVENT_READ, (name, b""))
        finally:
            self.starting = False
        if self.interrupted:
            self.stop()
            raise KeyboardInterrupt

    def wait(self):
        """Print what the processes say until one of them has ended. Return its name and its exit code."""
        while True:
            for key, _ in self.outputs.select():
                name, begun = key.data
                data = os.read(key.fd, 65536)
                *lines, rest = (begun + data).split(b"\n")
                if not data:
                    self.outputs.unregister(key.fileobj)
                    key.fileobj.close()
                    say(name, [rest] if rest else [])
                    return name, self.processes.pop(name).wait()
                self.outputs.modify(key.fileobj, selectors.EVENT_READ, (name, rest))
                say(name, lines)

    def interrupt(self, number, frame):
        """Stop the tasks at the first signal, whatever tdn does at that moment. After it, only Ctrl-C counts."""
        if self.interrupted and number != signal.SIGINT:
            return
        first, self.interrupted = not self.interrupted, True
        if self.starting:
            return
        if first:
            self.stop()
        raise KeyboardInterrupt

    def stop(self):
        """Interrupt every task. What it does with that is the same as when it runs alone."""
        for process in self.processes.values():
            kill_group(process.pid, signal.SIGTERM)


def say(name, lines):
    for line in lines:
        sys.stdout.buffer.write(name.encode("ascii") + b": " + line + b"\n")
    sys.stdout.buffer.flush()


@contextlib.contextmanager
def running(lock):
    """However the block ends, no task runs after it, unless the user does not wait for the end of the tasks."""
    children = Children((lock,))
    ours = [number for number in STOP if signal.getsignal(number) is signal.default_int_handler]
    for number in ours:  # a signal that is ignored stays ignored
        signal.signal(number, children.interrupt)
    try:
        yield children
    finally:
        if not children.interrupted:
            children.stop()
        while children.processes:
            children.wait()
        if not children.interrupted:
            for number in ours:
                signal.signal(number, signal.default_int_handler)
