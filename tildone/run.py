"""Start one task from a request or a card and carry it to a verified finish."""
import os
import shutil
from dataclasses import replace

from tildone import agent, approval, card, close, config, git, judge, pull_request, receipt, reproduction, state, work
from tildone.errors import CannotStart
from tildone.terminal import confirmed


def run(request, checks, options, fix=False, expected=None, repro=None, pr=False):
    """Carry one task through. With `fix`, a bug is shown first: by the agent, or by the command `repro`.

    With `pr`, a pull request gets the work, not the target.
    """
    if not request.strip():
        raise CannotStart("the request is empty")
    if expected is not None and not (expected.strip() and expected.isprintable()):
        raise CannotStart("--expect must be one line of printable text")
    enter_repository()
    with state.lock() as lock:
        settings = config.load(options, config.read(config.PROJECT))
        target, base = find_target()
        found = existing_card(request, checks, repro)
        card_id = found.id if found else card.new_id(card.new_title(request), taken_ids())
        place = pull_request.prepare(card_id, target, is_private(card_id)) if pr else None
        found = found or new_card(card_id, request, checks, repro, settings, lock, fix)
        approval.show(settings.approved)
        task = prepare(found, target, base, settings, fix, expected, repro)
        close.clean_up(carry(replace(task, place=place), settings, lock))


def prepare(found, target, base, settings, fix=False, expected=None, repro=None, home=None):
    """Run the checks before any work. Nothing is saved or created yet.

    `home` is given for a task of a group. Its own working tree is detached at `base`.
    """
    active = replace(found, status="active")
    private = is_private(found.id)
    setup = settings.setup if home else None
    print(f"Task {found.id}, to be delivered to {target}. Checks before any work:")
    before, known = judge.run_first(
        state.with_setup(setup, active.done_when), settings.check_timeout, ("" if home else target, base)
    )
    if setup and not before[0].ok:
        raise CannotStart(f"the `setup` command failed ({before[0].outcome}): {setup}")
    shown = None
    if repro is not None:
        shown = reproduction.from_command(repro, expected, active.done_when, before, base)
    elif fix and not any(result.ok for result in before):
        raise CannotStart("every check already fails before any work, so none of them can show the bug")
    elif not fix and receipt.is_weak(before):
        print(f"Note: {receipt.WEAK}")
    own = str(card.path(found.id))
    known = frozenset(entry for entry in known if entry[3:] != own)
    project = None if settings.project is None else settings.project.decode("utf-8")
    return state.Task(
        active, target, base, private, before, known, project,
        fix=fix, expected=expected, reproduction=shown, approved=settings.approved, home=home, setup=setup,
    )


def carry(task, settings, lock):
    """Create the task branch and work there until the task is delivered. The branch is still there then."""
    state.save(task)
    git.run("switch", "--quiet", "--create", task.branch, task.base)
    with work.kept_open(task):
        return work.finish(task, close.start(task), settings, lock)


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
    return git.is_branch(f"tdn/{card_id}")


def existing_card(request, checks, repro):
    if not card.ID.fullmatch(request):
        return None
    refuse_group(request)
    refuse_branch(request)
    if not card.path(request).exists():
        raise CannotStart(
            f"there is no card {card.path(request)}; describe a new request in more than one word, in quotes"
        )
    if checks:
        raise CannotStart(f"{card.path(request)} already lists its checks; drop --check")
    found = card.load(request)
    check_open(found)
    check_deps(found)
    if repro is not None and repro not in found.done_when:
        raise CannotStart(f"--repro must be one of the checks in {card.path(request)}: {repro}")
    return found


def new_card(card_id, request, checks, repro, settings, lock, fix):
    is_private(card_id)  # refuses a half-ignored .tildone/ before the agent costs anything
    checks = list(dict.fromkeys([*settings.checks, *checks, *([] if repro is None else [repro])]))
    checks = checks or accepted_checks(request, settings.agent_timeout, lock, fix)
    return card.Card(card_id, card.new_title(request), "open", (), tuple(checks), request.strip())


def refuse_branch(card_id):
    if branch_exists(card_id):
        raise CannotStart(
            f"branch tdn/{card_id} already exists; to continue it, use `tdn resume {card_id}` "
            "in the working tree where it started"
        )
    remote = git.run("for-each-ref", "--format=%(refname:lstrip=2)", f"refs/remotes/*/tdn/{card_id}")
    if remote:
        raise CannotStart(
            f"{remote} exists, so a pull request may already hold this task; "
            "to start again, delete the branch there and run `git fetch --prune`"
        )
    for ref in git.run("for-each-ref", "--format=%(refname)", "refs/remotes/*/tdn-group/*").splitlines():
        found = card_on(ref, card_id)
        if found and found.status == "done":
            raise CannotStart(
                f"{card_id} is done on {ref[len('refs/remotes/'):]}, so a pull request may already hold it; "
                "to start again, delete the branch there and run `git fetch --prune`"
            )


def refuse_group(card_id):
    """The target cannot show that a group already has this card."""
    todo = state.load_list()
    if todo and todo.branch and card_id in todo.cards:
        raise CannotStart(f"{card_id} belongs to a group that is not finished; `tdn resume` continues it")


def card_on(revision, card_id):
    """The committed card there, or None."""
    source = card.path(card_id)
    if not git.run("ls-tree", "--name-only", revision, "--", str(source)):
        return None
    return card.parse(git.run("show", f"{revision}:{source}"))


def check_open(found):
    """Judge the status of a card that has no task branch."""
    if found.status == "active":
        raise CannotStart(
            f"{found.id}: status is active, but there is no branch tdn/{found.id} with work to continue; "
            f"to start it again, set its status back to open in {card.path(found.id)}"
        )
    if found.status != "open":
        raise CannotStart(f"{found.id}: status is {found.status}; only an open card can run")


def check_deps(found, listed=()):
    """Every dependency must be done, except those in `listed`, which run first."""
    for dep in found.deps:
        if dep in listed:
            continue
        try:
            status = card.load(dep).status
        except card.CardError as error:
            raise CannotStart(f"{found.id}: depends on {dep}, which cannot be read: {error}") from error
        if status != "done":
            raise CannotStart(f"{found.id}: depends on {dep}, which is {status}, not done")
        pull_request.check_merged(found.id, dep)


def taken_ids():
    """The ids that have a card, or a task branch here or on a remote."""
    branches = git.run("for-each-ref", "--format=%(refname)", "refs/heads/tdn/*", "refs/remotes/*/tdn/*").splitlines()
    return {
        *(path.stem for path in card.TASKS.glob("*.md")),
        *(name.rsplit("/", 1)[1] for name in branches),
    }


def is_private(card_id):
    paths = (card.path(card_id), receipt.path(card_id))
    ignored = {git.ok("check-ignore", "--quiet", str(path)) for path in paths}
    if len(ignored) > 1:
        raise CannotStart("Git must ignore all of .tildone/ or none of it")
    return ignored.pop()


def accepted_checks(request, timeout, lock, fix):
    print("No --check given. Asking the agent to propose checks...")
    checks = agent.propose(request, timeout, lock, fix)
    print("Proposed checks. They run with your permissions, from the repository root:")
    for check in checks:
        print(f"  {check}")
    if not confirmed("Use them?"):
        raise CannotStart("no checks accepted; give your own with --check")
    return checks
