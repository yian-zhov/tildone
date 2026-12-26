"""`tdn group`: what must hold before the first task, the order, and what the target gets in the end."""
import json
import unittest

from tests.groups import BRANCH, GroupTestCase
from tests.support import work_on


class BeforeTheFirstTaskTest(GroupTestCase):
    """The whole group is judged before anything is created."""

    def assert_nothing_begins(self, message, *args):
        result = self.assert_unchanged(lambda: self.group(*(args or "abc")), 2, message)
        self.assertEqual(self.ran(), [])
        return result

    def test_groups_are_off_until_the_configuration_turns_them_on(self):
        for user, project in ((None, {}), ({"groups": True}, {"groups": False})):
            with self.subTest(user=user, project=project):
                self.given()
                self.configure(user, project)
                self.git("commit", "-qam", "chore: configure")
                result = self.assert_nothing_begins('"groups": true')
                for path in (self.user_file, ".tildone/config.json"):
                    self.assertIn(str(path), result.stderr)

    def test_the_user_file_can_turn_them_on(self):
        self.given("ab")
        self.configure({"groups": True}, {})
        self.git("commit", "-qam", "chore: configure")
        self.assert_delivered(self.group("a", "b"), "a", "b")

    def test_a_group_needs_two_cards(self):
        self.given()
        self.assert_nothing_begins("two or more", "a")

    def test_the_conditions_for_a_list_hold(self):
        self.given(deps={"c": "b"})
        for message, args in {
            "'csv' is not the id of a card": ("a", "csv"),
            "drop --check": ("a", "b", "--check", "true"),
            "b is given twice": ("a", "b", "b"),
            "c: depends on b, which is open": ("a", "c"),
        }.items():
            with self.subTest(message):
                self.assert_nothing_begins(message, *args)
        self.given(deps={"a": "c", "c": "b", "b": "a"})
        self.assert_nothing_begins("wait for each other: a -> c -> b -> a")

    def test_every_file_must_be_committed(self):
        self.given()
        for name in ("notes.txt", ".tildone/tasks/d.md", ".tildone/config.json"):
            with self.subTest(name):
                self.write(name, '{"groups": true, "attempts": 2}')
                self.assert_nothing_begins(name)
                self.git("clean", "-qfd")
                self.git("checkout", "-q", ".")

    def test_private_cards_are_refused(self):
        self.configure({"groups": True})
        self.make_private()
        for name in "abc":
            self.card(name)
        self.assert_nothing_begins(".tildone/")

    def test_a_name_that_is_needed_must_be_free(self):
        self.given()
        with self.subTest("branch"):
            self.git("branch", BRANCH)
            self.assert_nothing_begins(f"{BRANCH} already exists")
            self.git("branch", "-D", BRANCH)
        for path in (self.tree("b"), self.acceptance):
            with self.subTest(path.name):
                path.mkdir()
                self.assert_nothing_begins(f"{path} already exists")
                path.rmdir()

    def test_the_number_of_tasks_must_be_positive(self):
        self.given()
        self.assert_nothing_begins("0 is not a positive number", "a", "b", "--jobs", "0")


class OrderTest(GroupTestCase):
    def test_the_plan_is_shown_first(self):
        self.given(deps={"a": "c"}, setup="true ready")
        result = self.group("a", "--jobs", "2", "b", "c", "--attempts", "1", steps={"b": ["true"], "c": ["true"]})
        self.assert_exit(result, 1)
        plan = result.stdout.split("Checks before any work")[0]
        for text in ("b, c, a", "main", "true ready", "at the same time: 2"):
            self.assertIn(text, plan)

    def test_one_task_at_a_time_by_default(self):
        self.given()
        alone = f"mkdir {self.temp}/alone || exit 97; sleep 0.2; {{}}; rmdir {self.temp}/alone"
        result = self.group("c", "b", "a", steps={name: [alone.format(work_on(name))] for name in "abc"})
        self.assert_exit(result, 0)
        prefix = "chore: close task "
        self.assertEqual([line for line in self.git("log", "--reverse", "--format=%s").splitlines()
                          if line.startswith(prefix)], [prefix + name for name in "cba"])

    def test_as_many_as_the_user_allows(self):
        self.given()
        both = f"{self.touch('in-a')}; {self.until_file('in-b')}; {work_on('a')}"
        result = self.group("a", "b", "c", "--jobs", "2", steps={
            "a": [both],
            "b": [f"{self.touch('in-b')}; {self.until_file('in-a')}; {work_on('b')}"],
            # The third one starts when one of the others has made place, with its work.
            "c": [f"test -f a.txt || test -f b.txt || exit 97; {work_on('c')}"],
        })
        self.assert_delivered(result, "a", "b", "c")

    def test_a_task_starts_on_the_work_that_it_depends_on(self):
        self.given(deps={"a": "c"})
        result = self.group("a", "b", "c", "--jobs", "3", steps={"a": [f"test -f c.txt || exit 97; {work_on('a')}"]})
        self.assert_delivered(result, "a", "b", "c")
        self.assertEqual(len(self.calls()), 3)


