"""A delivery that was interrupted, refused or overtaken, and a task whose pull request is not merged yet."""
import json
import unittest

from tests.github import CARD_BRANCH, PullRequestTestCase
from tests.support import CARD, CHECK, WORK


class InterruptedDeliveryTest(PullRequestTestCase):
    """Wherever the delivery stops, resume ends with exactly one pull request and no new agent session."""

    def assert_resumes(self):
        pull = self.assert_delivered(self.resume())
        self.assertEqual(self.remote_refs(), {"main": self.base, CARD_BRANCH: pull["headRefOid"]})
        self.assertEqual(len(self.calls()), 1)

    def killed_from_hook(self, name, condition, status=0):
        self.kill_from_hook(name, condition, "Add out", "--check", CHECK, "--pr", steps=[WORK], status=status)

    def test_before_the_push(self):
        self.killed_from_hook("pre-push", "git log -1 --format=%s | grep -q 'close task'", status=1)
        self.assertNotIn(CARD_BRANCH, self.remote_refs())
        self.assert_resumes()

    def test_after_the_push(self):
        self.killed(create="die-before")
        self.assertIn(CARD_BRANCH, self.remote_refs())
        self.assertEqual(self.pulls(), [])
        self.assert_resumes()

    def test_after_the_push_before_git_noted_it(self):
        self.killed(create="die-before")
        self.git("update-ref", "-d", f"refs/remotes/origin/{CARD_BRANCH}")
        self.assert_resumes()

    def test_after_the_pull_request_is_open(self):
        self.killed(create="die-after")
        self.assertEqual(len(self.pulls()), 1)
        self.assert_resumes()

    def test_before_the_cleanup(self):
        self.killed_from_hook("post-checkout", 'test "$(git branch --show-current)" = main')
        self.assertEqual(len(self.pulls()), 1)
        self.assert_resumes()

    def test_by_the_user(self):
        self.plan(create="interrupt")
        result = self.deliver()
        self.assert_exit(result, 130)
        self.assertIn("tdn resume add-out", result.stdout)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.plan()
        self.assert_resumes()

    def test_gh_reports_an_error_after_it_opened_the_pull_request(self):
        self.plan(create="fail-after")
        self.assert_waiting(self.deliver(), "the connection was lost")
        self.plan()
        self.assert_resumes()

    def test_gh_refuses(self):
        self.plan(create="refuse")
        self.assert_waiting(self.deliver(), "fake gh: refused")
        self.plan()
        self.assert_resumes()


class StateOnGitHubTest(PullRequestTestCase):
    """GitHub says how far the delivery came."""

    def test_the_pull_request_is_merged(self):
        self.killed(create="die-after")
        self.squash_merge()
        self.delete_on_remote(CARD_BRANCH)
        self.assert_delivered(self.resume())
        self.assertEqual(list(self.remote_refs()), ["main"])

    def test_the_pull_request_is_merged_and_pulled(self):
        self.killed(create="die-after")
        self.base = self.remote_refs()[CARD_BRANCH]
        self.on_remote("update-ref", "refs/heads/main", self.base)
        self.change_pull(state="MERGED", headRefOid=self.base, mergeCommit={"oid": self.base})
        self.git("switch", "-q", "main")
        self.git("fetch", "-q", "origin")
        self.git("merge", "-q", "--ff-only", "origin/main")
        self.assert_delivered(self.resume())

    def test_the_pull_request_is_closed(self):
        self.killed(create="die-after")
        self.change_pull(state="CLOSED")
        self.assert_waiting(self.resume(), "was closed without a merge", self.pulls()[0]["url"])
        self.assertEqual(len(self.pulls()), 1)
        self.change_pull(state="OPEN")
        self.assert_delivered(self.resume())

    def test_the_remote_branch_was_deleted(self):
        self.killed(create="die-before")
        self.delete_on_remote(CARD_BRANCH)
        self.assert_waiting(self.resume(), "deleted")
        self.assertEqual(list(self.remote_refs()), ["main"])
        self.git("fetch", "-q", "--prune", "origin")
        self.assert_delivered(self.resume())

    def test_the_remote_branch_moved(self):
        self.killed(create="die-before")
        theirs = self.commit_on_remote(CARD_BRANCH, start=CARD_BRANCH)
        self.assert_waiting(self.resume(), "is at another commit")
        self.assertEqual(self.remote_refs()[CARD_BRANCH], theirs)
        self.assertEqual(self.pulls(), [])

    def other_pull(self, **fields):
        return {
            "number": 1, "url": "https://github.com/example/project/pull/1", "state": "CLOSED",
            "headRefName": CARD_BRANCH, "headRefOid": self.base, "baseRefName": "main",
            "isCrossRepository": False, "mergeCommit": None, "title": "Older", "body": "", **fields,
        }

    def test_an_older_pull_request_has_the_same_branch_name(self):
        self.save_pulls([self.other_pull()])
        self.assertEqual(self.assert_delivered(self.deliver(), count=2)["title"], "Add out")

    def test_a_pull_request_from_a_fork_has_the_same_branch_name_and_commit(self):
        self.killed(create="die-before")
        commit = self.remote_refs()[CARD_BRANCH]
        self.save_pulls([self.other_pull(state="OPEN", headRefOid=commit, isCrossRepository=True)])
        self.assertEqual(self.assert_delivered(self.resume(), count=2)["title"], "Add out")


