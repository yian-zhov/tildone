"""`tdn run --pr` and `tdn fix --pr`: what must hold before the work, and what GitHub gets after it."""
import json
import shlex
import shutil
import subprocess
import sys
import unittest

from tests.github import CARD_BRANCH, PullRequestTestCase
from tests.support import CARD, CHECK, WORK

BUG_CHECK = "test ! -f bug.txt || test -f fixed.txt || { echo BUG; exit 1; }"
FIX_STEPS = [f"echo x > {name}.txt; git add {name}.txt; git commit -qm '{name}'" for name in ("bug", "fixed")]


class BeforeTheWorkTest(PullRequestTestCase):
    """A run that cannot deliver is refused before it costs anything."""

    def assert_nothing_begins(self, message, *args):
        refs = self.remote_refs()
        result = self.tdn(*(args or ("Add out",)), "--pr", steps=[WORK])
        self.assert_refused(result, message)
        self.assertEqual(self.states(), [])
        self.assertEqual(self.remote_refs(), refs)
        self.assertEqual(self.pulls(), [])

    def test_the_target_has_no_upstream(self):
        self.git("branch", "--unset-upstream", "main")
        self.assert_nothing_begins("main has no upstream branch")

    def test_the_upstream_is_not_on_github(self):
        self.git("remote", "set-url", "origin", str(self.remote))
        self.assert_nothing_begins("origin is not one repository on github.com")

    def test_pushes_go_to_another_repository(self):
        self.git("remote", "set-url", "--push", "origin", "https://github.com/someone/fork.git")
        self.assert_nothing_begins("origin is not one repository on github.com")

    def test_gh_is_not_installed(self):
        (self.bin / "gh").unlink()
        (self.bin / "git").symlink_to(shutil.which("git"))
        self.env["PATH"] = str(self.bin)
        self.assert_nothing_begins("there is no `gh` command on PATH")

    def test_gh_cannot_list_pull_requests(self):
        self.plan(list="refuse")
        self.assert_nothing_begins("fake gh: refused")

    def test_the_target_is_behind(self):
        self.commit_on_remote("main")
        self.assert_nothing_begins("main and origin/main are at different commits")

    def test_the_target_is_ahead(self):
        self.git("commit", "-q", "--allow-empty", "-m", "feat: mine")
        self.base = self.git("rev-parse", "main")
        self.assert_nothing_begins("main and origin/main are at different commits")

    def test_the_remote_has_the_branch(self):
        self.commit_on_remote(CARD_BRANCH)
        self.assert_nothing_begins(f"origin already has a branch {CARD_BRANCH}")

    def test_the_remote_has_the_branch_but_this_clone_follows_only_main(self):
        self.git("config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main")
        self.commit_on_remote(CARD_BRANCH)
        self.assert_nothing_begins(f"origin already has a branch {CARD_BRANCH}")

    def test_the_remote_refuses_a_push(self):
        self.git("config", "remote.origin.receivepack", "false")
        self.assert_nothing_begins("git push")

    def test_there_is_more_than_one_task(self):
        self.assert_nothing_begins("--pr takes one task", "add-out", "add-more")
        self.assert_nothing_begins("`tdn group` delivers several cards as one pull request", "add-out", "add-more")

    def test_the_dry_run_leaves_nothing_on_the_remote(self):
        seen = self.temp / "seen"
        look = f"git --git-dir {shlex.quote(str(self.remote))} for-each-ref > {shlex.quote(str(seen))}"
        self.assert_delivered(self.deliver(steps=[f"{look}; {WORK}"]))
        self.assertEqual(seen.read_text().split(), [self.base, "commit", "refs/heads/main"])


