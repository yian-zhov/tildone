"""The working trees of a group. They are Git worktrees beside the user's own, which is the current directory."""
import contextlib
import os
import pathlib
import shlex

from tildone import git, state
from tildone.errors import CannotStart


def of_task(card_id):
    return beside(f"tdn.{card_id}")


def of_group(todo):
    return beside(f"tdn-group.{todo.name}")


def beside(suffix):
    own = pathlib.Path.cwd()
    return own.with_name(f"{own.name}.{suffix}")


@contextlib.contextmanager
def inside(path):
    before = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(before)


def add(*options):
    git.run_whole("worktree", "add", "--quiet", *options)


def remove(path, branch, *options):
    """Delete a working tree, but not one with work that is not on `branch`."""
    if not (path / ".git").exists():
        raise CannotStart(f"{path} is no longer a Git worktree; delete it, and then use `git worktree prune`")
    with inside(path):
        added = git.ok("merge-base", "--is-ancestor", "HEAD", f"refs/heads/{branch}")
        changed = [entry for entry in git.tracked(git.status()) if entry[:2] != " D"]
        if changed or not added:  # a file that is only missing is no work: an earlier removal may have been cut short
            raise CannotStart(f"{path} has work that is not on {branch}, so tdn does not delete it")
    git.run_whole("worktree", "remove", *options, str(path))


def how_to_drop(todo):
    """The commands that remove what a group made. They can delete unfinished work, so only the user runs them."""
    trees = [path for path in (*map(of_task, todo.cards), of_group(todo)) if path.exists()]
    branches = [name for name in (*(f"tdn/{each}" for each in todo.cards), todo.branch) if git.is_branch(name)]
    return "\n".join([
        *(f"  git worktree remove --force {shlex.quote(str(path))}" for path in trees),
        *([f"  git branch -D {' '.join(branches)}"] if branches else []),
        f"  rm {shlex.quote(str(state.list_path()))}",
    ])