class DeliveryTest(GroupTestCase):
    def test_the_target_gets_everything_at_once(self):
        self.given()
        see = f"git rev-parse main >> {self.temp}/seen; git branch --show-current >> {self.temp}/seen"
        self.hook("post-commit", see)
        self.git("config", "branch.autoSetupMerge", "always")
        no_upstream = f"git config --get-regexp '^branch[.]tdn' && exit 97; {work_on('b')}"
        result = self.group("a", "b", "c", steps={"b": [no_upstream]})
        text = self.assert_delivered(result, "a", "b", "c")
        self.assertIn(f"{self.base}\n", (self.temp / "seen").read_text())
        for line in (self.temp / "seen").read_text().splitlines():
            self.assertIn(line, (self.base, "tdn/a", "tdn/b", "tdn/c", BRANCH))
        # The target moved once.
        self.assertEqual(self.git("rev-parse", "main@{1}"), self.base)
        accepted = self.git("rev-parse", "main^")
        for line in (
            "- Target branch: main", f"- Base commit: {self.base}", f"- Verified commit: {accepted}",
            "    test -f a.txt", "    test -f b.txt", "    test -f c.txt", "- a.txt", "- b.txt", "- c.txt",
        ):
            self.assertIn(f"{line}\n", text)
        for name in "abc":
            self.assertIn(f"- {name}: Add out\n", text)
        self.assertRegex(text, r"- exit 0 \(\d+\.\d s\)")
        self.assertNotIn(".tildone", text)
        self.assertIn(".tildone/receipts/group.a.md", result.stdout)

    def test_each_line_of_a_task_starts_with_its_id(self):
        self.given(done_when={"b": "python3 -c 'print((\"x\" * 30000 + chr(10)) * 3)'; test -f b.txt"})
        result = self.group("a", "b", "c", "--jobs", "3", "--attempts", "1", steps={"b": ["true"]})
        self.assert_exit(result, 1)
        lines = result.stdout.splitlines()
        self.assertEqual([line[:3] for line in lines if "x" * 30000 in line], ["b: "] * 3)
        for text in ("Checks before any work", "Round 1 of 1"):
            for name in "abc":
                self.assertTrue(any(line.startswith(f"{name}: ") and text in line for line in lines), (name, text))

    def test_the_agent_works_in_the_working_tree_of_its_task(self):
        self.given("ab")
        place = f"pwd > {self.temp}/place; {work_on('a')}"
        self.assert_delivered(self.group("a", "b", steps={"a": [place]}), "a", "b")
        self.assertEqual((self.temp / "place").read_text().strip(), str(self.tree("a")))

    def test_a_repository_that_holds_a_module_named_tildone(self):
        self.given("ab")
        self.write("tildone/__init__.py", "raise SystemExit('the wrong module')\n")
        self.git("add", ".")
        self.git("commit", "-qm", "chore: add a module")
        self.base = self.git("rev-parse", "main")
        # `python -m tildone` would find that module. An installed tdn does not, and neither must what it starts.
        command = self.command("a", "b", steps={}, verb="group")
        entry = "import sys; sys.path[:] = filter(None, sys.path); from tildone.cli import main; sys.exit(main())"
        self.command = lambda *args, **options: [command[0], "-c", entry, *command[3:]]
        self.assert_delivered(self.group("a", "b"), "a", "b")


class ConfigurationTest(GroupTestCase):
    """The two keys that groups add."""

    def test_a_bad_value_is_named(self):
        for user, project, message in (
            (None, {"groups": "yes"}, "groups: must be true or false"),
            (None, {"setup": ["true"]}, "setup: must be a shell command"),
            (None, {"setup": ""}, "setup: "),
            (None, {"setup": "a\nb"}, "setup: "),
            ({"setup": "true"}, {}, "setup: only a project file"),
        ):
            with self.subTest(message=message, project=project):
                self.configure(user, project)
                self.assert_refused(self.tdn("Add out", "--check", "true"), message)

    def test_a_single_task_never_runs_setup(self):
        self.given("a", setup=self.log())
        self.assert_exit(self.tdn("a", steps={"home": [work_on("a")]}), 0)
        self.assertEqual(self.ran(), [])
        self.assertNotIn(self.log(), self.read(".tildone/receipts/a.md"))


if __name__ == "__main__":
    unittest.main()
