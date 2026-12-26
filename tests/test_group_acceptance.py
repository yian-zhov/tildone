"""The acceptance on the group branch, and the delivery to the target."""
import unittest

from tests.groups import BRANCH, GroupTestCase
from tests.support import work_on

LATER = "test -f a.txt && { test ! -f b.txt || test -f repair.txt; }"  # b breaks what a did


class FailedAcceptanceTest(GroupTestCase):
    """Each task passed, but the first card does not pass with the work of the last one."""

    def setUp(self):
        super().setUp()
        self.given("ab", done_when={"a": LATER})
        self.failed = self.group("a", "b")
        self.assert_group_stopped(self.failed, 1, "a, b", "")

    def test_no_agent_repairs_it(self):
        self.assertEqual(len(self.calls()), 2)
        self.assertEqual(self.trees(), ["repo.tdn-group.a"])
        self.assertEqual(self.branches(), ["main", BRANCH])
        for text in (str(self.acceptance), f"exit 1: {LATER}", 'tdn run "<what to fix>"'):
            self.assertIn(text, self.failed.stdout + self.failed.stderr)
        self.assertEqual(self.on_branch("main", "a"), "open")
        self.assert_group_stopped(self.resume(), 1, "a, b", "")
        self.assertEqual(len(self.calls()), 2)

    def repair(self, *args, verb="run", steps=("echo x > repair.txt; git add repair.txt; git commit -qm 'fix: a'",)):
        return self.tdn(*args, cwd=self.acceptance, verb=verb, steps=self.from_now({"acceptance": steps}))

    def test_a_repair_with_tdn_run(self):
        result = self.repair("Repair a", "--check", "test -f repair.txt")
        self.assert_exit(result, 0)
        self.assertIn(f"Done. {BRANCH} has the work.", result.stdout)
        text = self.assert_delivered(self.resume(), "a", "b")
        self.assertIn("status: done\n", self.read(".tildone/tasks/repair-a.md"))
        self.assertIn("- repair.txt\n", text)

    def test_a_repair_that_is_not_finished_is_kept(self):
        self.assert_exit(self.repair("Repair a", "--check", "test -f repair.txt", "--attempts", "1", steps=["true"]), 1)
        self.assert_unchanged(self.resume, 2, str(self.acceptance), "tdn/repair-a")
        self.assertEqual(self.in_tree(self.acceptance, "branch", "--show-current"), "tdn/repair-a")
        self.commit_in(self.acceptance, "repair.txt")
        self.assert_exit(self.repair(verb="resume"), 0)
        self.assert_delivered(self.resume(), "a", "b")

    def test_a_repair_by_hand_must_be_committed(self):
        (self.acceptance / "repair.txt").write_text("x\n")
        self.assert_unchanged(self.resume, 2, str(self.acceptance), "repair.txt")
        self.commit_in(self.acceptance, "repair.txt")
        self.assert_delivered(self.resume(), "a", "b")

    def test_a_group_that_the_user_merged_is_not_accepted_by_that(self):
        self.git("merge", "-q", "--ff-only", BRANCH)
        result = self.resume()
        self.assert_exit(result, 1)
        self.assertIn("The group is not accepted", result.stderr)
        self.assertEqual(self.branches(), ["main", BRANCH])

    def test_the_acceptance_does_not_run_beside_a_repair(self):
        waits = f"{self.touch('began')}; {self.until_file('go')}; echo x > repair.txt; git add .; git commit -qm x"
        process = self.started(
            "Repair a", "--check", "test -f repair.txt", steps={"acceptance": [waits]}, verb="run", cwd=self.acceptance,
        )
        self.wait_for((self.temp / "began").exists, "the agent")
        self.assert_unchanged(self.resume, 2, "still working in this directory", str(self.acceptance.name))
        (self.temp / "go").touch()
        self.assert_exit(self.ended(process), 0)
        self.assert_delivered(self.resume(), "a", "b")


