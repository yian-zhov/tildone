"""The tasks of a group: `setup`, adding them to the group branch one by one, and the first one that fails."""
import shlex
import unittest

from tests.groups import BRANCH, GroupTestCase
from tests.support import work_on


class SetupTest(GroupTestCase):
    def test_it_runs_before_each_run_of_the_checks(self):
        self.write(".gitignore", "installed\n")
        self.git("add", ".")
        checks = {name: f"test -f installed && test -f {name}.txt" for name in "ab"}
        self.given("ab", done_when=checks, setup=f"{self.log()}; touch installed")
        text = self.assert_delivered(self.group("a", "b"), "a", "b")
        self.assertEqual(self.ran(), ["repo.tdn.a"] * 2 + ["repo.tdn.b"] * 2 + ["repo.tdn-group.a"])
        self.assertFalse((self.repo / "installed").exists())
        for receipt in (text, self.read(".tildone/receipts/b.md")):
            self.assertRegex(receipt, r"## Checks\n\n    basename .*; touch installed\n")

    def test_a_task_does_not_begin_if_it_fails(self):
        self.given(setup="echo no network; exit 3")
        result = self.group("a", "b", "c")
        self.assert_group_stopped(result, 2, "", "a, b, c")
        self.assertIn("a:     no network\n", result.stdout)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.trees(), ["repo.tdn.a"])
        self.assertEqual(self.branches(), ["main", BRANCH])

    def test_the_agent_is_told_if_it_fails_later(self):
        setup = "test ! -f broken"
        self.given("ab", setup=setup)
        result = self.group("a", "b", steps={"a": [
            f"touch broken; git add broken; {work_on('a')}", "git rm -q broken; git commit -qm 'fix: repair'",
        ]})
        self.assert_delivered(result, "a", "b")
        self.assertIn(f"Check failed: {setup}\nexit 1", self.calls_of("a")[1]["prompt"])
        self.assertIn(f"Bash({setup})", self.calls_of("a")[0]["args"][-1])

    def test_it_must_not_change_tracked_files(self):
        self.given("ab", setup="echo x >> README")
        result = self.group("a", "b")
        self.assert_group_stopped(result, 2, "", "a, b")
        self.assertIn("the checks change tracked files", result.stdout)


class AddingTest(GroupTestCase):
    """The checks count only for the tree that is added."""

    def a_waits_for_the_checks_of_b(self, check):
        """The first task is added while the checks of the second one run on its work."""
        slow = f"test -f b.txt || exit 1; {self.touch('checking')}; {self.until_added('a')}; {check}"
        self.given("ab", done_when={"b": slow})
        return {"a": [f"{self.until_file('checking')}; {work_on('a')}"]}

    def test_the_second_task_is_checked_again(self):
        seen = shlex.quote(str(self.temp / "seen"))
        steps = self.a_waits_for_the_checks_of_b(f"ls a.txt >> {seen} 2> /dev/null; true")
        result = self.group("a", "b", "--jobs", "2", steps=steps)
        self.assert_delivered(result, "a", "b")
        # The last lines are from the task after the merge, and from the acceptance.
        self.assertEqual((self.temp / "seen").read_text(), "a.txt\na.txt\n")
        self.assertEqual(len(self.calls_of("b")), 1)
        verified = self.git("rev-list", "-1", "--grep", "chore: close task b", "main")
        merged = self.git("rev-parse", f"{verified}^")
        self.assertIn(f"- Verified commit: {merged}\n", self.read(".tildone/receipts/b.md"))
        self.assertEqual(self.git("ls-tree", "--name-only", merged, "a.txt"), "a.txt")

    def test_checks_that_fail_after_the_merge_go_to_the_agent(self):
        steps = self.a_waits_for_the_checks_of_b("test ! -f a.txt || test -f both.txt")
        steps["b"] = [work_on("b"), "echo x > both.txt; git add both.txt; git commit -qm 'fix: both'"]
        self.assert_delivered(self.group("a", "b", "--jobs", "2", steps=steps), "a", "b")
        self.assertIn("Check failed: ", self.calls_of("b")[1]["prompt"])

    def shared(self, name):
        return f"echo {name} > shared.txt; git add shared.txt; {work_on(name)}"

    RESOLVE = (
        "grep -q '<<<<<<<' shared.txt || exit 97; printf 'a\\nb\\n' > shared.txt; "
        "git add shared.txt && git commit -qm 'chore: merge'"
    )

    def test_a_conflict_goes_to_the_agent(self):
        self.given("ab")
        result = self.group("a", "b", "--jobs", "2", steps={
            "a": [f"{self.until_file('b-began')}; {self.shared('a')}"],
            "b": [f"{self.touch('b-began')}; {self.until_added('a')}; {self.shared('b')}", self.RESOLVE],
        })
        self.assert_delivered(result, "a", "b")
        self.assertEqual(self.read("shared.txt"), "a\nb\n")
        prompt = self.calls_of("b")[1]["prompt"]
        for text in (BRANCH, "conflict", "shared.txt"):
            self.assertIn(text, prompt)
        self.assertNotIn("Check failed", prompt)

    def test_a_conflict_that_the_agent_does_not_resolve_stays_in_its_working_tree(self):
        self.given("ab")
        steps = {
            "a": [f"{self.until_file('b-began')}; {self.shared('a')}"],
            "b": [f"{self.touch('b-began')}; {self.until_added('a')}; {self.shared('b')}", "true"],
        }
        result = self.group("a", "b", "--jobs", "2", "--attempts", "2", steps=steps)
        self.assert_group_stopped(result, 1, "a", "b")
        self.assertIn("AA shared.txt", self.in_tree(self.tree("b"), "status", "--porcelain"))
        self.assertNotIn("<<<<", self.git("show", f"{BRANCH}:shared.txt"))
        result = self.resume(steps={"b": [self.RESOLVE]})
        self.assert_delivered(result, "a", "b")
        self.assertEqual(self.read("shared.txt"), "a\nb\n")

    def test_no_commit_is_lost_when_tasks_commit_at_the_same_time(self):
        self.given()
        many = "for i in 1 2 3 4 5 6 7 8 9 10 11 12; do git commit -q --allow-empty -m \"{0} $i\" || exit 97; done"
        ready = " && ".join(f"test -e {self.temp}/ready-{name}" for name in "abc")
        result = self.group("a", "b", "c", "--jobs", "3", steps={
            name: [f"{self.touch(f'ready-{name}')}; {self.until(ready)}; {many.format(name)}; {work_on(name)}"]
            for name in "abc"
        })
        self.assert_delivered(result, "a", "b", "c")
        subjects = self.git("log", "--format=%s", "main").splitlines()
        for name in "abc":
            self.assertEqual(sorted(subject for subject in subjects if subject.startswith(f"{name} ")),
                             sorted(f"{name} {number}" for number in range(1, 13)))

    def test_a_group_branch_that_is_checked_out_is_not_moved(self):
        self.given("ab")
        look = self.temp / "look"
        result = self.group("a", "b", steps={
            "a": [f"git worktree list | grep -F '[{BRANCH}]' && exit 97; "
                  f"git worktree add -q {shlex.quote(str(look))} {BRANCH}; {work_on('a')}"],
        })
        self.assert_group_stopped(result, 1, "", "a, b")
        self.assertIn(str(look), result.stdout)
        self.assertEqual(self.git("rev-parse", BRANCH), self.base)
        self.git("worktree", "remove", str(look))
        self.assert_delivered(self.resume(), "a", "b")
        self.assertEqual(len(self.calls_of("a")), 1)


