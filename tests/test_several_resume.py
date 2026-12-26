import json
import shlex
import unittest

from tests.support import CARD, CHECK, KILL_TDN, WORK, ListTestCase, work_on

LOG = "echo x >> log.txt"


class ResumeListTestCase(ListTestCase):
    def setUp(self):
        super().setUp()
        go = shlex.quote(str(self.temp / "go"))
        # Kills tdn the first time that the card's checks run, before there is any work.
        self.dies_first = f"test -f {go} || {{ touch {go}; kill -9 $PPID; }}; test -f b.txt"

    def write_cards(self, **checks):
        for name in ("a", "b", "c"):
            self.card(name, check=checks.get(name))

    def killed(self, *names, steps):
        result = self.tdn(*names, steps=steps)
        self.assertEqual(result.returncode, -9, result.stdout + result.stderr)
        self.wait_for(self.unlocked, "the agent to end")

    def stop_between(self, **checks):
        """Deliver a, then kill tdn before b has any work."""
        self.write_cards(b=self.dies_first, **checks)
        self.commit_cards()
        self.killed("a", "b", "c", steps=[work_on("a")])
        self.assertEqual(self.closed(), ["a"])
        self.assertEqual(self.states(), [])

    def fail_in_b(self):
        """Deliver a, then fail in b, and go back to main."""
        result = self.tdn("a", "b", "c", "--attempts", "1", steps=[work_on("a"), "true"])
        self.assert_exit(result, 1)
        self.git("switch", "-q", "main")

    def commit_theirs(self):
        self.write("theirs.txt", "theirs\n")
        self.git("add", "theirs.txt")
        self.git("commit", "-qm", "feat: theirs")
        return self.git("rev-parse", "HEAD")

    def assert_unchanged(self, result, code, message):
        """Nothing moved: `result` is called after the state was read."""
        before = self.snapshot()
        done = result()
        self.assert_exit(done, code)
        self.assertIn(message, done.stderr)
        self.assertEqual(self.snapshot(), before)
        return done

    def snapshot(self):
        names = ("for-each-ref", "status --porcelain", "branch --show-current")
        return [self.git(*name.split()) for name in names] + [len(self.calls()), self.states(), self.saved_list()]


class InterruptedCardTest(ResumeListTestCase):
    """The list stopped in the middle of a card."""

    def test_finished_work_is_closed_and_the_list_goes_on(self):
        self.write_cards()
        self.commit_cards()
        self.killed("a", "b", "c", steps=[work_on("a"), f"{work_on('b')}; {KILL_TDN}"])
        self.assertEqual(self.git("branch", "--show-current"), "tdn/b")
        self.assert_finished(self.resume(steps=[work_on("c")]), "a", "b", "c")
        self.assertEqual(self.closed(), ["a", "b", "c"])
        self.assertEqual(len(self.calls()), 3)

    def test_failed_work_goes_to_a_new_session_and_the_list_goes_on(self):
        self.write_cards()
        self.commit_cards()
        self.fail_in_b()
        self.assert_finished(self.resume(steps=[work_on("b"), work_on("c")]), "a", "b", "c")
        self.assertIn("interrupted", self.calls()[2]["prompt"])
        self.assertNotIn("interrupted", self.calls()[3]["prompt"])

    def test_a_second_failure_stops_the_list_again(self):
        self.write_cards()
        self.commit_cards()
        self.fail_in_b()
        result = self.resume("--attempts", "1", steps=["true"])
        self.assert_stopped(result, 1, "Stopped at b. Done: a. Left: c.", branch="tdn/b")
        self.assertIn("To continue: tdn resume b", result.stderr)

    def test_a_delivered_card_is_only_cleaned_up(self):
        self.write_cards(a=f"{LOG}; test -f a.txt")
        self.commit_cards()
        self.kill_from_hook(
            "reference-transaction", 'test "$1" = committed && grep -q " refs/heads/main$"',
            "a", "b", "c", steps=[work_on("a")],
        )
        self.assertEqual(self.git("branch", "--show-current"), "tdn/a")
        logged = self.read("log.txt")
        self.assert_finished(self.resume(steps=[work_on("b"), work_on("c")]), "a", "b", "c")
        self.assertEqual(self.read("log.txt"), logged)  # the checks of a did not run again
        self.assertEqual(self.git("status", "--porcelain"), "?? log.txt")

    def test_a_target_that_moved_is_merged_first(self):
        self.write_cards()
        self.commit_cards()
        self.killed("a", "b", "c", steps=[work_on("a"), f"{work_on('b')}; {KILL_TDN}"])
        self.git("switch", "-q", "main")
        moved = self.commit_theirs()
        result = self.resume()
        self.assert_stopped(result, 1, "Stopped at b. Done: a. Left: c.", branch="tdn/b")
        self.assertIn("main moved", result.stderr)
        self.assertEqual(self.git("rev-parse", "main"), moved)
        self.git("merge", "-q", "--no-edit", "main")
        self.assert_finished(self.resume(steps=[work_on("c")]), "a", "b", "c")

    def test_a_card_that_was_finished_elsewhere_is_reported_as_done(self):
        self.write_cards()
        self.commit_cards()
        self.fail_in_b()
        self.assert_exit(self.tdn("c", steps=["exit 99"] * 2 + [work_on("c")]), 0)
        # The branch of b began before that, so the card of c is still open there.
        result = self.resume("--attempts", "1", steps=["true"])
        self.assert_stopped(result, 1, "Stopped at b. Done: a, c. Left: none.", branch="tdn/b")
        self.assertIn("status: open\n", self.read(".tildone/tasks/c.md"))


