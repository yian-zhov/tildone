"""Publish a commit as a pull request on GitHub. Nothing here knows about cards."""
import json
import os
import re
import shutil
from dataclasses import dataclass

from tildone import git, process
from tildone.errors import CannotStart, NotDone

TIMEOUT = 600  # seconds for one command; a push also runs the project's own hook
NO_PROMPTS = {"GH_PROMPT_DISABLED": "1", "GIT_TERMINAL_PROMPT": "0", "SSH_ASKPASS_REQUIRE": "never"}
GITHUB = re.compile(
    r"(?:\w+://)?(?:[^/@]+@)?(?:www\.|ssh\.)?github\.com(?::\d+)?[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?",
    re.ASCII | re.IGNORECASE,
)
# GitHub refuses a longer title or text.
TITLE_LENGTH = 256
BODY_LENGTH = 65536


class PublishError(Exception):
    pass


@dataclass(frozen=True)
class Place:
    repo: str  # as gh takes it: github.com/owner/name
    remote: str
    base: str  # the branch there that should get the work
    branch: str  # the branch there that the work is pushed to


def prepare(target, branch):
    """Check that work on top of `target` can be published as `branch`, and return the place for it.

    `target` is a local branch. Nothing is created, here or on the remote.
    """
    remote, base, upstream = upstream_of(target)
    place = Place(repository(remote), remote, base, branch)
    if not shutil.which("gh"):
        raise CannotStart("a pull request needs GitHub's command, but there is no `gh` command on PATH")
    pulls(place)  # fails if the user is not logged in or cannot see the repository
    call("git", "fetch", "--quiet", remote)
    commit = git.run("rev-parse", f"refs/heads/{target}")
    if commit != git.run("rev-parse", upstream):
        raise CannotStart(
            f"{target} and {upstream[len('refs/remotes/'):]} are at different commits; pull or push first, "
            "so that the pull request holds only the new work"
        )
    if is_pushed(place) or tip(place):
        raise CannotStart(
            f"{remote} already has a branch {branch}; if it was deleted there, run `git fetch --prune {remote}`"
        )
    push(commit, place, "--dry-run")
    return place


def publish(commit, place, title, body):
    """Bring `commit` to its place and give it one pull request, as far as that is not done. Return the address."""
    found = [pull for pull in pulls(place) if pull["headRefOid"] == commit]
    for pull in found:
        if pull["state"] != "CLOSED":
            return pull["url"]
    if found:
        raise NotDone(f"The pull request was closed without a merge: {found[0]['url']}\nReopen it to go on.")
    there = tip(place)
    if there is None:
        if is_pushed(place):
            raise NotDone(
                f"{place.branch} was already pushed, but it was deleted on {place.remote}. "
                f"To push it again, run `git fetch --prune {place.remote}` first."
            )
        push(commit, place)
    elif there != commit:
        raise NotDone(f"{place.branch} on {place.remote} is at another commit, {there}. tdn does not overwrite it.")
    return call(
        "gh", "pr", "create", "-R", place.repo, "-B", place.base, "-H", place.branch,
        "-t", title[:TITLE_LENGTH], "-F", "-", stdin=body[:BODY_LENGTH],
    ).strip()


def upstream_of(target):
    """The remote of a branch, the name of its upstream branch there, and the ref that follows it here."""
    fields = "%(upstream:remotename)%00%(upstream:remoteref)%00%(upstream)"
    remote, base, upstream = git.run("for-each-ref", f"--format={fields}", f"refs/heads/{target}").split("\0")
    if not upstream:
        raise CannotStart(f"{target} has no upstream branch that could get a pull request")
    return remote, base[len("refs/heads/"):], upstream


def repository(remote):
    keys = [f"remote.{remote}.{name}" for name in ("url", "pushurl")]
    addresses = "".join(git.call(("config", "--get-all", key), (0, 1)).stdout.decode("utf-8") for key in keys)
    found = [GITHUB.fullmatch(address) for address in addresses.splitlines()]
    if not all(found) or len({match[1].lower() for match in found}) != 1:
        raise CannotStart(
            f"{remote} is not one repository on github.com; "
            "a pull request needs a remote that fetches from there and pushes to the same one"
        )
    return f"github.com/{found[0][1]}"


def pulls(place):
    """The pull requests from this branch, also those that are closed or merged. Forks can use the same name."""
    fields = "url,state,headRefOid,isCrossRepository"
    listed = call("gh", "pr", "list", "-R", place.repo, "-H", place.branch, "-s", "all", "--json", fields)
    return [pull for pull in json.loads(listed) if not pull["isCrossRepository"]]


def merge_commit(address):
    """The commit that brought a pull request into its base branch, or None if it is not merged."""
    pull = json.loads(call("gh", "pr", "view", address, "--json", "state,mergeCommit"))
    return pull["mergeCommit"]["oid"] if pull["state"] == "MERGED" else None


def tip(place):
    """The commit of the branch on the remote, or None."""
    ref = f"refs/heads/{place.branch}"
    lines = call("git", "ls-remote", place.remote, ref).splitlines()
    return next((commit for commit, name in (line.split("\t") for line in lines) if name == ref), None)


def is_pushed(place):
    """Git notes a push that arrived, and forgets it only when it prunes a branch that was deleted there."""
    return git.ok("show-ref", "--verify", "--quiet", f"refs/remotes/{place.remote}/{place.branch}")


def push(commit, place, *options):
    call(
        "git", "push", "--quiet", "--no-follow-tags", *options, place.remote, f"{commit}:refs/heads/{place.branch}"
    )


def call(*command, stdin=""):
    result = process.run(command, TIMEOUT, stdin=stdin, env={**os.environ, **NO_PROMPTS})
    if not result.ok:
        output = f"{result.stdout}\n{result.stderr}".strip()
        raise PublishError(f"`{' '.join(command[:2])}` failed ({result.outcome}):\n{output}")
    return result.stdout