class DeliveryTest(PullRequestTestCase):
    def test_the_card_and_the_receipt_are_in_the_pull_request(self):
        result = self.deliver()
        pull = self.assert_delivered(result)
        self.assertEqual(self.remote_refs(), {"main": self.base, CARD_BRANCH: pull["headRefOid"]})
        self.assertEqual(self.git("rev-parse", f"origin/{CARD_BRANCH}"), pull["headRefOid"])
        self.assertEqual((pull["title"], pull["baseRefName"]), ("Add out", "main"))
        subjects = self.on_remote("log", "--format=%s", f"main..{CARD_BRANCH}").splitlines()
        self.assertEqual(subjects, ["chore: close task add-out", "feat: add out", "chore: start task add-out"])
        self.assertIn("status: done\n", self.on_remote("show", f"{CARD_BRANCH}:.tildone/tasks/add-out.md"))
        verified = self.on_remote("rev-parse", f"{CARD_BRANCH}^")
        for text in ("Add out\n", f"- Verified commit: {verified}", f"    {CHECK}", "- after: exit 0"):
            self.assertIn(text, pull["body"])
        self.assertNotIn("Changed files", pull["body"])
        receipt = self.on_remote("show", f"{CARD_BRANCH}:.tildone/receipts/add-out.md")
        self.assertIn("## Changed files\n\n- out.txt", receipt)
        before_the_work = result.stdout.split("Round 1")[0]
        for text in ("github.com/example/project", CARD_BRANCH):
            self.assertIn(text, before_the_work)
        self.assertNotIn("published", self.calls()[0]["prompt"])

    def test_the_upstream_can_have_another_name(self):
        self.on_remote("update-ref", "refs/heads/trunk", self.base)
        self.git("fetch", "-q", "origin")
        self.git("branch", "-q", "--set-upstream-to", "origin/trunk", "main")
        self.assertEqual(self.assert_delivered(self.deliver())["baseRefName"], "trunk")

    def test_a_long_title_is_cut(self):
        title = "Add out " + "x" * 300
        pull = self.assert_delivered(self.tdn(title, "--check", CHECK, "--pr", steps=[WORK]))
        self.assertEqual(pull["title"], title[:256])

    def test_the_target_moves_during_the_work(self):
        blob = "$(echo theirs | git hash-object -w --stdin)"
        tree = f"$(printf '100644 blob %s\\ttheirs.txt\\n' {blob} | git mktree)"
        move = f"git update-ref refs/heads/main $(git commit-tree {tree} -p main -m theirs)"
        result = self.deliver(steps=[f"{move}; {WORK}"])
        before, self.base = self.base, self.git("rev-parse", "main")
        self.assertNotEqual(self.base, before)
        self.assertIn(f"- Base commit: {before}", self.assert_delivered(result)["body"])
        receipt = self.on_remote("show", f"{CARD_BRANCH}:.tildone/receipts/add-out.md")
        self.assertEqual(receipt.split("## Changed files\n\n")[1], "- out.txt")

    def test_the_target_is_rewritten_during_the_work(self):
        self.git("commit", "-q", "--allow-empty", "-m", "feat: soon gone")
        self.share_main()
        rewrite = "git update-ref refs/heads/main $(git commit-tree main^{tree} -p main~1 -m other)"
        result = self.deliver(steps=[f"{rewrite}; {WORK}"])
        self.base = self.git("rev-parse", "main")
        self.assert_open(result)
        self.assertIn("main no longer contains", result.stderr)
        self.assertEqual(self.pulls(), [])
        self.assertNotIn(CARD_BRANCH, self.remote_refs())

    def test_a_branch_that_appears_on_the_remote_is_not_overwritten(self):
        theirs = f"git --git-dir {shlex.quote(str(self.remote))} update-ref refs/heads/{CARD_BRANCH} main"
        self.assert_waiting(self.deliver(steps=[f"{theirs}; {WORK}"]), "is at another commit")
        self.assertEqual(self.remote_refs()[CARD_BRANCH], self.base)
        self.assertEqual(self.pulls(), [])

    def test_a_fix(self):
        result = self.tdn("Add out", "--check", BUG_CHECK, "--expect", "BUG", "--pr", steps=FIX_STEPS, verb="fix")
        pull = self.assert_delivered(result)
        self.assertEqual(pull["title"], "Add out")
        self.assertIn("## Reproduction", pull["body"])


class HelpTest(PullRequestTestCase):
    def test_exit_code_1_also_stands_for_a_delivery_that_failed(self):
        for verb in ("run", "fix", "resume"):
            shown = self.tdn("--help", verb=verb)
            self.assert_exit(shown, 0)
            self.assertIn("with --pr, also when the checks passed but the delivery failed", shown.stdout)
            self.assertNotIn("the card stays open", shown.stdout)


class WithoutACardTest(PullRequestTestCase):
    """The two steps can be used for work that is not one card."""

    BRANCH = "tdn-group/some-cards"

    def python(self, *lines):
        code = "\n".join(["import sys", "from tildone import publish", *lines])
        return subprocess.run(
            [sys.executable, "-c", code], cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=60
        )

    def test_any_commit_can_go_to_any_branch(self):
        prepare = f"place = publish.prepare('main', {self.BRANCH!r})"
        publish = f"print(publish.publish({self.base!r}, place, 'Some cards', 'Two of them'))"
        for _ in range(2):
            done = self.python(prepare, publish, publish)
            self.assert_exit(done, 0)
            self.assertEqual(done.stdout.split(), [self.pulls()[-1]["url"]] * 2)
            self.assertEqual(self.remote_refs(), {"main": self.base, self.BRANCH: self.base})
            self.change_pull(state="CLOSED", headRefOid="0" * 40)
            self.delete_on_remote(self.BRANCH)
            refused = self.python(prepare)
            self.assertIn(f"origin already has a branch {self.BRANCH}", refused.stderr)
            self.git("fetch", "-q", "--prune", "origin")


