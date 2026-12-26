"""Set up a repository: check that tdn can work in it and write the project file."""
import json
import pathlib

from tildone import card, config, git, judge, state
from tildone.errors import CannotStart
from tildone.run import enter_repository

IGNORED = ".tildone/"


def init(checks, private):
    enter_repository()
    with state.lock():
        if config.PROJECT.exists():
            raise CannotStart(f"{config.PROJECT} already exists; edit it instead")
        settings = config.load(config.options({}, ()), None)
        head = git.head()
        if private:
            refuse_tracked()
        checks = list(dict.fromkeys(checks or ask_for_checks()))
        for check in checks:
            card.check_line("checks", check)
        if checks:
            print("The checks as they stand now:")
            results, _ = judge.run_first(checks, settings.check_timeout, head)
            if not all(result.ok for result in results):
                print("Some fail. They are kept: a task is done only when all of them pass.")
        if private:
            ignore()
        config.PROJECT.parent.mkdir(exist_ok=True)
        text = json.dumps({"checks": checks}, indent=2, ensure_ascii=False)
        config.PROJECT.write_text(f"{text}\n", encoding="utf-8")
        print(f"Wrote {config.PROJECT}.")
        if not is_ignored():
            print("Commit it to share it with everyone who works on the project.")
        print('Next: tdn run "<what to do>"')


def ask_for_checks():
    print("Which commands must pass before any task is done? One on each line; an empty line ends the list.")
    checks = []
    while True:
        print("> ", end="", flush=True)
        try:
            check = input().strip()
        except EOFError:
            check = ""
        if not check:
            return checks
        checks.append(check)


def refuse_tracked():
    tracked = git.run("ls-files", "--", IGNORED)
    if tracked:
        raise CannotStart(f"Git already tracks these files, so they cannot be private:\n{tracked}")


def is_ignored():
    return git.ok("check-ignore", "--quiet", str(config.PROJECT))


def ignore():
    if is_ignored():
        return
    path = pathlib.Path(git.run("rev-parse", "--git-path", "info/exclude"))
    path.parent.mkdir(exist_ok=True)
    with open(path, "a+", encoding="utf-8") as handle:
        handle.seek(0)
        text = handle.read()
        separator = "" if not text or text.endswith("\n") else "\n"
        handle.write(f"{separator}{IGNORED}\n")
