"""The rounds that run and resume share: the agent works, then tdn judges."""
import contextlib
import uuid
from dataclasses import replace

from tildone import agent, card, close, git, judge, state
from tildone.errors import NotDone


def settle(task, start, settings):
    """Judge the branch as it is now, and close the task if nothing is wrong."""
    problems = judge.judge_work(task, start, settings)
    if problems:
        return task, problems
    verified = git.head()[1]
    after = judge.run_checks(task.card.done_when, settings.check_timeout)
    problems = judge.judge_checks(task, verified, after)
    entries = git.status()
    task = state.save(replace(task, known=task.known | (entries - git.tracked(entries))))
    if not problems:
        close.close(task, verified, after, settings)
    return task, problems


def work(task, start, prompt, settings, lock):
    session = str(uuid.uuid4())
    task = replace(task, sessions=(*task.sessions, session))
    for number in range(1, settings.attempts + 1):
        task = state.save(replace(task, rounds=task.rounds + 1))
        print(f"Round {number} of {settings.attempts}: the agent is working...")
        agent.work(prompt, session, number == 1, task.card.done_when, settings, lock)
        task, problems = settle(task, start, settings)
        if not problems:
            return
        prompt = agent.again(problems)
    raise NotDone(f"Still failing after round {settings.attempts}:\n\n" + "\n\n".join(problems))


@contextlib.contextmanager
def kept_open(task):
    """If the work stops early, leave an active card and say how to continue."""
    where = f"tdn did not change {task.target}; the work is on branch {task.branch}."
    how = f"To continue: tdn resume {task.card.id}"
    try:
        yield
    except (NotDone, agent.AgentError, git.GitError, OSError) as error:
        restore_card(task)
        raise NotDone(f"{error}\n\nNot done. {where}\n{how}") from error
    except KeyboardInterrupt:
        restore_card(task)
        print(f"Interrupted. {where}\n{how}")
        raise


def restore_card(task):
    """Whatever the agent did to the card, an unfinished task must not read as done."""
    if git.head()[0] == task.branch and not judge.card_is_intact(task.card):
        card.save(task.card)