class PrivateCardTest(PullRequestTestCase):
    """A private card gives the pull request no name, title or text."""

    def setUp(self):
        super().setUp()
        self.make_private()

    def status(self):
        return self.read(".tildone/tasks/add-out.md").split("status: ")[1].split("\n")[0]

    def receipt(self):
        return self.read(".tildone/receipts/add-out.md")

    def assert_nothing_private(self, pull):
        self.assertRegex(pull["headRefName"], r"^tdn/[0-9a-f]+$")
        history = self.on_remote("log", "--format=%B", "--name-only", pull["headRefName"])
        outward = json.dumps([pull, list(self.remote_refs()), history])
        for private in ("add-out", "Add out", CHECK, ".tildone"):
            self.assertNotIn(private, outward)

    def test_the_pull_request_shows_only_the_work(self):
        pull = self.assert_delivered(self.deliver())
        self.assert_nothing_private(pull)
        self.assertEqual(pull["title"], "feat: add out")
        for text in ("- feat: add out", self.base, pull["headRefOid"], "Checks passed: 1"):
            self.assertIn(text, pull["body"])
        self.assertEqual(self.status(), "done")
        self.assertIn(f"- Pull request: {pull['url']}\n", self.receipt())
        self.assertIn("published", self.calls()[0]["prompt"])

    def test_the_title_of_a_fix_is_the_first_commit_after_the_reproduction(self):
        result = self.tdn("Add out", "--check", BUG_CHECK, "--expect", "BUG", "--pr", steps=FIX_STEPS, verb="fix")
        self.assertEqual(self.assert_delivered(result)["title"], "fixed")

    def test_a_commit_message_with_the_name_of_the_card(self):
        merge = f"{WORK}; git commit -q --amend -m 'feat: out' -m 'Merge main into {CARD_BRANCH}'"
        result = self.deliver(steps=[merge])
        self.assert_exit(result, 1)
        for text in (f"contains {CARD_BRANCH}", "tdn resume add-out"):
            self.assertIn(text, result.stderr)
        self.assertEqual(list(self.remote_refs()), ["main"])
        self.assertEqual(self.status(), "active")
        self.git("commit", "-q", "--amend", "-m", "feat: out")
        self.assert_nothing_private(self.assert_delivered(self.resume()))
        self.assertEqual(len(self.calls()), 1)

    def assert_done_once_open(self, trouble):
        self.killed(create=trouble)
        self.assertEqual(self.status(), "active")
        refs = self.remote_refs()
        pull = self.assert_delivered(self.resume())
        self.assertEqual(self.remote_refs(), refs)
        self.assertEqual(self.status(), "done")
        self.assertEqual(self.receipt().count(f"- Pull request: {pull['url']}\n"), 1)

    def test_interrupted_before_the_pull_request_is_open(self):
        self.assert_done_once_open("die-before")

    def test_interrupted_after_the_pull_request_is_open(self):
        self.assert_done_once_open("die-after")

    def test_work_that_is_refused_can_be_changed(self):
        hook = self.refuse_push()
        result = self.deliver()
        self.assert_exit(result, 1)
        self.assertIn("no secrets", result.stderr)
        self.assertNotIn("git reset", result.stderr)
        hook.unlink()
        self.git("commit", "-q", "--amend", "-m", "feat: another subject")
        self.assertEqual(self.assert_delivered(self.resume())["title"], "feat: another subject")

    def depend(self):
        self.write(".tildone/tasks/more.md", CARD.format(id="more", status="open", deps="\n- add-out"))

    def run_dependent(self):
        more = "echo more > more.txt; git add more.txt; git commit -qm 'feat: more'"
        return self.tdn("more", steps=["exit 99", more])

    def test_a_card_that_depends_on_it_waits_for_the_merge(self):
        pull = self.assert_delivered(self.deliver())
        self.depend()
        self.assert_refused(self.run_dependent(), f"is not merged: {pull['url']}", calls=1)
        self.squash_merge()
        self.assert_refused(self.run_dependent(), "main does not have it yet", calls=1)
        self.git("fetch", "-q", "origin")
        self.assert_refused(self.run_dependent(), "main does not have it yet", calls=1)
        self.git("merge", "-q", "--ff-only", "origin/main")
        self.assert_done(self.run_dependent(), card="more")

    def test_a_card_that_depends_on_it_does_not_accept_a_closed_one(self):
        self.assert_delivered(self.deliver())
        self.depend()
        self.change_pull(state="CLOSED")
        self.assert_refused(self.run_dependent(), "is not merged", calls=1)


if __name__ == "__main__":
    unittest.main()
