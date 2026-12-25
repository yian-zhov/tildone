"""The tdn command line."""
import argparse
import signal
import sys

from tildone.agent import AgentError
from tildone.card import CardError
from tildone.git import GitError
from tildone.run import CannotStart, NotDone, run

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
    parser = argparse.ArgumentParser(
        prog="tdn", description="Carry a coding agent's task to a verified finish."
    )
    command = parser.add_subparsers(dest="command", required=True).add_parser(
        "run",
        help="carry one task through",
        epilog=EXIT_CODES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    command.add_argument("request", help="what to do, or the id of a card in .tildone/tasks/")
    command.add_argument(
        "--check", action="append", default=[], metavar="CMD",
        help="shell command that must exit 0, run from the repository root; repeatable",
    )
    command.add_argument("--attempts", type=positive, default=3, metavar="N", help="default: 3")
    command.add_argument(
        "--agent-timeout", type=positive, default=3600, metavar="SECONDS", help="default: 3600"
    )
    command.add_argument(
        "--check-timeout", type=positive, default=600, metavar="SECONDS", help="default: 600"
    )
    return parser


def main():
    args = command_line().parse_args()
    # The agent has its own process group, so a closed terminal must stop tdn the way Ctrl-C does.
    for number in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(number) == signal.SIG_DFL:
            signal.signal(number, signal.default_int_handler)
    checks = [check.strip() for check in args.check]
    try:
        run(args.request, checks, args.attempts, args.agent_timeout, args.check_timeout)
    except NotDone as error:
        print(f"tdn: {error}", file=sys.stderr)
        return 1
    except (CannotStart, CardError, GitError, AgentError, OSError) as error:
        print(f"tdn: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0
