import os
import shlex
import shutil
import signal
import time
import unittest

from tests.groups import BRANCH, GroupTestCase
from tests.support import work_on


class RunningGroupTestCase(GroupTestCase):
    def note(self, name):
        path = shlex.quote(str(self.temp / name))
        return f"echo $$ > {path}.new; mv {path}.new {path}"

    def waiting(self, name):
        return f"{self.note(name)}; exec sleep 60"

    def two_agents(self, **options):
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
        # External: a shell without job control starts a background command with SIGINT ignored.
        self.assert_stops(self.two_agents(ignored=(signal.SIGINT,)), signal.SIGTERM)

    def test_an_ignored_signal_stays_ignored(self):
        process = self.two_agents(ignored=(signal.SIGHUP,))
        process.send_signal(signal.SIGHUP)
        self.assertTrue(self.is_running("agent-a"))
        self.assert_stops(process, signal.SIGINT)

    def test_ctrl_c_while_the_signal_that_stops_a_task_is_ignored(self):
        self.assert_stops(self.two_agents(ignored=(signal.SIGTERM,)), signal.SIGINT)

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
        self.assert_delivered(self.resume(), "a", "b")
        self.assertEqual(len(self.calls()), 2)

    def test_a_second_ctrl_c_does_not_wait_for_the_tasks(self):
        self.given("ab")
        note_the_task = f"ps -o ppid= -p $PPID > {self.temp}/task"
        process = self.started("a", "b", steps={"a": [f"{note_the_task}; {self.waiting('agent-a')}"]})
        self.wait_for_files("agent-a")
        task = int((self.temp / "task").read_text())
        os.kill(task, signal.SIGSTOP)
        self.addCleanup(self.go_on, task)
        process.send_signal(signal.SIGINT)
        self.wait_for(lambda: "Stopping the tasks" in (self.temp / "output").read_text(), "tdn to stop the tasks")
        self.assertIsNone(process.poll())
        process.send_signal(signal.SIGINT)
        self.assertEqual(process.wait(timeout=30), 130)
        self.assert_unchanged(self.resume, 2, "still working in this directory")
        self.go_on(task)
        self.wait_until_free()
        self.assert_nothing_runs("agent-a")

    def test_a_second_ctrl_c_does_not_keep_a_task_from_restoring_its_card(self):
        self.given("ab")
        slow = shlex.quote(str(self.temp / "slow"))
        git = self.bin / "git"
        git.write_text(
            f"#!/bin/sh\nif rm {slow} 2> /dev/null; then {self.touch('restoring')}; {self.until_file('go')}; fi\n"
            f"exec {shlex.quote(shutil.which('git'))} \"$@\"\n"
        )
        git.chmod(0o755)
        process = self.started("a", "b", steps={
            "a": [f"echo broken > .tildone/tasks/a.md; touch {slow}; {self.waiting('agent-a')}"],
        })
        self.wait_for_files("agent-a")
        process.send_signal(signal.SIGINT)
        self.wait_for_files("restoring")
        process.send_signal(signal.SIGINT)
        self.assertEqual(process.wait(timeout=30), 130)
        (self.temp / "go").touch()
        self.wait_until_free()
        self.assertIn("status: active\n", (self.tree("a") / ".tildone/tasks/a.md").read_text())

    def go_on(self, pid):
        try:
            os.kill(pid, signal.SIGCONT)
        except ProcessLookupError:
            pass


class HalfDoneTest(RunningGroupTestCase):
    def interrupt_at(self, *args):
        process = self.started(*args)
        self.wait_for_files("reached")
        os.killpg(process.pid, signal.SIGINT)
        time.sleep(0.5)  # External: after a KeyboardInterrupt, subprocess.run waits 0.25 s before it kills the command.
        (self.temp / "go").touch()
        return self.ended(process)

    def waits_at(self, condition):
        return f"{condition} || exit 0; {self.touch('reached')}; {self.until_file('go')}"

    def test_a_new_working_tree(self):
        # External: Git runs a smudge filter while it fills a new working tree.
        self.write(".gitattributes", "slow.txt filter=slow\n")
        self.write("slow.txt", "slow\n")
        self.git("add", ".")
        self.given("ab")
        wait = f"{self.touch('reached')}; {self.until_file('go')}"
        self.git("config", "filter.slow.smudge", f"if test -d {self.tree('b')}; then {wait}; fi; cat")
        result = self.interrupt_at("a", "b")
        self.assert_group_stopped(result, 130, "a", "b")
        self.assertNotIn("locked", self.git("worktree", "list", "--porcelain"))
        self.assertEqual(self.in_tree(self.tree("b"), "status", "--porcelain"), "")
        self.assert_delivered(self.resume(), "a", "b")

    def test_the_removal_of_a_working_tree(self):
        self.given("ab")
        git = self.bin / "git"
        git.write_text(
            f'#!/bin/sh\ncase "$*" in *"worktree remove"*) {self.touch("reached")}; {self.until_file("go")};; esac\n'
            f'exec {shlex.quote(shutil.which("git"))} "$@"\n'
        )
        git.chmod(0o755)
        self.assert_group_stopped(self.interrupt_at("a", "b"), 130, "a", "b")
        self.assertEqual(self.trees(), [])
        git.unlink()
        self.assert_delivered(self.resume(), "a", "b")

    def test_the_delivery(self):
        self.given("ab")
        self.hook("reference-transaction", self.waits_at('test "$1" = prepared && grep -q " refs/heads/main$"'))
        result = self.interrupt_at("a", "b")
        self.assert_exit(result, 130)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.on_branch("main", "b"), "done")
        self.assertEqual(self.read("b.txt"), "b\n")
        self.assert_delivered(self.resume(), "a", "b")


class KilledGroupTest(RunningGroupTestCase):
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
        self.assert_unchanged(self.resume, 2, "the group stopped at a")
        self.touch_file("go")
        self.wait_for_files("ended")

    def touch_file(self, name):
        (self.temp / name).touch()

    def states_in(self, name):
        folder = self.repo / f".git/worktrees/repo.tdn.{name}/tildone"
        return sorted(path.name for path in folder.glob("*.json"))


if __name__ == "__main__":
    unittest.main()
