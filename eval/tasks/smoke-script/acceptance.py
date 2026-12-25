import os
import pathlib
import signal
import subprocess
import tempfile
import time
import unittest

PID = pathlib.Path("run/pid")


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_until(condition, seconds):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.05)
    return condition()


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.assertTrue(pathlib.Path("scripts/smoke.sh").is_file())
        PID.unlink(missing_ok=True)

    def run_script(self, **environ):
        # A file, not a pipe: a service that is left running would keep a pipe open.
        with tempfile.TemporaryFile("w+") as errors:
            script = subprocess.Popen(
                ["sh", "scripts/smoke.sh"], env={**os.environ, **environ},
                stdout=subprocess.DEVNULL, stderr=errors, start_new_session=True,
            )
            try:
                code = script.wait(60)
            except subprocess.TimeoutExpired:
                os.killpg(script.pid, signal.SIGKILL)
                self.fail("the script did not end within 60 seconds")
            finally:
                left = self.left_running()
            errors.seek(0)
            self.assertFalse(left, "the service is still running")
            return code, errors.read()

    def left_running(self):
        """Is the service still there? If so, stop it."""
        if not wait_until(PID.exists, 5):
            return False  # it was stopped before it could write its id
        pid = int(PID.read_text())
        if wait_until(lambda: not alive(pid), 5):
            return False
        os.kill(pid, signal.SIGKILL)
        return True

    def test_twice_in_a_row(self):
        for _ in range(2):
            self.assertEqual(self.run_script()[0], 0)

    def test_the_exit_code_of_the_smoke_test(self):
        self.assertEqual(self.run_script(SERVICE_ANSWER="wrong")[0], 4)

    def test_a_service_that_is_never_ready(self):
        code, errors = self.run_script(SERVICE_DELAY="200", READY_SECONDS="1")
        self.assertEqual(code, 1)
        self.assertTrue(errors.strip())


if __name__ == "__main__":
    unittest.main()
