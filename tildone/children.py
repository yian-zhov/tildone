import contextlib
import os
import selectors
import signal
import subprocess
import sys

from tildone.process import STOP, kill_group, undisturbed


class Children:
    def __init__(self, keep):
        self.keep = keep
        self.processes = {}
        self.outputs = selectors.DefaultSelector()
        self.interrupted = False

    def start(self, name, command, directory):
        with undisturbed():
            process = subprocess.Popen(
                command, cwd=directory, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                start_new_session=True, pass_fds=self.keep,
            )
            self.processes[name] = process
            self.outputs.register(process.stdout, selectors.EVENT_READ, (name, b""))

    def wait(self):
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
        if self.interrupted and number != signal.SIGINT:
            return
        if not self.interrupted:
            self.interrupted = True
            self.stop()
        raise KeyboardInterrupt

    def stop(self):
        for process in self.processes.values():
            kill_group(process.pid, signal.SIGTERM)


def say(name, lines):
    for line in lines:
        sys.stdout.buffer.write(name.encode("ascii") + b": " + line + b"\n")
    sys.stdout.buffer.flush()


@contextlib.contextmanager
def running(lock):
    children = Children((lock,))
    ours = [number for number in STOP if signal.getsignal(number) is signal.default_int_handler]
    for number in ours:
        signal.signal(number, children.interrupt)
    try:
        yield children
    finally:
        if not children.interrupted:
            children.stop()
        elif children.processes:
            print("Stopping the tasks. Another Ctrl-C does not wait for them.")
        while children.processes:
            children.wait()
        if not children.interrupted:
            for number in ours:
                signal.signal(number, signal.default_int_handler)
