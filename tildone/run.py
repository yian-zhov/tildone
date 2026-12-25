"""Carry one task from a request or a card to a verified finish."""
import datetime
import os
import shutil
import textwrap
import uuid
from dataclasses import dataclass, replace

from tildone import agent, card, git, process, receipt

AGENT_TAIL = 40
TERMINAL_TAIL = 10


class CannotStart(Exception):
    pass


class NotDone(Exception):
    pass


@dataclass(frozen=True)
class Task:
    card: card.Card
    target: str
    base: str
    private: bool

    @property
    def branch(self):
        return f"tdn/{self.card.id}"


def run(request, checks, attempts, agent_timeout, check_timeout):
    if not request.strip():
        raise CannotStart("the request is empty")
    target, base = find_target()
    if card.ID.fullmatch(request):
        if not card.path(request).exists():
            raise CannotStart(
                f"there is no card {card.path(request)}; describe a new request in more than one word"
            )
        if checks:
            raise CannotStart(f"{card.path(request)} already lists its checks; drop --check")
        found = load_ready(request)
        private = is_private(found.id)
    else:
        title = card.new_title(request)
        card_id = card.new_id(title, taken_ids())
        private = is_private(card_id)
        checks = checks or accepted_checks(request, agent_timeout)
        found = card.Card(card_id, title, "open", (), tuple(checks), request.strip())
    task = Task(replace(found, status="active"), target, base, private)
    if git.ok("show-ref", "--verify", "--quiet", f"refs/heads/{task.branch}"):
        raise CannotStart(f"branch {task.branch} already exists; it may hold earlier work")

    say(f"Task {task.card.id}, to be delivered to {target}. Checks before any work:")
    before = check_before(task, check_timeout)
    git.run("switch", "--quiet", "--create", task.branch)
    try:
        carry(task, before, attempts, agent_timeout, check_timeout)
    except (NotDone, agent.AgentError, git.GitError, OSError) as error:
        keep_open(task)
        raise NotDone(
            f"{error}\n\nNot done. tdn did not change {target}; the work is on branch {task.branch}."
        ) from error
    except KeyboardInterrupt:
        keep_open(task)
        say(f"Interrupted. tdn did not change {target}; the work is on branch {task.branch}.")
        raise
    say(f"Done. {target} has the work. Receipt: {receipt.path(task.card.id)}")
    git.run("switch", "--quiet", target)
    git.run("branch", "--quiet", "-D", task.branch)


def say(text):
    print(text, flush=True)


# Before any work


def find_target():
    os.chdir(git.run("rev-parse", "--show-toplevel"))
    if not git.ok("rev-parse", "--quiet", "--verify", "HEAD"):
        raise CannotStart("the repository has no commits yet")
    target, base = git.head()
    if not target:
        raise CannotStart("HEAD is detached; switch to the branch that should receive the work")
    if target.startswith("tdn/"):
        raise CannotStart(
            f"{target} is a task branch; switch to the branch that should receive the work first"
        )
    dirty = [entry for entry in git.status() if not entry[3:].startswith(".tildone/")]
    if dirty:
        raise CannotStart(f"commit, stash or ignore these files first:\n{git.paths(dirty)}")
    git.run("var", "GIT_COMMITTER_IDENT")
    if not shutil.which("claude"):
        raise CannotStart("Claude Code is needed, but there is no `claude` command on PATH")
    return target, base


def load_ready(card_id):
    found = card.load(card_id)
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


def accepted_checks(request, timeout):
    say("No --check given. Asking the agent to propose checks...")
    checks = agent.propose(request, timeout)
    say("Proposed checks. They run with your permissions, from the repository root:")
    for check in checks:
        say(f"  {check}")
    print("Use them? [y/N] ", end="", flush=True)
    try:
        answer = input()
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        raise CannotStart("no checks accepted; give your own with --check")
    return checks


def check_before(task, timeout):
    known = git.status()
    results = run_checks(task.card.done_when, timeout)
    changed = git.tracked(git.status()) - git.tracked(known)
    if changed:
        raise CannotStart(f"the checks change tracked files:\n{git.paths(changed)}")
    if git.head() != (task.target, task.base):
        raise CannotStart("the checks moved HEAD")
    return results


def run_checks(checks, timeout):
    results = []
    for check in checks:
        result = process.run(check, timeout, merge=True)
        say(f"  {result.outcome}: {check}")
        if not result.ok and result.stdout:
            say(textwrap.indent(tail(result.stdout, TERMINAL_TAIL), "    "))
        results.append(result)
    return results