class RefusedWorkTest(PullRequestTestCase):
    def test_the_push_is_refused_and_the_work_is_changed(self):
        hook = self.refuse_push()
        self.assert_waiting(self.deliver(), "no secrets", "git reset --keep HEAD^")
        self.assertNotIn(CARD_BRANCH, self.remote_refs())
        self.assertEqual(self.git("branch", "--show-current"), CARD_BRANCH)
        self.git("reset", "--keep", "HEAD^")
        hook.unlink()
        self.write("more.txt", "more\n")
        self.git("add", "more.txt")
        self.git("commit", "-qm", "feat: more")
        pull = self.assert_delivered(self.resume())
        subjects = self.on_remote("log", "--format=%s", f"main..{pull['headRefName']}").splitlines()
        self.assertEqual(subjects[:2], ["chore: close task add-out", "feat: more"])
        self.assertEqual(subjects.count("chore: close task add-out"), 1)
        self.assertEqual(len(self.calls()), 1)

    def test_the_push_is_refused_once(self):
        hook = self.refuse_push()
        self.assert_waiting(self.deliver(), "no secrets")
        closed = self.git("rev-parse", CARD_BRANCH)
        hook.unlink()
        self.assertEqual(self.assert_delivered(self.resume())["headRefOid"], closed)

    def test_a_commit_hook_refuses_to_close_the_task(self):
        hook = self.hook("commit-msg", "! grep -q 'close task' \"$1\"")
        self.assert_exit(self.deliver(), 1)
        self.assertIn("status: active\n", self.read(".tildone/tasks/add-out.md"))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(list(self.remote_refs()), ["main"])
        hook.unlink()
        self.assert_delivered(self.resume())

    def test_an_unfinished_task_keeps_its_place(self):
        self.assert_open(self.deliver("--attempts", "1", steps=["true"]))
        self.assertEqual(list(self.remote_refs()), ["main"])
        self.assert_delivered(self.resume(steps=[WORK]))


class TwoCardsTestCase(PullRequestTestCase):
    def setUp(self):
        super().setUp()
        for name in ("add-out", "other"):
            self.write(f".tildone/tasks/{name}.md", CARD.format(id=name, status="open", deps=""))
        self.git("add", ".tildone")
        self.git("commit", "-qm", "docs: add cards")
        self.share_main()


class CardOnAListTest(TwoCardsTestCase):
    def test_the_list_opens_the_pull_request_and_stops_there(self):
        self.assert_exit(self.tdn("add-out", "other", "--attempts", "1", steps=["true"]), 1)
        self.git("switch", "-q", "main")
        self.git("branch", "-q", "-D", CARD_BRANCH)
        self.plan(create="die-before")
        result = self.tdn("add-out", "--pr", steps=["exit 99", WORK])
        self.assertEqual(result.returncode, -9, result.stdout + result.stderr)
        self.plan()
        self.assert_refused(self.resume(), f"origin/{CARD_BRANCH} exists", calls=2)
        self.assertEqual([pull["headRefName"] for pull in self.pulls()], [CARD_BRANCH])


class NewCardOnAListTest(PullRequestTestCase):
    """The cards were never committed, so only the task branch has the one that is worked on."""

    def write_card(self, name):
        self.write(f".tildone/tasks/{name}.md", CARD.format(id=name, status="open", deps=""))

    def test_a_card_whose_delivery_failed_is_not_reported_as_done(self):
        self.write_card("add-out")
        self.write_card("other")
        self.assert_exit(self.tdn("add-out", "other", "--attempts", "1", steps=["true"]), 1)
        self.git("switch", "-q", "main")
        self.git("branch", "-q", "-D", CARD_BRANCH)
        self.write_card("add-out")
        self.assert_exit(self.tdn("add-out", "--pr", "--attempts", "1", steps=["exit 99", "true"]), 1)
        self.plan(create="refuse")
        result = self.resume(steps=[WORK])
        self.assert_exit(result, 1)
        self.assertIn("fake gh: refused", result.stderr)
        self.assertIn("Stopped at add-out. Done: none. Left: other.", result.stdout)


class UntilTheMergeTest(TwoCardsTestCase):
    def setUp(self):
        super().setUp()
        self.assert_delivered(self.tdn("add-out", "--pr", steps=[WORK]))

    def assert_still_out(self, *args):
        self.assert_refused(self.tdn(*args), f"origin/{CARD_BRANCH} exists", calls=1)

    def test_the_card_cannot_run_again(self):
        self.assertIn("status: open\n", self.read(".tildone/tasks/add-out.md"))
        self.assert_still_out("add-out")
        self.assert_still_out("add-out", "--pr")
        self.assert_still_out("other", "add-out")

    def test_the_user_starts_again(self):
        self.change_pull(state="CLOSED")
        self.delete_on_remote(CARD_BRANCH)
        self.git("fetch", "-q", "--prune", "origin")
        self.assert_done(self.tdn("add-out", steps=["exit 99", WORK]))

    def test_a_new_request_gets_another_id(self):
        self.git("rm", "-q", ".tildone/tasks/add-out.md")
        self.git("commit", "-qm", "docs: remove a card")
        result = self.tdn("Add out", "--check", CHECK, steps=["exit 99", WORK])
        self.assert_done(result, card="add-out-2")


class EarlierStateTest(PullRequestTestCase):
    def test_state_from_an_earlier_version_is_delivered_directly(self):
        self.assert_open(self.tdn("Add out", "--check", CHECK, "--attempts", "1", steps=["true"]))
        source = self.repo / ".git/tildone/add-out.json"
        fields = json.loads(source.read_text())
        for name in ("place", "commit"):
            self.assertIn(name, fields)
            del fields[name]
        source.write_text(json.dumps(fields))
        self.assert_done(self.resume(steps=[WORK]))
        self.assertEqual(self.pulls(), [])
        self.assertEqual(list(self.remote_refs()), ["main"])


if __name__ == "__main__":
    unittest.main()