class AcceptanceTest(GroupTestCase):
    def test_each_command_runs_once(self):
        same = f"{self.log()}; true"
        self.given("ab", done_when={"a": same, "b": same}, checks=[same, "test -d ."], setup=same)
        text = self.assert_delivered(self.group("a", "b"), "a", "b")
        self.assertEqual(self.ran().count("repo.tdn-group.a"), 1)
        self.assertEqual(text.count(f"    {same}\n"), 1)
        self.assertIn("    test -d .\n", text)

    def test_checks_must_leave_tracked_files_and_the_branch_alone(self):
        for harm, message in (("echo x >> README", "README"), ("git commit -q --allow-empty -m x", "moved HEAD")):
            with self.subTest(message):
                self.given("ab", done_when={"b": f"case $PWD in *tdn-group*) {harm};; esac; test -f b.txt"})
                result = self.group("a", "b")
                self.assert_group_stopped(result, 1, "a, b", "")
                self.assertIn(message, result.stderr)
                self.git("worktree", "remove", "--force", str(self.acceptance))
                self.git("branch", "-D", BRANCH)
                self.list_file().unlink()

    def test_files_that_the_checks_leave_do_not_stop_the_next_one(self):
        self.given("ab", done_when={"a": f"echo x >> log.txt; {LATER}"})
        self.assert_group_stopped(self.group("a", "b"), 1, "a, b", "")
        self.commit_in(self.acceptance, "repair.txt")
        self.assert_delivered(self.resume(), "a", "b")

    def test_a_receipt_that_cannot_be_committed(self):
        self.given("ab")
        hook = self.hook("commit-msg", 'grep -q "close group" "$1" && { echo no groups >&2; exit 1; }; exit 0')
        result = self.group("a", "b")
        self.assert_group_stopped(result, 1, "a, b", "")
        self.assertIn("no groups", result.stderr)
        self.assertEqual(self.in_tree(self.acceptance, "status", "--porcelain"), "")
        hook.unlink()
        self.assert_delivered(self.resume(), "a", "b")


class TargetTest(GroupTestCase):
    """The target gets only what was accepted, and only as a fast-forward."""

    def setUp(self):
        super().setUp()
        self.given("ab", setup=self.log())

    def move_main(self, name="theirs.txt"):
        """An agent step in which somebody else commits to the target."""
        commit = f"echo theirs > {name}; git add {name}; git commit -qm 'feat: theirs'"
        return f"cd {self.repo}; {commit}; cd {self.tree('b')}"

    def test_a_target_that_moved_is_merged_by_the_user(self):
        result = self.group("a", "b", steps={"b": [f"{self.move_main()}; {work_on('b')}"]})
        self.assertEqual(self.git("rev-parse", "main^"), self.base)
        self.base = self.git("rev-parse", "main")
        self.assert_group_stopped(result, 1, "a, b", "")
        for text in ("main moved", "git merge main", str(self.acceptance)):
            self.assertIn(text, result.stderr)
        self.in_tree(self.acceptance, "merge", "-q", "--no-edit", "main")
        accepted = self.in_tree(self.acceptance, "rev-parse", "HEAD")
        ran = self.ran()
        self.assertIn(f"- Verified commit: {accepted}\n", self.assert_delivered(self.resume(), "a", "b"))
        self.assertEqual(self.ran(), [*ran, "repo.tdn-group.a"])
        self.assertEqual(self.read("theirs.txt"), "theirs\n")

    def test_a_target_that_was_rewritten_is_left_alone(self):
        rewrite = f"cd {self.repo}; git commit -q --amend -m 'docs: other'; cd {self.tree('b')}"
        result = self.group("a", "b", steps={"b": [f"{rewrite}; {work_on('b')}"]})
        self.assertNotEqual(self.git("rev-parse", "main"), self.base)
        self.assert_exit(result, 1)
        self.assertIn(f"main no longer contains {self.base}", result.stderr)

    def test_another_branch_is_checked_out(self):
        result = self.group("a", "b", steps={"b": [f"git -C {self.repo} switch -qc other; {work_on('b')}"]})
        self.assert_exit(result, 1)
        self.assertIn("switch to main", result.stderr)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.git("switch", "-q", "main")
        self.assert_delivered(self.resume(), "a", "b")

    def test_a_file_that_the_user_edits_is_not_overwritten(self):
        edit = f"echo mine > {self.repo}/b.txt; echo mine > {self.repo}/README; {work_on('b')}"
        result = self.group("a", "b", steps={"b": [edit]})
        self.assert_group_stopped(result, 1, "a, b", "")
        self.assertIn("b.txt", result.stderr)
        self.assertEqual((self.read("b.txt"), self.read("README")), ("mine\n", "mine\n"))
        (self.repo / "b.txt").unlink()
        self.assert_delivered(self.resume(), "a", "b")
        self.assertEqual((self.read("b.txt"), self.read("README")), ("b\n", "mine\n"))


if __name__ == "__main__":
    unittest.main()
