"""What tdn stops, it stops with the commands that run in sessions of their own."""
import contextlib
import io
import os
import shlex
import shutil
import signal
import sys
import unittest
from unittest import mock

from tests.support import CHECK, WORK
from tests.test_group_signals import RunningGroupTestCase
from tildone import process

# Claude Code starts each command in this way.
APART = "import subprocess, sys; subprocess.run(['sh', '-c', sys.argv[1]], start_new_session=True)"


class StopTestCase(RunningGroupTestCase):
    def apart(self, name):
        """A command that notes its process and waits, in a session of its own."""
        self.addCleanup(self.kill, name)
        return f"{shlex.quote(sys.executable)} -ISc {shlex.quote(APART)} {shlex.quote(self.waiting(name))}"

    def kill(self, name):
        with contextlib.suppress(FileNotFoundError, ProcessLookupError):
            os.kill(int((self.temp / name).read_text()), signal.SIGKILL)

    def replace_ps(self, script):
        ps = self.bin / "ps"
        ps.write_text(f"#!/bin/sh\n{script}\n")
        ps.chmod(0o755)

    def assert_stopped_with(self, *names):
        for name in names:
            self.assert_dies(self.temp / name)


class ProcessTest(StopTestCase):
    def test_a_time_limit(self):
        result = process.run(f"{self.apart('background')} & {self.apart('foreground')}", 5)
        self.assertEqual(result.outcome, "timed out after 5s")
        self.assert_stopped_with("background", "foreground")

    def test_a_time_limit_when_the_processes_cannot_be_listed(self):
        command = f"sh -c {shlex.quote(self.waiting('known'))} & sleep 60"
        for script in (None, "exit 1", "echo nonsense", f"exec {shlex.quote(shutil.which('sleep'))} 60"):
            with self.subTest(script):
                if script:
                    self.replace_ps(script)
                self.assert_incomplete(command, "because `ps` failed: ", path=str(self.bin))
                self.assert_stopped_with("known")
                (self.temp / "known").unlink()

    def test_a_time_limit_when_new_processes_keep_starting(self):
        # Each list has one more child. No process has such a high number.
        listed, child = (shlex.quote(str(self.temp / name)) for name in ("listed", "child"))
        self.replace_ps(f"""
echo >> {listed}
number=$((2000000000 + $(wc -l < {listed})))
echo $number $(cat {child}) $number
""")
        self.assert_incomplete(
            self.waiting("child"), "because new ones kept starting\n", path=f"{self.bin}:{os.environ['PATH']}"
        )

    def assert_incomplete(self, command, why, path):
        env, said = dict(os.environ), io.StringIO()
        with mock.patch.dict(os.environ, PATH=path), mock.patch.object(process, "LISTING_LIMIT", 1), \
                contextlib.redirect_stderr(said):
            result = process.run(command, 3, env=env)
        self.assertEqual(result.outcome, "timed out after 3s")
        self.assertIn(f"tdn: some commands may still be running, {why}", said.getvalue())


class RunTest(StopTestCase):
    def agent_does(self, step):
        return self.started("Add out", "--check", CHECK, verb="run", steps={"home": [step]})

    def working(self):
        tdn = self.agent_does(f"{self.apart('background')} & {self.apart('foreground')}")
        self.wait_for_files("background", "foreground")
        return tdn

    def assert_interrupted(self, tdn):
        result = self.ended(tdn)
        self.assert_exit(result, 130)
        self.assertIn("Interrupted. The work is on branch tdn/add-out", result.stdout)
        return result

    def assert_stops(self, number):
        tdn = self.working()
        tdn.send_signal(number)
        self.assert_interrupted(tdn)
        self.assert_stopped_with("background", "foreground")

    def test_ctrl_c(self):
        self.assert_stops(signal.SIGINT)

    def test_a_request_to_end(self):
        self.assert_stops(signal.SIGTERM)

    def test_a_closed_terminal(self):
        self.assert_stops(signal.SIGHUP)

    def test_more_signals_while_the_processes_are_listed(self):
        self.replace_ps(f"{self.touch('listing')}; sleep 1; exec {shlex.quote(shutil.which('ps'))} \"$@\"")
        tdn = self.working()
        os.killpg(tdn.pid, signal.SIGINT)
        self.wait_for_files("listing")
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            os.killpg(tdn.pid, number)
        self.assertNotIn("may still be running", self.assert_interrupted(tdn).stdout)
        self.assert_stopped_with("background", "foreground")

    def test_ctrl_c_when_the_processes_cannot_be_listed(self):
        self.replace_ps("exit 1")
        tdn = self.agent_does(f"{self.note('agent')}; {self.apart('command')}")
        self.wait_for_files("agent", "command")
        tdn.send_signal(signal.SIGINT)
        said = self.assert_interrupted(tdn).stdout
        self.assertIn("tdn: some commands may still be running, because `ps` failed: ", said)
        self.assert_stopped_with("agent")

    def test_a_group(self):
        self.given("ab")
        steps = {name: [self.apart(f"command-{name}")] for name in "ab"}
        tdn = self.started("a", "b", "--jobs", "2", steps=steps)
        self.wait_for_files("command-a", "command-b")
        tdn.send_signal(signal.SIGINT)
        self.assert_group_stopped(self.ended(tdn), 130, "", "a, b")
        self.assert_stopped_with("command-a", "command-b")

    def test_what_an_agent_leaves_behind_at_its_end_goes_on(self):
        server = self.apart("server")
        result = self.ended(self.agent_does(f"{server} > /dev/null & {self.until_file('server')}; {WORK}"))
        self.assert_done(result)
        self.assertTrue(self.is_running("server"), "tdn stopped a command after its agent had ended")


if __name__ == "__main__":
    unittest.main()
