"""The rounds that run, fix and resume share: the agent works, then tdn judges."""
import contextlib
import uuid
from dataclasses import replace

from tildone import agent, blocked, card, close, git, judge, reproduction, state
from tildone.errors import CannotContinue, NotDone


def settle(task, start, settings):
    """Judge the branch as it is now. If nothing is wrong, confirm the reproduction or close the task."""
    reproduction.check_target(task)
    shown = task.reproduction
    if shown and shown.commit != task.base:
        start = shown.commit
    problems = judge.judge_work(task, start, settings)
    if shown:
        problems += reproduction.judge_files(shown, git.head()[1])
    if task.home and not problems:
        problems = merge_group(task)
    if problems:
        return task, problems
    verified = git.head()[1]
    after = judge.run_checks(task.checks, settings.check_timeout)
    problems = judge.judge_side_effects(task, verified)
    entries = git.status()
    task = state.save(replace(task, known=task.known | (entries - git.tracked(entries))))
    if task.reproducing:
        return settle_reproduction(task, verified, after, problems)
    problems = judge.judge_checks(task, after) + problems
    if not problems:
        task = close.close(task, verified, after, settings)
    return task, problems


def merge_group(task):
    group = f"refs/heads/{task.target}"
    if git.ok("merge-base", "--is-ancestor", group, "HEAD"):
        return []
    print(f"  {task.target} moved. Merging it before the checks.")
    result = git.call(("merge", "--no-ff", "--no-edit", group), (0, 1, 2, 128))
    if result.returncode == 0:
        return []
    output = (result.stdout + result.stderr).decode("utf-8", "replace").strip()
    if not git.ok("rev-parse", "--quiet", "--verify", "MERGE_HEAD"):
        raise git.GitError(f"git merge failed: {output}")
    print("  The merge has conflicts, which go to the agent.")
    return [
        f"The branch was merged with {task.target}, which has the work of other tasks, and the merge has conflicts. "
        f"Resolve them so that both sides keep their purpose, then use `git add` and `git commit`:\n{output}"
    ]


def settle_reproduction(task, commit, results, problems):
    found = reproduction.from_commit(task, commit, results)
    problems = reproduction.judge(found, task.expected) + problems
    if problems:
        return task, problems
    if not reproduction.is_confirmed(found, task.expected):
        raise NotDone(
            "The reproduction is not confirmed. Correct the test and commit it before you resume, "
            "or start again with a better description."
        )
    return state.save(replace(task, reproduction=found)), []


def finish(task, start, settings, lock, problems=()):
    """Take the steps that are left, and return the task as it is then.

    `problems` are those that resume found in the first step.
    """
    if task.reproducing:
        task = work(task, start, agent.prompt(task, problems, settings.approved), settings, lock)
        problems = ()
    return work(task, start, agent.prompt(task, problems, settings.approved), settings, lock)


def work(task, start, prompt, settings, lock):
    """Give one step to a new agent session, until nothing is wrong or the rounds run out."""
    step, failure = "", "Still failing"
    if task.reproducing:
        step, failure = " to reproduce the bug", "The bug is not reproduced"
    session = str(uuid.uuid4())
    task = replace(task, sessions=(*task.sessions, session))
    for number in range(1, settings.attempts + 1):
        reproduction.check_target(task)
        task = state.save(replace(task, rounds=task.rounds + 1))
        print(f"Round {number} of {settings.attempts}{step}: the agent is working...")
        agent.work(prompt, session, number == 1, task.checks, settings, lock)
        task, problems = settle(task, start, settings)
        if not problems:
            return task
        prompt = agent.again(task, problems)
    raise NotDone(f"{failure} after round {settings.attempts}:\n\n" + "\n\n".join(problems))


@contextlib.contextmanager
def kept_open(task):
    """If the work stops early, leave an active card and say how to continue."""
    where = f"The work is on branch {task.branch} and not in {task.target}."
    how = how_to_continue(task, "To continue")
    log = state.blocked_path()
    log.unlink(missing_ok=True)
    try:
        yield
    except (NotDone, agent.AgentError, git.GitError, OSError) as error:
        restore_card(task)
        if isinstance(error, CannotContinue):
            raise NotDone(f"{error}\n\nNot done. {where}") from error
        raise NotDone(f"{error}\n\nNot done. {where}\n{how}{blocked_note(task, log)}") from error
    except KeyboardInterrupt:
        restore_card(task)
        print(f"Interrupted. {where}\n{how}{blocked_note(task, log)}")
        raise
    finally:
        log.unlink(missing_ok=True)


def blocked_note(task, log):
    """Only the user can approve what the agent was refused, so name it, and say how."""
    commands = blocked.read(log)
    if not commands:
        return ""
    options = blocked.options(commands)
    how = f"\n{how_to_continue(task, 'To continue and approve them')}{options}" if options else ""
    return f"\n\n{blocked.note(commands)}{how}"


def how_to_continue(task, purpose):
    place = f", in {task.home}" if task.home else ""
    return f"{purpose}{place}: tdn resume {task.card.id}"


def restore_card(task):
    """Whatever the agent did to the card, an unfinished task must not read as done."""
    if git.head()[0] == task.branch and not judge.card_is_intact(task.card):
        card.save(task.card)
