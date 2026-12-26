"""Continuing a group from what the repository holds: its branches, its working trees and its cards."""
import shlex
import shutil
import subprocess
import unittest

from tests.groups import BRANCH, GroupTestCase
from tests.support import CHECK, work_on


class UnfinishedTaskTest(GroupTestCase):
    """Task a is done, and b failed. Its working tree is still there."""

    def setUp(self):
        super().setUp()
        self.given()
        result = self.group("a", "b", "c", "--attempts", "1", steps={"b": ["true"]})
        self.assert_group_stopped(result, 1, "a", "b, c")
        self.assertEqual(self.trees(), ["repo.tdn.b"])

    def test_a_new_session_continues(self):
        self.assert_delivered(self.resume(steps={"b": [work_on("b")]}), "a", "b", "c")
        self.assertIn("interrupted", self.calls_of("b")[1]["prompt"])
        self.assertEqual([len(self.calls_of(name)) for name in "abc"], [1, 2, 1])

    def test_work_that_was_finished_by_hand_needs_no_session(self):
        self.commit_in(self.tree("b"), "b.txt")
        self.assert_delivered(self.resume(), "a", "b", "c")
        self.assertEqual([len(self.calls_of(name)) for name in "abc"], [1, 1, 1])

    def test_it_can_fail_again(self):
        (self.tree("b") / "draft.txt").write_text("mine\n")
        result = self.resume("--attempts", "1", steps={"b": ["true"]})
        self.assert_group_stopped(result, 1, "a", "b, c")
        self.assertEqual((self.tree("b") / "draft.txt").read_text(), "mine\n")
        self.assertEqual(self.calls_of("c"), [])

    def test_the_id_of_any_card_stands_for_the_group(self):
        self.assert_exit(self.resume("c", "--attempts", "1", steps={"b": ["true"]}), 1)
        self.assert_delivered(self.resume("a", steps={"b": [work_on("b")]}), "a", "b", "c")

    def test_jobs_can_be_given_again(self):
        # The one that was interrupted and the one that has not begun wait for each other.
        self.assert_delivered(self.resume("--jobs", "2", steps={
            "b": [f"{self.touch('in-b')}; {self.until_file('in-c')}; {work_on('b')}"],
            "c": [f"{self.touch('in-c')}; {self.until_file('in-b')}; {work_on('c')}"],
        }), "a", "b", "c")

    def test_the_user_removed_the_working_tree_and_the_branch(self):
        self.git("worktree", "remove", "--force", str(self.tree("b")))
        self.git("branch", "-D", "tdn/b")
        self.assert_delivered(self.resume(steps={"b": [work_on("b")]}), "a", "b", "c")
        self.assertNotIn("interrupted", self.calls_of("b")[1]["prompt"])

    def test_the_user_removed_only_the_working_tree(self):
        self.git("worktree", "remove", "--force", str(self.tree("b")))
        self.assert_unchanged(self.resume, 2, str(self.tree("b")), "tdn/b")

    def test_the_group_branch_is_missing(self):
        self.git("branch", "-D", BRANCH)
        self.assert_unchanged(self.resume, 2, f"{BRANCH} is missing", str(self.list_file()), str(self.tree("b")))

    def test_from_the_working_tree_of_a_task(self):
        for args in ((), ("b",)):
            with self.subTest(args):
                self.assert_unchanged(
                    lambda: self.tdn(*args, cwd=self.tree("b"), verb="resume"), 2, f"in {self.repo}"
                )

    def test_the_user_can_go_on_in_the_own_working_tree(self):
        self.write("notes.txt", "mine\n")
        self.git("switch", "-q", "-c", "other")
        self.assert_exit(self.resume(steps={"b": [work_on("b")]}), 1)
        self.assertEqual(self.branches(), ["main", "other", BRANCH])
        self.git("switch", "-q", "main")
        self.assert_delivered(self.resume(), "a", "b", "c")
        self.assertEqual(self.read("notes.txt"), "mine\n")