class SeparationTest(GroupTestCase):
    def test_each_task_has_its_own_state_and_lock(self):
        self.given("ab")
        listing = f"ls .git/worktrees/repo.tdn.*/tildone > {shlex.quote(str(self.temp / 'seen'))}"
        result = self.group("a", "b", "--jobs", "2", steps={
            "a": [f"{self.until_file('b-began')}; cd {self.repo}; {listing}; cd {self.tree('a')}; {work_on('a')}"],
            "b": [f"{self.touch('b-began')}; {self.until_added('a')}; {work_on('b')}"],
        })
        self.assert_delivered(result, "a", "b")
        self.assertEqual((self.temp / "seen").read_text().split(), [
            ".git/worktrees/repo.tdn.a/tildone:", "a.json", "lock",
            ".git/worktrees/repo.tdn.b/tildone:", "b.json", "lock",
        ])
        self.assertFalse((self.repo / ".git/worktrees").exists())


class FailureTest(GroupTestCase):
    """The first task that is not finished stops the group."""

    def note_the_task(self, name):
        """The process of the task is the parent of its agent."""
        path = shlex.quote(str(self.temp / f"task-{name}"))
        return f"ps -o ppid= -p $PPID > {path}.new; mv {path}.new {path}"

    def until_ended(self, name):
        path = shlex.quote(str(self.temp / f"task-{name}"))
        return f"{self.until_file(f'task-{name}')}; {self.until(f'! kill -0 $(cat {path}) 2> /dev/null')}"

    def test_the_tasks_that_run_are_finished_and_no_other_is_started(self):
        self.given()
        result = self.group("a", "b", "c", "--jobs", "2", "--attempts", "1", steps={
            "a": [self.note_the_task("a")],
            "b": [f"{self.until_ended('a')}; {work_on('b')}"],
        })
        self.assert_group_stopped(result, 1, "b", "a, c")
        self.assertIn(f"a: {self.tree('a')}\n", result.stdout)
        self.assertIn("There is no new commit on the branch.", result.stdout)
        self.assertEqual(self.calls_of("c"), [])
        self.assertEqual(self.trees(), ["repo.tdn.a"])
        self.assertEqual(self.branches(), ["main", BRANCH, "tdn/a"])
        self.assertEqual(self.on_branch(BRANCH, "b"), "done")
        self.assertEqual(self.on_branch("main", "b"), "open")
        self.assertEqual(self.on_branch("tdn/a", "a"), "active")

    def test_a_task_that_cannot_start_and_then_one_that_fails(self):
        path = shlex.quote(str(self.temp / "task-a"))
        self.given(done_when={"a": f"echo $PPID > {path}.new; mv {path}.new {path}; echo x >> README"})
        result = self.group("a", "b", "c", "--jobs", "2", steps={"b": [f"{self.until_ended('a')}; exit 5"]})
        self.assert_group_stopped(result, 2, "", "a, b, c")
        self.assertIn("the agent failed (exit 5)", result.stdout)

    def test_a_task_that_fails_and_then_one_that_cannot_start(self):
        self.given(done_when={"b": f"{self.until_ended('a')}; echo x >> README"})
        result = self.group("a", "b", "c", "--jobs", "2", "--attempts", "1", steps={"a": [self.note_the_task("a")]})
        self.assert_group_stopped(result, 1, "", "a, b, c")
        self.assertIn("the checks change tracked files", result.stdout)
        self.assertEqual(self.calls_of("b"), [])


if __name__ == "__main__":
    unittest.main()
