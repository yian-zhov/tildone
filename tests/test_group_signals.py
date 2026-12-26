"""A group that is interrupted, or whose own process is killed, while its tasks run."""
import os
import shlex
import signal
import unittest

from tests.groups import BRANCH, GroupTestCase
from tests.support import work_on


class RunningGroupTestCase(GroupTestCase):
    def note(self, name):
        """Note the process that this shell becomes, for assert_dies."""
        path = shlex.quote(str(self.temp / name))
        return f"echo $$ > {path}.new; mv {path}.new {path}"

    def waiting(self, name):
        """A command that never ends by itself."""
        return f"{self.note(name)}; exec sleep 60"

    def two_agents(self, **options):
        """A group whose first two agents have begun and do not end."""
        self.given()
        process = self.started("a", "b", "c", "--jobs", "2", steps={
            name: [self.waiting(f"agent-{name}")] for name in "ab"
        }, **options)
        self.wait_for_files("agent-a", "agent-b")
        return process

    def wait_for_files(self, *names):
        for name in names:
            self.wait_for((self.temp / name).exists, name)

    def assert_nothing_runs(self, *names):
        for name in names:
            self.assert_dies(self.temp / name)
        self.assertTrue(self.unlocked())


class InterruptTest(RunningGroupTestCase):
    """Every running task is stopped as in a run, and the group can be resumed."""

    def assert_stops(self, process, *numbers, whole_group=False):
        for number in numbers:
            os.killpg(process.pid, number) if whole_group else process.send_signal(number)
        result = self.ended(process)
        self.assert_group_stopped(result, 130, "", "a, b, c")
        self.assert_nothing_runs("agent-a", "agent-b")
        for name in "ab":
            self.assertEqual(self.in_tree(self.tree(name), "branch", "--show-current"), f"tdn/{name}")
            self.assertIn(f"{name}: Interrupted. The work is on branch tdn/{name}", result.stdout)
            self.assertIn(f"{name}: {self.tree(name)}\n", result.stdout)
        self.assertEqual(self.calls_of("c"), [])
        self.assertNotIn("Traceback", result.stdout)
        self.assert_delivered(self.resume("--jobs", "3", steps={name: [work_on(name)] for name in "abc"}), *"abc")

    def test_ctrl_c(self):
        self.assert_stops(self.two_agents(), signal.SIGINT, whole_group=True)

    def test_a_closed_terminal(self):
        self.assert_stops(self.two_agents(), signal.SIGHUP)

    def test_a_request_to_end_while_ctrl_c_is_ignored(self):
        # A shell without job control starts a background command this way.
        self.assert_stops(self.two_agents(ignored=(signal.SIGINT,)), signal.SIGTERM)

    def test_an_ignored_signal_stays_ignored(self):
        process = self.two_agents(ignored=(signal.SIGHUP,))
        process.send_signal(signal.SIGHUP)
        self.assertTrue(self.is_running("agent-a"))
        self.assert_stops(process, signal.SIGINT)

    def test_a_terminal_that_sends_more_than_one_signal(self):
        self.assert_stops(self.two_agents(), *[signal.SIGHUP, signal.SIGTERM] * 10)

    def test_during_the_checks_before_the_work(self):
        self.given(done_when={"a": self.waiting("check")})
        process = self.started("a", "b", "c")
        self.wait_for_files("check")
        process.send_signal(signal.SIGTERM)
        self.assert_group_stopped(self.ended(process), 130, "", "a, b, c")
        self.assert_nothing_runs("check")
        self.assertEqual(self.branches(), ["main", BRANCH])
        self.assertEqual(self.calls(), [])

    def test_during_the_acceptance(self):
        go = self.temp / "go"
        slow = f"case $PWD in *tdn-group*) test -e {go} || {{ {self.waiting('check')}; }};; esac"
        self.given("ab", done_when={"a": f"echo x >> log.txt; {slow}; test -f a.txt"})
        process = self.started("a", "b")
        self.wait_for_files("check")
        process.send_signal(signal.SIGINT)
        self.assert_group_stopped(self.ended(process), 130, "a, b", "")
        self.assert_nothing_runs("check")
        go.touch()
        # The file that the interrupted check left does not stop the next acceptance.
        self.assert_delivered(self.resume(), "a", "b")
        self.assertEqual(len(self.calls()), 2)


class KilledGroupTest(RunningGroupTestCase):
    """Only tdn itself is gone. The tasks go on to their end, and nothing else begins."""

    def test_resume_waits_for_the_tasks_and_then_adds_them(self):
        self.given()
        process = self.started("a", "b", "c", "--jobs", "2", steps={
            name: [f"{self.touch(f'began-{name}')}; {self.until_file('go')}; {work_on(name)}"] for name in "ab"
        })
        self.wait_for_files("began-a", "began-b")
        process.kill()
        self.assertEqual(process.wait(timeout=30), -9)
        self.assert_unchanged(self.resume, 2, "still working in this directory")
        self.touch_file("go")
        self.wait_until_free()
        for name in "ab":
            self.assertEqual(self.on_branch(f"tdn/{name}", name), "done")
            self.assertEqual(self.states_in(name), [f"{name}.json"])
        self.assertEqual(self.git("rev-parse", BRANCH), self.base)
        self.assertEqual(self.trees(), ["repo.tdn.a", "repo.tdn.b"])
        self.assert_delivered(self.resume(), "a", "b", "c")
        self.assertEqual([len(self.calls_of(name)) for name in "abc"], [1, 1, 1])

    def test_a_failure_goes_back_to_the_agent_although_nobody_reads_the_output(self):
        self.given("ab")
        process = self.started("a", "b", steps={
            "a": [f"{self.touch('began')}; {self.until_file('go')}", work_on("a")],
        })
        self.wait_for_files("began")
        process.kill()
        process.wait(timeout=30)
        self.touch_file("go")
        self.wait_until_free()
        self.assertEqual(len(self.calls_of("a")), 2)
        self.assertEqual(self.on_branch("tdn/a", "a"), "done")
        self.assertEqual(self.calls_of("b"), [])

    def test_an_agent_that_outlives_its_task_keeps_the_working_tree(self):
        self.given("ab")
        kill_task = "kill -9 $(ps -o ppid= -p $PPID)"
        result = self.group("a", "b", steps={"a": [f"{kill_task}; {self.until_file('go')}; {self.touch('ended')}"]})
        self.assert_group_stopped(result, 1, "", "a, b")
        self.assert_unchanged(self.resume, 2, "the first task that was not finished is a")
        self.touch_file("go")
        self.wait_for_files("ended")

    def touch_file(self, name):
        (self.temp / name).touch()

    def states_in(self, name):
        folder = self.repo / f".git/worktrees/repo.tdn.{name}/tildone"
        return sorted(path.name for path in folder.glob("*.json"))


if __name__ == "__main__":
    unittest.main()