class BetweenCardsTest(ResumeListTestCase):
    """The list stopped after one card was delivered and before the next one had any work."""

    def test_from_another_branch(self):
        self.stop_between(a=f"{LOG}; test -f a.txt")
        self.git("switch", "-q", "-c", "other", self.base)
        self.write("notes.txt", "mine\n")
        refused = self.assert_unchanged(self.resume, 2, "ignore these files first:\n  notes.txt")
        self.assertNotIn("log.txt", refused.stderr)
        (self.repo / "notes.txt").unlink()
        self.assert_finished(self.resume(steps=[work_on("b"), work_on("c")]), "a", "b", "c")
        self.assertEqual(self.git("rev-parse", "other"), self.base)

    def test_the_next_card_starts_from_a_target_that_moved(self):
        self.stop_between()
        moved = self.commit_theirs()
        self.assert_finished(self.resume(steps=[work_on("b"), work_on("c")]), "a", "b", "c")
        self.assertIn(f"- Base commit: {moved}\n", self.read(".tildone/receipts/b.md"))

    def test_a_card_that_was_finished_in_another_way_is_skipped(self):
        self.stop_between()
        self.assert_exit(self.tdn("c", steps=["exit 99", work_on("c")]), 0)
        self.assert_finished(self.resume(steps=[work_on("b")]), "a", "b", "c")
        self.assertEqual(self.closed(), ["a", "c", "b"])

    def test_an_edited_card_is_used_as_it_is_now(self):
        self.stop_between()
        self.card("other")
        self.card("b", "other", check="test -f new.txt")
        self.git("add", ".tildone")
        self.git("commit", "-qm", "docs: edit a card")
        refused = self.assert_unchanged(self.resume, 2, "b: depends on other, which is open")
        self.assertIn("Stopped at b. Done: a. Left: c.", refused.stdout)
        self.assertIn("To continue: tdn resume b", refused.stdout)
        self.card("other", status="done")
        self.assert_finished(self.resume(steps=[
            "touch new.txt; git add new.txt; git commit -qm 'feat: new'", work_on("c")
        ]), "a", "b", "c")
        self.assertIn("    test -f new.txt\n", self.read(".tildone/receipts/b.md"))

    def test_a_card_that_can_no_longer_run_is_named(self):
        self.stop_between()
        self.card("b", status="blocked")
        self.assert_unchanged(self.resume, 2, "b: status is blocked")
        self.card("b")
        self.git("branch", "tdn/b")
        self.assert_unchanged(self.resume, 2, "branch tdn/b already exists")

    def test_a_card_that_cannot_be_read_stops_the_list_at_its_turn(self):
        self.stop_between()
        source = self.repo / ".tildone/tasks/c.md"
        self.git("rm", "-q", str(source))
        self.git("commit", "-qm", "docs: drop a card")
        result = self.resume(steps=[work_on("b")])
        self.assert_stopped(result, 2, "Stopped at c. Done: a, b. Left: none.")
        self.assertIn(".tildone/tasks/c.md", result.stderr)
        source.write_text("no fields\n")
        self.assert_unchanged(self.resume, 2, ".tildone/tasks/c.md: the card must start with")
        self.card("c")
        self.assert_finished(self.resume(steps=[work_on("c")]), "a", "b", "c")

    def test_a_list_without_cards_left_is_deleted(self):
        self.stop_between()
        for name in ("b", "c"):
            steps = ["exit 99"] * len(self.calls()) + [work_on(name)]
            self.assert_exit(self.tdn(name, steps=steps), 0)
        self.assert_finished(self.resume(), "a", "b", "c")
        self.assertEqual(len(self.calls()), 3)
        self.assert_exit(self.resume(), 2)


