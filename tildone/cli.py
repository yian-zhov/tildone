"""The tdn command line."""
import argparse
import signal
import sys

from tildone.agent import AgentError
from tildone.card import CardError
from tildone.errors import CannotStart, NotDone
from tildone.git import GitError
from tildone.resume import resume
from tildone.run import run
from tildone.state import StateError
from tildone.work import Limits

EXIT_CODES = """exit codes:
  0    done: every check passed and the branch has the work
  1    not done: the card stays open and the work is on its own branch
  2    could not start, or a usage or environment error
  130  interrupted
"""


def positive(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a positive number")
    return number


def command_line():
    limits = argparse.ArgumentParser(add_help=False)
    limits.add_argument("--attempts", type=positive, default=3, metavar="N", help="default: 3")
    limits.add_argument(
        "--agent-timeout", type=positive, default=3600, metavar="SECONDS", help="default: 3600"
    )
    limits.add_argument(
        "--check-timeout", type=positive, default=600, metavar="SECONDS", help="default: 600"
    )
    shared = {
        "parents": [limits],
        "epilog": EXIT_CODES,
        "formatter_class": argparse.RawDescriptionHelpFormatter,
    }
    parser = argparse.ArgumentParser(
        prog="tdn", description="Carry a coding agent's task to a verified finish."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("run", help="carry one task through", **shared)
    start.add_argument("request", help="what to do, or the id of a card in .tildone/tasks/")
    start.add_argument(
        "--check", action="append", default=[], metavar="CMD",
        help="shell command that must exit 0, run from the repository root; repeatable",
    )
    again = commands.add_parser("resume", help="continue an unfinished task", **shared)
    again.add_argument("id", nargs="?", help="needed only when more than one task can be resumed")
    return parser


def main():
    args = command_line().parse_args()
    # Show progress as it happens, also when the output goes to a file or a pipe.
    sys.stdout.reconfigure(line_buffering=True)
    # The agent has its own process group, so a closed terminal must stop tdn the way Ctrl-C does.
    for number in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(number) == signal.SIG_DFL:
            signal.signal(number, signal.default_int_handler)
    limits = Limits(args.attempts, args.agent_timeout, args.check_timeout)
    try:
        if args.command == "run":
            run(args.request, [check.strip() for check in args.check], limits)
        else:
            resume(args.id, limits)
    except NotDone as error:
        print(f"tdn: {error}", file=sys.stderr)
        return 1
    except (CannotStart, CardError, StateError, GitError, AgentError, OSError) as error:
        print(f"tdn: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0