def tail(output, count):
    return "\n".join(output.splitlines()[-count:])


# The work


def carry(task, before, attempts, agent_timeout, check_timeout):
    card.save(task.card)
    commit(task, "start", card.path(task.card.id))
    start = git.head()[1]
    known = git.status()
    session = str(uuid.uuid4())
    checks = task.card.done_when
    prompt = agent.WORK.format(body=task.card.body or task.card.title, checks=bullets(checks))
    for number in range(1, attempts + 1):
        say(f"Round {number} of {attempts}: the agent is working...")
        agent.work(prompt, session, number == 1, checks, agent_timeout)
        problems = judge_work(task, start, known)
        if not problems:
            verified = git.head()[1]
            after = run_checks(checks, check_timeout)
            problems = judge_checks(task, verified, known, after)
            known |= git.status() - git.tracked(git.status())
        if not problems:
            changed = git.run("diff", "--name-only", "--no-renames", start, verified).splitlines()
            close(task, verified, receipt.render(
                task.card, task.target, task.base, verified, session, number,
                datetime.datetime.now(datetime.timezone.utc), before, after, changed,
            ))
            return
        prompt = agent.AGAIN.format(problems="\n\n".join(problems))
    raise NotDone(f"Still failing after round {attempts}:\n\n" + "\n\n".join(problems))


def bullets(items):
    return "\n".join(f"- {item}" for item in items)


def commit(task, verb, *paths):
    if not task.private:
        names = [str(path) for path in paths]
        git.run("add", "--", *names)
        git.run("commit", "--quiet", "-m", f"chore: {verb} task {task.card.id}", "--", *names)


def judge_work(task, start, known):
    branch, commit_id = git.head()
    if branch != task.branch:
        raise NotDone(f"The agent left {task.branch}; HEAD is now on {branch or 'no branch'}.")
    problems = []
    if commit_id == start:
        problems.append("There is no new commit on the branch.")
    elif not git.ok("merge-base", "--is-ancestor", start, commit_id):
        problems.append(f"The branch no longer contains commit {start}, where the work began.")
    left = git.status() - known
    if left:
        problems.append(f"These files are not committed:\n{git.paths(left)}")
    source = card.path(task.card.id)
    if not card_is_intact(task.card):
        card.save(task.card)
        problems.append(f"{source} was changed. Only tdn edits it, and tdn has put it back.")
    changed = git.run("diff", "--name-only", "--no-renames", start, commit_id, "--", ".tildone")
    if changed:
        problems.append(f"Commits change files that belong to tdn; restore them from {start}:\n{changed}")
    return problems


def card_is_intact(expected):
    source = card.path(expected.id)
    return source.exists() and source.read_bytes() == card.render(expected).encode("utf-8")


def judge_checks(task, verified, known, results):
    problems = []
    for check, result in zip(task.card.done_when, results):
        if not result.ok:
            output = tail(result.stdout, AGENT_TAIL)
            problems.append(f"Check failed: {check}\n{result.outcome}\n{output}".rstrip())
    changed = git.tracked(git.status() - known)
    if changed:
        problems.append(f"Running the checks changed tracked files:\n{git.paths(changed)}")
    if git.head() != (task.branch, verified):
        problems.append("Running the checks moved HEAD.")
    return problems


# The end


def close(task, verified, text):
    if git.run("rev-parse", f"refs/heads/{task.target}") != task.base:
        raise NotDone(f"The checks pass, but {task.target} moved while the agent was working.")
    source = receipt.path(task.card.id)
    try:
        card.save(replace(task.card, status="done"))
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(text, encoding="utf-8")
        commit(task, "close", card.path(task.card.id), source)
        # Fetching from the repository itself moves the branch only if that is a fast-forward.
        git.run("fetch", "--quiet", ".", f"refs/heads/{task.branch}:refs/heads/{task.target}")
    except (git.GitError, OSError, KeyboardInterrupt):
        # A commit hook can refuse, or the branch can move just now: the task is then not closed.
        source.unlink(missing_ok=True)
        git.run("reset", "--quiet", verified)
        raise


def keep_open(task):
    """Whatever the agent did to the card, an unfinished task must not read as done."""
    if git.head()[0] == task.branch and not card_is_intact(task.card):
        card.save(task.card)
