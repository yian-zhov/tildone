"""Start one task from a request or a card and carry it to a verified finish."""
import os
import shutil
from dataclasses import replace

from tildone import agent, card, close, config, git, judge, receipt, state, work
from tildone.errors import CannotStart


def run(request, checks, options):
    if not request.strip():
        raise CannotStart("the request is empty")
    enter_repository()
    with state.lock() as lock:
        settings = config.load(options, config.read(config.PROJECT))
        target, base = find_target()
        found = existing_card(request, checks) or new_card(request, checks, settings, lock)
        active = replace(found, status="active")
        private = is_private(found.id)
        print(f"Task {found.id}, to be delivered to {target}. Checks before any work:")
        before, known = judge.run_first(active.done_when, settings.check_timeout, (target, base))
        if receipt.is_weak(before):
            print(f"Note: {receipt.WEAK}")
        own = str(card.path(found.id))
        known = frozenset(entry for entry in known if entry[3:] != own)
        project = None if settings.project is None else settings.project.decode("utf-8")
        task = state.save(state.Task(active, target, base, private, before, known, project))
        git.run("switch", "--quiet", "--create", task.branch)
        with work.kept_open(task):
            work.work(task, close.start(task), agent.first_prompt(active), settings, lock)
        close.clean_up(task)


def enter_repository():
    os.chdir(git.run("rev-parse", "--show-toplevel"))
    if not git.ok("rev-parse", "--quiet", "--verify", "HEAD"):
        raise CannotStart("the repository has no commits yet")
    git.run("var", "GIT_COMMITTER_IDENT")
    if not shutil.which("claude"):
        raise CannotStart("Claude Code is needed, but there is no `claude` command on PATH")


def find_target():
    target, base = git.head()
    if not target:
        raise CannotStart("HEAD is detached; switch to the branch that should receive the work")
    if target.startswith("tdn/"):
        raise CannotStart(
            f"{target} is a task branch; switch to the branch that should receive the work first, "
            f"or continue this task with `tdn resume {target[len('tdn/'):]}`"
        )
    refuse_dirty()
    return target, base


def refuse_dirty(known=frozenset()):
    dirty = [entry for entry in git.status() - known if not entry[3:].startswith(".tildone/")]
    if dirty:
        raise CannotStart(f"commit, stash or ignore these files first:\n{git.paths(dirty)}")


def branch_exists(card_id):
    return git.ok("show-ref", "--verify", "--quiet", f"refs/heads/tdn/{card_id}")


def existing_card(request, checks):
    if not card.ID.fullmatch(request):
        return None
    if branch_exists(request):
        raise CannotStart(f"branch tdn/{request} already exists; to continue it, use `tdn resume {request}`")
    if not card.path(request).exists():
        raise CannotStart(
            f"there is no card {card.path(request)}; describe a new request in more than one word"
        )
    if checks:
        raise CannotStart(f"{card.path(request)} already lists its checks; drop --check")
    return load_ready(request)


def new_card(request, checks, settings, lock):
    title = card.new_title(request)
    card_id = card.new_id(title, taken_ids())
    is_private(card_id)  # refuses a half-ignored .tildone/ before the agent costs anything
    checks = list(dict.fromkeys([*settings.checks, *checks]))
    checks = checks or accepted_checks(request, settings.agent_timeout, lock)
    return card.Card(card_id, title, "open", (), tuple(checks), request.strip())


def load_ready(card_id):
    found = card.load(card_id)
    if found.status == "active":
        raise CannotStart(f"{card_id}: status is active; to continue it, use `tdn resume {card_id}`")
    if found.status != "open":
        raise CannotStart(f"{card_id}: status is {found.status}; only an open card can run")
    for dep in found.deps:
        status = card.load(dep).status
        if status != "done":
            raise CannotStart(f"{card_id}: depends on {dep}, which is {status}, not done")
    return found


def taken_ids():
    branches = git.run("for-each-ref", "--format=%(refname)", "refs/heads/tdn/").splitlines()
    return {
        *(path.stem for path in card.TASKS.glob("*.md")),
        *(name[len("refs/heads/tdn/"):] for name in branches),
    }


def is_private(card_id):
    paths = (card.path(card_id), receipt.path(card_id))
    ignored = {git.ok("check-ignore", "--quiet", str(path)) for path in paths}
    if len(ignored) > 1:
        raise CannotStart("Git must ignore all of .tildone/ or none of it")
    return ignored.pop()


def accepted_checks(request, timeout, lock):
    print("No --check given. Asking the agent to propose checks...")
    checks = agent.propose(request, timeout, lock)
    print("Proposed checks. They run with your permissions, from the repository root:")
    for check in checks:
        print(f"  {check}")
    print("Use them? [y/N] ", end="", flush=True)
    try:
        answer = input()
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        raise CannotStart("no checks accepted; give your own with --check")
    return checks
