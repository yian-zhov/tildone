"""`tdn group --pr`: one pull request for the whole group."""
import unittest

from tests.github import PullRequestTestCase
from tests.groups import BRANCH, GroupTestCase
from tests.support import work_on


class GroupPullRequestTestCase(PullRequestTestCase, GroupTestCase):
    """Cards a, b and c on main, which is at the same commit on the remote."""

    def setUp(self):
        super().setUp()
        self.given(setup=self.log())
        self.share_main()

    def deliver(self, *args, steps=None):
        return self.group("a", "b", "c", "--pr", *args, steps=steps)

    def accepted(self):
        """How often the acceptance ran."""
        return self.ran().count("repo.tdn-group.a")

    def assert_opened(self, result, count=1):
        """The last pull request holds the group, the target did not move, and nothing is left here."""
        self.assert_exit(result, 0)
        self.assertEqual(len(self.pulls()), count)
        pull = self.pulls()[-1]
        self.assertIn(pull["url"], result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(sorted(self.remote_refs()), ["main", BRANCH])
        self.assertEqual(self.remote_refs()[BRANCH], pull["headRefOid"])
        self.assert_cleaned_up()
        return pull


class DeliveryTest(GroupPullRequestTestCase):
    def test_one_pull_request_has_every_task(self):
        result = self.deliver("--jobs", "2")
        pull = self.assert_opened(result)
        self.assertEqual((pull["title"], pull["baseRefName"]), ("Add out and 2 more", "main"))
        accepted = self.on_remote("rev-parse", f"{BRANCH}^")
        for text in (f"- Verified commit: {accepted}\n", "- c: Add out\n", "    test -f b.txt\n", "- exit 0 ("):
            self.assertIn(text, pull["body"])
        self.assertNotIn("Changed files", pull["body"])
        for name in "abc":
            self.assertEqual(self.on_branch(f"origin/{BRANCH}", name), "done")
            self.assertEqual(self.on_branch("main", name), "open")
        before_the_work = result.stdout.split("Checks before any work")[0]
        for text in ("github.com/example/project", BRANCH):
            self.assertIn(text, before_the_work)

    def test_what_a_pull_request_needs_is_checked_first(self):
        with self.subTest("the remote has the branch"):
            self.commit_on_remote(BRANCH)
            self.git("fetch", "-q", "origin")
            self.assert_unchanged(self.deliver, 2, f"origin already has a branch {BRANCH}")
            self.delete_on_remote(BRANCH)
        with self.subTest("no upstream"):
            self.git("branch", "--unset-upstream", "main")
            self.assert_unchanged(self.deliver, 2, "main has no upstream branch")
        self.assertEqual(self.pulls(), [])
        self.assertEqual(list(self.remote_refs()), ["main"])

    def test_a_target_that_moved_does_not_stop_it(self):
        move = f"cd {self.repo}; echo x > x.txt; git add x.txt; git commit -qm 'feat: theirs'; cd {self.tree('b')}"
        result = self.deliver(steps={"b": [f"{move}; {work_on('b')}"]})
        before, self.base = self.base, self.git("rev-parse", "main")
        self.assertNotEqual(before, self.base)
        self.assertIn(f"- Base commit: {before}\n", self.assert_opened(result)["body"])

    def test_a_target_that_was_rewritten_stops_it(self):
        rewrite = f"cd {self.repo}; git commit -q --amend -m 'docs: other'; cd {self.tree('b')}"
        result = self.deliver(steps={"b": [f"{rewrite}; {work_on('b')}"]})
        self.assert_exit(result, 1)
        self.assertIn(f"main no longer contains {self.base}", result.stderr)
        self.assertEqual(list(self.remote_refs()), ["main"])


class UntilTheMergeTest(GroupPullRequestTestCase):
    """The cards are done on the group branch only."""

    def assert_no_card_can_run(self):
        for verb, *names in (("run", "b"), ("fix", "b"), ("run", "c", "b"), ("group", "c", "a")):
            with self.subTest(verb=verb, names=names):
                self.assert_unchanged(
                    lambda: self.tdn(*names, verb=verb), 2, f"{names[0]} is done on origin/{BRANCH}",
                    "git fetch --prune",
                )

    def test_after_the_merge_the_cards_are_done(self):
        self.assert_opened(self.deliver())
        self.assert_no_card_can_run()
        self.squash_merge()
        self.git("pull", "-q", "--ff-only")
        for name in "abc":
            self.assertEqual(self.on_branch("main", name), "done")

    def test_after_a_pull_request_was_closed_the_cards_can_run_again(self):
        self.assert_opened(self.deliver())
        self.change_pull(state="CLOSED")
        self.assert_no_card_can_run()
        self.delete_on_remote(BRANCH)
        self.git("fetch", "-q", "--prune", "origin")
        result = self.deliver(steps={name: [work_on(name)] for name in "abc"})
        self.assert_opened(result, count=2)


class InterruptedDeliveryTest(GroupPullRequestTestCase):
    """The acceptance passed. Resume goes on with the delivery, without a new acceptance."""

    def assert_waiting(self, result, *messages):
        self.assert_group_stopped(result, 1, "a, b, c", "")
        for message in messages:
            self.assertIn(message, result.stderr)
        self.assertEqual(self.trees(), ["repo.tdn-group.a"])

    def assert_resumes(self):
        self.assertEqual(self.accepted(), 1)
        self.plan()
        self.assert_opened(self.resume())
        self.assertEqual(self.accepted(), 1)
        self.assertEqual(len(self.calls()), 3)

    def test_killed_around_the_pull_request(self):
        for trouble, opened in (("die-before", 0), ("die-after", 1)):
            with self.subTest(trouble):
                self.plan(create=trouble)
                self.assert_exit(self.deliver(), -9)
                self.assertEqual(len(self.pulls()), opened)
                self.assert_resumes()
                self.delete_on_remote(BRANCH)
                self.git("fetch", "-q", "--prune", "origin")
                self.save_pulls([])
                (self.temp / "ran").unlink()
                for path in (self.temp / "agents").iterdir():
                    path.unlink()

    def test_the_user_interrupts(self):
        self.plan(create="interrupt")
        self.assert_group_stopped(self.deliver(), 130, "a, b, c", "")
        self.assert_resumes()

    def test_gh_refuses(self):
        self.plan(create="refuse")
        self.assert_waiting(self.deliver(), "fake gh: refused")
        self.assert_resumes()

    def refuse(self, name):
        """A hook that refuses the push if the group branch has this file."""
        return self.hook("pre-push", f"git cat-file -e {BRANCH}:{name} 2> /dev/null || exit 0; echo no {name}; exit 1")

    def test_the_push_is_refused(self):
        hook = self.refuse("c.txt")
        self.assert_waiting(self.deliver(), "no c.txt", str(self.acceptance))
        self.assertEqual(list(self.remote_refs()), ["main"])
        hook.unlink()
        self.assert_resumes()

    def test_work_that_changed_after_a_refusal_is_accepted_again(self):
        self.refuse("secret.txt")
        result = self.deliver(steps={"b": [f"echo x > secret.txt; git add secret.txt; {work_on('b')}"]})
        self.assert_waiting(result, "no secret.txt")
        self.in_tree(self.acceptance, "rm", "-q", "secret.txt")
        self.in_tree(self.acceptance, "commit", "-qm", "fix: remove the secret")
        changed = self.in_tree(self.acceptance, "rev-parse", "HEAD")
        self.assertIn(f"- Verified commit: {changed}\n", self.assert_opened(self.resume())["body"])
        self.assertEqual(self.accepted(), 2)

    def test_the_pull_request_was_closed(self):
        self.plan(create="die-after")
        self.assert_exit(self.deliver(), -9)
        self.plan()
        self.change_pull(state="CLOSED")
        self.assert_waiting(self.resume(), "was closed without a merge")
        self.change_pull(state="OPEN")
        self.assert_resumes()


if __name__ == "__main__":
    unittest.main()
