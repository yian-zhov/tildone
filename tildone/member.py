"""One task of a group, in a process and a working tree of its own.

Started as a file with `python -I`, so that nothing in the user's repository is imported. Its argument is a JSON
object: the id of the card, the group branch, the working tree where the group was started, and the limits of the
command. It never touches the group branch: the process that started it adds the work.
"""
import io
import json
import os
import pathlib
import signal
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tildone import card, cli, config, git, state  # noqa: E402
from tildone.resume import carry_on, switch_to  # noqa: E402
from tildone.run import branch_exists, carry, check_deps, check_open, prepare  # noqa: E402


class Output(io.TextIOWrapper):
    """The pipe to tdn. If only tdn was killed, the task goes on to its end without a reader."""

    def write(self, text):
        try:
            return super().write(text)
        except BrokenPipeError:
            os.dup2(os.open(os.devnull, os.O_WRONLY), self.fileno())
            return len(text)


def main():
    signal.signal(signal.SIGTERM, signal.default_int_handler)  # how the group stops its tasks
    sys.stdout = sys.stderr = Output(sys.stdout.detach(), encoding="utf-8", line_buffering=True)
    plan = json.loads(sys.argv[1])
    return cli.exit_code(lambda: finish(**plan))


def finish(card_id, branch, home, limits):
    """Bring the task to its closing commit, from wherever it stands."""
    options = config.options(limits, ())
    with state.lock() as lock:
        if branch_exists(card_id):
            task = state.load(card_id)
            switch_to(task)
            carry_on(task, options, lock)
        else:
            settings = config.load(options, config.read(config.PROJECT))
            found = card.load(card_id)
            check_open(found)
            check_deps(found)
            carry(prepare(found, branch, git.head()[1], settings, home=home), settings, lock)
    print("Every check passed.")


if __name__ == "__main__":
    sys.exit(main())