class OtherTasksTest(GroupTestCase):
    """What else the user can start while a group is not finished."""

    def setUp(self):
        super().setUp()
        self.given("abcde", deps={"b": "a"})
        self.assert_group_stopped(self.group("a", "b", "c", "--attempts", "1", steps={"a": ["true"]}), 1, "", "a, b, c")

    def test_its_cards_belong_to_the_group(self):
        for verb in ("run", "fix"):
            for name in ("a", "b", "c"):
                with self.subTest(verb=verb, name=name):
                    self.assert_unchanged(lambda: self.tdn(name, verb=verb), 2, f"{name} belongs to a group")

    def test_a_second_group_or_list_waits_until_the_first_is_dropped(self):
        for verb in ("group", "run"):
            with self.subTest(verb):
                result = self.assert_unchanged(
                    lambda: self.tdn("d", "e", verb=verb), 2, "a, b, c", "`tdn resume` continues it"
                )
        commands = [line for line in result.stderr.splitlines() if line.startswith("  ")]
        for command in commands:
            subprocess.run(command, shell=True, cwd=self.repo, env=self.env, check=True)
        self.assert_cleaned_up()
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assert_exit(self.group("d", "e"), 0)

    def test_another_task_runs_as_before_and_needs_its_id(self):
        failed = self.tdn("Add out", "--check", CHECK, "--attempts", "1", steps={"home": ["true"]})
        self.assert_exit(failed, 1)
        self.git("switch", "-q", "main")
        result = self.assert_unchanged(self.resume, 2, "more than one", "  a, b, c: a group", "  add-out: Add out")
        self.assertNotIn("a list", result.stderr)
        self.git("switch", "-q", "tdn/add-out")
        self.write("out.txt", "hello\n")
        self.git("add", "out.txt")
        self.git("commit", "-qm", "feat: out")
        self.assert_exit(self.resume("add-out"), 0)
        self.assertTrue(self.list_file().exists())

    def test_jobs_are_only_for_a_group(self):
        self.assert_exit(self.tdn("d", "--attempts", "1", steps={"home": ["true"]}), 1)
        self.assert_unchanged(lambda: self.resume("d", "--jobs", "2"), 2, "--jobs is only for a group")