class DeletedBranchTest(ResumeListTestCase):
    """The user gave up the work on a card and deleted its branch."""

    def give_up(self):
        self.fail_in_b()
        self.git("branch", "-D", "tdn/b")

    def test_a_committed_card_starts_again(self):
        self.write_cards()
        self.commit_cards()
        self.give_up()
        self.assert_finished(self.resume(steps=[work_on("b"), work_on("c")]), "a", "b", "c")
        self.assertNotIn("interrupted", self.calls()[2]["prompt"])
        self.assertIn("- Rounds: 1\n", self.read(".tildone/receipts/b.md"))

    def test_a_private_card_must_be_opened_first(self):
        self.make_private()
        self.write_cards()
        self.give_up()
        self.assert_unchanged(self.resume, 2, "set its status back to open in .tildone/tasks/b.md")
        self.card("b")
        self.assert_finished(self.resume(steps=[work_on("b"), work_on("c")]), "a", "b", "c")

    def test_a_card_that_was_never_committed_is_missing(self):
        self.write_cards()
        self.give_up()
        self.assert_unchanged(self.resume, 2, ".tildone/tasks/b.md")
        self.card("b")
        self.assert_finished(self.resume(steps=[work_on("b"), work_on("c")]), "a", "b", "c")


class ChoosingTest(ResumeListTestCase):
    """What an id stands for, and when one is needed."""

    def fail_another(self, name="Add out"):
        steps = ["exit 99"] * len(self.calls()) + ["true"]
        self.assert_exit(self.tdn(name, "--attempts", "1", *(
            ("--check", CHECK) if " " in name else ()
        ), steps=steps), 1)
        self.git("switch", "-q", "main")

    def test_any_id_on_the_list_stands_for_the_list(self):
        for name in ("a", "b", "c"):  # done, interrupted and not started
            with self.subTest(name):
                self.write_cards()
                self.git("add", ".tildone")
                self.git("commit", "-q", "--allow-empty", "-m", "docs: add cards")
                start = self.git("rev-parse", "main")
                self.fail_in_b()
                self.assert_finished(self.resume(name, steps=[work_on("b"), work_on("c")]), "a", "b", "c")
                self.git("reset", "-q", "--hard", start)
                (self.temp / "calls").unlink()

    def test_another_task_makes_an_id_necessary_and_leaves_the_list_alone(self):
        self.stop_between()
        self.fail_another()
        refused = self.assert_unchanged(self.resume, 2, "more than one")
        self.assertIn("  a, b, c: ", refused.stderr)
        self.assertIn("  add-out: Add out", refused.stderr)
        saved = self.saved_list()
        self.assert_exit(self.resume("add-out", steps=[WORK]), 0)
        self.assertEqual(self.saved_list(), saved)
        self.assertEqual(self.closed(), ["a", "add-out"])
        self.assert_finished(self.resume(steps=[work_on("b"), work_on("c")]), "a", "b", "c")

    def test_an_unknown_id_is_refused(self):
        self.stop_between()
        self.assert_unchanged(lambda: self.resume("other"), 2, "no saved state for 'other'")

    def test_the_interrupted_card_that_is_named_goes_first(self):
        self.write_cards(c=f"{LOG}; test -f c.txt")
        self.commit_cards()
        self.fail_in_b()
        self.fail_another("c")
        self.git("clean", "-qf")
        result = self.resume("c", steps=[work_on("c"), work_on("b")])
        # What the checks of c left does not keep b from being resumed, and is not taken for the work on b.
        self.assert_stopped(result, 1, "Stopped at b. Done: a, c. Left: none.", branch="tdn/b")
        self.assertIn("main moved", result.stderr)
        self.assertEqual(self.closed(), ["a", "c"])
        self.git("merge", "-q", "--no-edit", "main")
        self.assert_finished(self.resume(), "a", "b", "c")
        self.assertEqual(len(self.calls()), 5)

    def test_interrupted_cards_go_in_the_order_of_the_list(self):
        self.write_cards()
        self.commit_cards()
        self.fail_in_b()
        self.fail_another("c")
        result = self.resume(steps=[work_on("b"), work_on("c")])
        self.assert_stopped(result, 1, "Stopped at c. Done: a, b. Left: none.", branch="tdn/c")


class EarlierVersionTest(ResumeListTestCase):
    """State that was saved before there were lists."""

    def test_a_task_resumes_as_before(self):
        # The id is also the name of the file that a list is saved in.
        self.write(".tildone/tasks/list.md", CARD.format(id="list", status="open", deps=""))
        self.assert_exit(self.tdn("list", "--attempts", "1", steps=["true"]), 1)
        source = self.repo / ".git/tildone/list.json"
        fields = json.loads(source.read_text())
        self.assertEqual(sorted(fields), [
            "approved", "base", "before", "card", "commit", "expected", "fix", "home", "known", "place", "private",
            "project", "reproduction", "rounds", "sessions", "setup", "target",
        ])
        # These came after the first version.
        for name in ("approved", "commit", "expected", "fix", "home", "place", "reproduction", "setup"):
            del fields[name]
        source.write_text(json.dumps(fields))
        self.assert_done(self.resume(steps=[WORK]), card="list")


if __name__ == "__main__":
    unittest.main()
