"""The tdn command line."""
import argparse
import signal
import sys

from tildone.agent import AgentError
from tildone.card import CardError
from tildone.config import LIMITS, ConfigError, options
from tildone.errors import CannotStart, NotDone
from tildone.git import GitError
from tildone.group import run_group
from tildone.init import init
from tildone.publish import PublishError
from tildone.resume import resume
from tildone.run import run
from tildone.several import run_several
from tildone.state import StateError

EXIT_CODES = """exit codes:
  0    done: every check passed, and the branch has the work, or with --pr a pull request has it
  1    not done: the work is on its own branch; with --pr, also when the checks passed but the delivery failed
  2    could not start, or a usage or environment error
  130  interrupted
"""
SEVERAL = """
A list of tasks stops at the first one that is not finished, with the exit code of that one.
"""
GROUP = """
A group starts no other task after the first one that is not finished, and has the exit code of that one.
"""


def positive(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a positive number")
    return number


def command_line():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--attempts", type=positive, metavar="N", help="default: 3")
    common.add_argument(
        "--agent-timeout", type=positive, metavar="SECONDS", help="default: 3600"
    )
    common.add_argument(
        "--check-timeout", type=positive, metavar="SECONDS", help="default: 600"
    )
    common.add_argument(
        "--allow", action="append", default=[], metavar="CMD",
        help="approve this exact command, which changes something outside this computer, such as a push; "
             "for this start of tdn only; repeatable",
    )
    shared = {
        "parents": [common],
        "description": "The configuration files can change the defaults.",
        "epilog": EXIT_CODES,
        "formatter_class": argparse.RawDescriptionHelpFormatter,
    }
    several = {**shared, "epilog": EXIT_CODES + SEVERAL}
    jobs = {
        "type": positive, "metavar": "N",
        "help": "how many tasks of a group may run at the same time, each with its own agent; default: 1",
    }
    check = {
        "action": "append", "default": [], "metavar": "CMD",
        "help": "shell command that must exit 0, run from the repository root; repeatable",
    }
    pr = {
        "action": "store_true",
        "help": "push the work to GitHub and open a pull request with gh; your branch stays as it is",
    }
    parser = argparse.ArgumentParser(
        prog="tdn", description="Carry a coding agent's task to a verified finish."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("run", help="carry one task through, or several cards one after another", **several)
    start.add_argument(
        "request", nargs="+",
        help="what to do, in quotes, or the id of a card in .tildone/tasks/; several ids run one after another, "
             "each after the cards that it depends on",
    )
    start.add_argument("--check", **check)
    start.add_argument("--pr", **{**pr, "help": f"{pr['help']}; for one task"})
    fix = commands.add_parser("fix", help="show a bug with a failing check, then fix it", **shared)
    fix.add_argument("request", metavar="bug", help="what is wrong, or the id of a card in .tildone/tasks/")
    fix.add_argument("--check", **check)
    fix.add_argument("--pr", **pr)
    fix.add_argument(
        "--expect", metavar="TEXT",
        help="text that the failing output must contain; without it, tdn asks you whether the failure is the bug",
    )
    fix.add_argument(
        "--repro", metavar="CMD",
        help="shell command that already fails because of the bug; the agent then writes no test for it first",
    )
    group = commands.add_parser(
        "group", help="carry several cards to one shared delivery", **{**shared, "epilog": EXIT_CODES + GROUP}
    )
    group.add_argument(
        "request", nargs="+", metavar="id",
        help="the ids of two or more cards in .tildone/tasks/; each one runs in a working tree of its own",
    )
    group.add_argument("--jobs", default=1, **jobs)
    group.add_argument("--check", **{**check, "help": argparse.SUPPRESS})  # refused, as for a list
    group.add_argument("--pr", **{**pr, "help": f"{pr['help']}; one for the whole group"})
    again = commands.add_parser("resume", help="continue an unfinished task, list of tasks or group", **several)
    again.add_argument("--jobs", **jobs)
    again.add_argument(
        "id", nargs="?",
        help="needed only when more than one task can be resumed; any id on a list or in a group stands for all of it",
    )
    setup = commands.add_parser(
        "init", help="set up a repository",
        description="Check that tdn can work here, and write the project's checks to .tildone/config.json.",
    )
    setup.add_argument("--check", **check)
    setup.add_argument("--private", action="store_true", help="keep .tildone/ out of Git")
    return parser


def parse(parser):
    args, extra = parser.parse_known_args()
    if args.command in ("run", "group") and not any(item.startswith("-") for item in extra):
        # argparse takes positional arguments from one place only: from `run a --attempts 2 b` it leaves b.
        args.request = [*args.request, *extra]
    elif extra:
        parser.error(f"unrecognized arguments: {' '.join(extra)}")
    return args


def given(args):
    return options({name: getattr(args, name) for name in LIMITS}, args.allow)


def main():
    args = parse(command_line())
    return exit_code(lambda: carry_out(args))


def carry_out(args):
    checks = [check.strip() for check in getattr(args, "check", ())]
    if args.command == "init":
        init(checks, args.private)
    elif args.command == "run" and len(args.request) > 1:
        if args.pr:
            raise CannotStart(
                "--pr takes one task: a request in quotes, or the id of one card; "
                "`tdn group` delivers several cards as one pull request"
            )
        run_several(args.request, checks, given(args))
    elif args.command == "run":
        run(args.request[0], checks, given(args), pr=args.pr)
    elif args.command == "fix":
        repro = None if args.repro is None else args.repro.strip()
        run(args.request, checks, given(args), fix=True, expected=args.expect, repro=repro, pr=args.pr)
    elif args.command == "group":
        run_group(args.request, checks, given(args), args.jobs, pr=args.pr)
    else:
        resume(args.id, given(args), args.jobs)


def exit_code(action):
    """Do something as a command, and return the exit code that says how it ended."""
    # Show progress as it happens, also when the output goes to a file or a pipe.
    sys.stdout.reconfigure(line_buffering=True)
    # The agent has its own process group, so a closed terminal must stop tdn the way Ctrl-C does.
    for number in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(number) == signal.SIG_DFL:
            signal.signal(number, signal.default_int_handler)
    try:
        action()
    except NotDone as error:
        print(f"tdn: {error}", file=sys.stderr)
        return 1
    except (
        CannotStart, CardError, ConfigError, StateError, GitError, AgentError, PublishError, OSError,
    ) as error:
        print(f"tdn: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0