class KilledTest(GroupTestCase):
    """Only tdn itself is killed, between two of its steps."""

    def killed(self, *args, ref, old, steps=None):
        """Kill tdn as soon as it has moved `ref` away from the commit `old`."""
        moved = f"grep ' {ref}$' | grep -qv ' {old} '"
        self.kill_from_hook(
            "reference-transaction", f'test "$1" = committed && {moved}', *args,
            steps=self.from_now(steps), verb="group",
        )
        self.wait_until_free()

    def test_a_task_that_was_added_is_only_cleaned_up(self):
        self.given(done_when={"a": f"{self.log()}; test -f a.txt"})
        self.killed("a", "b", "c", ref=f"refs/heads/{BRANCH}", old=self.base)
        self.assertEqual(self.on_branch(BRANCH, "a"), "done")
        self.assertEqual(self.trees(), ["repo.tdn.a"])
        self.assertIn("tdn/a", self.branches())
        self.assertEqual(len(self.ran()), 2)
        self.assert_delivered(self.resume(), "a", "b", "c")
        self.assertEqual(self.ran()[2:], ["repo.tdn-group.a"])
        self.assertEqual(len(self.calls()), 3)

    def test_work_after_a_task_was_added_is_not_removed(self):
        self.given()
        self.killed("a", "b", "c", ref=f"refs/heads/{BRANCH}", old=self.base)
        with self.subTest("a changed file"):
            (self.tree("a") / "a.txt").write_text("changed\n")
            self.assert_unchanged(self.resume, 2, str(self.tree("a")))
            self.in_tree(self.tree("a"), "checkout", "a.txt")
        with self.subTest("a commit"):
            self.commit_in(self.tree("a"), "late.txt")
            self.assert_unchanged(self.resume, 2, str(self.tree("a")))
            self.git("worktree", "remove", str(self.tree("a")))
            self.assert_unchanged(self.resume, 2, "tdn/a")

    def test_a_removal_that_was_cut_short_is_finished(self):
        self.given()
        self.killed("a", "b", "c", ref=f"refs/heads/{BRANCH}", old=self.base)
        (self.tree("a") / "README").unlink()
        self.assert_delivered(self.resume(), "a", "b", "c")

    def test_a_directory_that_is_no_working_tree_any_more_is_named(self):
        self.given()
        self.killed("a", "b", "c", ref=f"refs/heads/{BRANCH}", old=self.base)
        (self.tree("a") / ".git").unlink()
        self.assert_unchanged(self.resume, 2, f"{self.tree('a')} is no longer a Git worktree", "git worktree prune")
        shutil.rmtree(self.tree("a"))
        self.git("worktree", "prune")
        self.assert_delivered(self.resume(), "a", "b", "c")

    def test_a_group_that_was_delivered_is_only_cleaned_up(self):
        self.given("ab", setup=self.log())
        self.killed("a", "b", ref="refs/heads/main", old=self.base)
        self.assertEqual(self.on_branch("main", "b"), "done")
        self.assertEqual(self.trees(), ["repo.tdn-group.a"])
        ran = self.ran()
        self.git("switch", "-q", "-c", "other")
        self.assert_exit(self.resume(), 0)
        self.assertEqual(self.ran(), ran)
        self.assert_cleaned_up()
        self.assertEqual(self.branches(), ["main", "other"])

    def test_an_acceptance_that_passed_runs_again(self):
        self.given("ab", setup=self.log())
        self.kill_from_hook(
            "post-commit", "git log -1 --format=%s | grep -q 'close group'", "a", "b", steps={}, verb="group"
        )
        self.wait_until_free()
        ran = self.ran()
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assert_delivered(self.resume(), "a", "b")
        self.assertEqual(self.ran(), [*ran, "repo.tdn-group.a"])
        subjects = self.git("log", "--format=%s", "main").splitlines()
        self.assertEqual(subjects.count("chore: close group a"), 1)


class NotBegunTest(GroupTestCase):
    """A task whose `setup` failed left a working tree without any work."""

    def setUp(self):
        super().setUp()
        ready = shlex.quote(str(self.temp / "ready"))
        self.given(setup=f"test -e {ready} || {{ echo half > half.txt; exit 1; }}")
        self.write(".git/info/exclude", "half.txt\n")
        self.assert_group_stopped(self.group("a", "b", "c"), 2, "", "a, b, c")
        self.assertTrue((self.tree("a") / "half.txt").exists())
        (self.temp / "ready").touch()

    def test_the_working_tree_is_replaced(self):
        has_half = f"test -e half.txt && exit 97; {work_on('a')}"
        self.assert_delivered(self.resume(steps={"a": [has_half]}), "a", "b", "c")

    def test_a_working_tree_that_was_deleted_by_hand_is_replaced(self):
        shutil.rmtree(self.tree("a"))
        self.assert_delivered(self.resume(), "a", "b", "c")

    def test_a_working_tree_with_a_file_that_is_not_committed_is_kept(self):
        for name in ("mine.txt", "README"):
            with self.subTest(name):
                (self.tree("a") / name).write_text("mine\n")
                self.assert_unchanged(self.resume, 2, str(self.tree("a")))
                self.assertEqual((self.tree("a") / name).read_text(), "mine\n")
                self.in_tree(self.tree("a"), "checkout", "-q", "README")

    def test_a_working_tree_with_a_commit_is_kept(self):
        commit = self.commit_in(self.tree("a"), "mine.txt")
        self.assert_unchanged(self.resume, 2, str(self.tree("a")))
        self.assertEqual(self.in_tree(self.tree("a"), "rev-parse", "HEAD"), commit)


if __name__ == "__main__":
    unittest.main()
