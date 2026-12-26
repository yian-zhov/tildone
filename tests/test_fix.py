"""`tdn fix`: the bug is shown first, then fixed, and what showed it stays as it was."""
import json
import shlex
import signal
import subprocess
import unittest

from tests.support import CARD, KILL_TDN, RunTestCase

ID = "value-is-wrong"
CHECK = "sh run-tests.sh"
RUN_TESTS = 'for name in tests/*.sh; do sh "$name" || exit 1; done\n'
BUG_TEST = 'test "$(cat value)" = 5 || { echo "value is $(cat value), not 5"; exit 1; }\n'
TEXT = "value is 4"
COMMIT = "git add -A; git commit -qm"
REPRODUCE = f"printf '%s' {shlex.quote(BUG_TEST)} > tests/bug.sh; {COMMIT} 'test: show the bug'"
FIX = f"echo 5 > value; {COMMIT} 'fix: correct the value'"
QUESTION = "Do all of these failures show the bug? [y/N]"


class FixTestCase(RunTestCase):
    def setUp(self):
        super().setUp()
        self.write("run-tests.sh", RUN_TESTS)
        self.write("tests/other.sh", "true\n")
        self.write("value", "4\n")
        self.commit("feat: add value")
        self.base = self.git("rev-parse", "main")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def fix(self, *args, steps=(), stdin="", check=CHECK):
        checks = ("--check", check) if check else ()
        return self.tdn("Value is wrong", *checks, *args, steps=steps, stdin=stdin, verb="fix")

    def receipt(self):
        return self.read(f".tildone/receipts/{ID}.md")

    def reproduction(self, branch="main"):
        return self.git("log", "--format=%H", "--grep=^test: show the bug", branch)

    def option(self, number, name):
        args = self.calls()[number]["args"]
        return args[args.index(name) + 1]

    def assert_not_finished(self, result, *texts, calls):
        self.assert_open(result, card=ID)
        for text in texts:
            self.assertIn(text, result.stderr)
        self.assertEqual(len(self.calls()), calls)

    def start_over(self):
        self.git("reset", "-q", "--hard")
        self.git("clean", "-qfd")
        self.git("switch", "-q", "main")
        self.git("branch", "-D", f"tdn/{ID}")
        (self.temp / "calls").unlink()


class ReproducingTest(FixTestCase):
    """What counts as a reproduction, and who says so."""

    def test_the_expected_text_confirms_and_the_receipt_shows_it(self):
        result = self.fix("--expect", TEXT, steps=[REPRODUCE, FIX])
        self.assert_done(result, card=ID)
        for text in (f"    {TEXT}, not 5\n", "added: tests/bug.sh"):
            self.assertIn(text, result.stdout)
        self.assertNotIn(QUESTION, result.stdout)
        self.assertEqual(self.git("log", "--format=%s", "main").splitlines()[:4], [
            f"chore: close task {ID}", "fix: correct the value", "test: show the bug", f"chore: start task {ID}"
        ])
        receipt = self.receipt()
        section = receipt.split("## Reproduction\n")[1].split("\n## ")[0]
        self.assertIn(f"- Commit: {self.reproduction()}\n", section)
        self.assertIn(f"- Confirmed by: expected text: {TEXT}\n", section)
        self.assertIn("- added: tests/bug.sh\n", section)
        self.assertRegex(section, rf"    {CHECK}\n\n- exit 1 \(\d+\.\d s\)")
        self.assertNotIn("not 5", receipt)
        self.assertIn("Rounds: 2\n", receipt)
        for text in (receipt, result.stdout):
            self.assertNotIn("already passed before any work", text)

        first, second = self.calls()
        for text in ("Value is wrong", CHECK, TEXT, "Do not fix the bug"):
            self.assertIn(text, first["prompt"])
        for text in ("Value is wrong", CHECK, "tests/bug.sh", self.reproduction()):
            self.assertIn(text, second["prompt"])
        self.assertNotIn("Do not fix the bug", second["prompt"])
        sessions = [self.option(number, "--session-id") for number in (0, 1)]
        self.assertNotEqual(*sessions)
        self.assertIn(", ".join(sessions), receipt)

    def test_a_failure_without_the_expected_text_goes_back(self):
        broken = f"echo 'nonsense-command; exit 1' > tests/bug.sh; {COMMIT} 'test: broken'"
        result = self.fix("--expect", TEXT, steps=[broken, REPRODUCE, FIX])
        self.assert_done(result, card=ID)
        self.assertEqual(self.option(1, "--resume"), self.option(0, "--session-id"))
        for text in ("nonsense-command", TEXT, CHECK):
            self.assertIn(text, self.calls()[1]["prompt"])

    def test_every_new_failure_needs_the_expected_text(self):
        lint = "! grep -rn TODO tests"
        messy = f"echo '# TODO' > tests/note.sh; {REPRODUCE}"
        clean = f"rm tests/note.sh; {COMMIT} 'test: clean up'"
        result = self.fix("--check", lint, "--expect", TEXT, steps=[messy, clean, FIX])
        self.assert_done(result, card=ID)
        prompt = self.calls()[1]["prompt"].split("last turn:")[1]
        self.assertIn(lint, prompt)
        self.assertNotIn(CHECK, prompt)

    def test_the_user_confirms_or_refuses(self):
        for stdin in ("n\n", ""):
            with self.subTest(stdin):
                result = self.fix(steps=[REPRODUCE, FIX], stdin=stdin)
                self.assert_not_finished(result, "not confirmed", calls=1)
                self.assertIn(QUESTION, result.stdout)
                self.start_over()
        result = self.fix(steps=[REPRODUCE, FIX], stdin="y\n")
        self.assert_done(result, card=ID)
        for text in (f"{TEXT}, not 5\n", "added: tests/bug.sh"):
            self.assertIn(text, result.stdout.split(QUESTION)[0].split("Round 1")[1])
        self.assertIn("- Confirmed by: the user\n", self.receipt())
        self.assertNotIn(TEXT, self.receipt())

    def test_what_does_not_show_the_bug(self):
        slow = f"echo 'echo {TEXT}; sleep 30' > tests/bug.sh; {COMMIT} 'test: hang'"
        for name, step, message in (
            ("no failure", f"echo true > tests/bug.sh; {COMMIT} 'test: pass'", "passed before any work fails now"),
            ("a timeout", slow, "timed out after 1s"),
            ("no commit", "echo false > tests/bug.sh", "no new commit"),
            ("fixed at once", f"{REPRODUCE}; {FIX}", "passed before any work fails now"),
        ):
            with self.subTest(name):
                result = self.fix(
                    "--expect", TEXT, "--attempts", "1", "--check-timeout", "1", steps=[step, FIX]
                )
                self.assert_not_finished(result, message, "not reproduced", calls=1)
                self.start_over()

    def test_a_new_timeout_goes_back_although_another_check_shows_the_bug(self):
        slow = f"test ! -f tests/bug.sh || {{ echo {TEXT}; sleep 30; }}"
        result = self.fix(
            "--check", slow, "--expect", TEXT, "--attempts", "1", "--check-timeout", "1", steps=[REPRODUCE, FIX]
        )
        self.assert_not_finished(result, f"shorter limit: {slow}", "timed out after 1s", calls=1)

    def test_a_failure_that_no_file_explains_is_not_a_reproduction(self):
        once = "test ! -e .git/ran || { echo failed; exit 1; }; touch .git/ran"
        empty = "git commit -q --allow-empty -m 'test: nothing'"
        result = self.fix("--expect", "failed", "--attempts", "1", steps=[empty], check=once)
        self.assert_not_finished(result, "change no file", calls=1)

    def test_a_check_with_side_effects_is_not_a_reproduction(self):
        for change, message in (("echo x >> value", "changed tracked files"),
                                ("git commit -q --allow-empty -m x", "moved HEAD")):
            with self.subTest(change):
                result = self.fix(
                    "--expect", TEXT, "--attempts", "1", steps=[REPRODUCE, FIX],
                    check=f"{CHECK} || {{ {change}; exit 1; }}",
                )
                self.assert_not_finished(result, message, calls=1)
                self.start_over()

    def test_the_rounds_run_out_without_a_reproduction(self):
        result = self.fix("--attempts", "2", steps=["true"] * 3, stdin="y\n")
        self.assert_not_finished(result, "not reproduced after round 2", calls=2)

    def test_a_check_that_failed_before_proves_nothing(self):
        other = "test -f done.txt"
        result = self.fix("--expect", TEXT, steps=["true"], check=other)
        self.assert_refused(result, "every check already fails")
        result = self.fix("--check", other, "--expect", TEXT, steps=[REPRODUCE, f"touch done.txt; {FIX}"])
        self.assert_done(result, card=ID)
        self.assertNotIn(other, self.receipt().split("## Reproduction\n")[1].split("\n## ")[0])

    def test_the_agent_proposes_checks_that_pass_now(self):
        reply = json.dumps({"structured_output": {"checks": [CHECK]}})
        propose = f"printf '%s' {shlex.quote(reply)}"
        result = self.fix("--expect", TEXT, steps=[propose, REPRODUCE, FIX], stdin="y\n", check=None)
        self.assert_done(result, card=ID)
        self.assertIn("pass now", self.calls()[0]["prompt"])

    def test_an_unusable_expected_text_is_refused(self):
        for text in ("", "  ", "one\ntwo", "one\n"):
            with self.subTest(text):
                self.assert_refused(self.fix("--expect", text, steps=[REPRODUCE]), "--expect must be")

    def test_private_files_stay_out_of_history(self):
        self.write(".git/info/exclude", ".tildone/\n")
        self.assert_done(self.fix("--expect", TEXT, steps=[REPRODUCE, FIX]), card=ID)
        self.assertEqual(self.git("log", "--all", "--format=%H", "--", ".tildone"), "")
        self.assertEqual(self.git("rev-parse", "main~2"), self.base)
        self.assertIn("- added: tests/bug.sh\n", self.receipt())


class ReproCommandTest(FixTestCase):
    """The user already has a command that fails."""

    COMMAND = f"grep -q 5 value || {{ echo {TEXT}; false; }}"

    def repro(self, *args, command=COMMAND, **options):
        return self.fix("--repro", command, *args, check=None, **options)

    def test_the_agent_starts_with_the_fix(self):
        for options, stdin, confirmed in (((), "y\n", "the user"),
                                          (("--expect", TEXT), "", f"expected text: {TEXT}")):
            with self.subTest(options):
                result = self.repro(*options, steps=[FIX], stdin=stdin)
                self.assert_done(result, card=ID)
                self.assertEqual(QUESTION in result.stdout, not options)
                (call,) = self.calls()
                self.assertIn(self.COMMAND, call["prompt"])
                self.assertNotIn("Do not fix the bug", call["prompt"])
                section = self.receipt().split("## Reproduction\n")[1].split("\n## ")[0]
                for text in (f"- Commit: {self.base}\n", f"- Confirmed by: {confirmed}\n",
                             "- Frozen files: none\n", f"    {self.COMMAND}\n\n- exit 1 ("):
                    self.assertIn(text, section)
                self.git("reset", "-q", "--hard", self.base)
                (self.temp / "calls").unlink()

    def test_a_command_that_does_not_show_the_bug_is_refused(self):
        for name, options, message in (
            ("it passes", {"command": "true", "stdin": "y\n"}, "--repro"),
            ("a timeout", {"command": f"echo {TEXT}; sleep 30", "stdin": "y\n"}, "timed out after 1s"),
            ("no", {"stdin": "n\n"}, "not confirmed"),
            ("no answer", {}, "not confirmed"),
        ):
            with self.subTest(name):
                self.assert_nothing_created(self.repro("--check-timeout", "1", steps=[FIX], **options), message)
        self.assert_nothing_created(self.repro("--expect", "value is 7", steps=[FIX]), "value is 7")

    def assert_nothing_created(self, result, message):
        self.assert_refused(result, message)
        self.assertFalse((self.repo / ".tildone").exists())
        self.assertEqual((self.states(), self.git("status", "--porcelain")), ([], ""))

    def test_an_existing_card_must_hold_the_command(self):
        card = CARD.format(id="mine", status="open", deps="")
        self.write(".tildone/tasks/mine.md", card.replace("- test -f out.txt\n", f"- {CHECK}\n- {self.COMMAND}\n"))
        self.base = self.commit("docs: add a card")
        result = self.tdn("mine", "--repro", "false", steps=[FIX], stdin="y\n", verb="fix")
        self.assert_refused(result, "--repro")
        result = self.tdn("mine", "--repro", self.COMMAND, steps=[FIX], stdin="y\n", verb="fix")
        self.assert_done(result, card="mine")

    def test_the_repro_does_not_excuse_a_missing_commit(self):
        result = self.repro("--expect", TEXT, "--attempts", "1", steps=["true"])
        self.assert_not_finished(result, "no new commit", calls=1)
        self.assert_done(self.resume(steps=[FIX]), card=ID)


class FreezeTest(FixTestCase):
    """The files that showed the bug stay as they were."""

    def stopped(self):
        """A task whose bug is reproduced and confirmed, but not fixed."""
        result = self.fix("--expect", TEXT, "--attempts", "1", steps=[REPRODUCE, "true"])
        self.assert_not_finished(result, "no new commit", calls=2)

    def test_a_changed_test_goes_back_and_can_be_restored(self):
        cheat = f"echo true > tests/bug.sh; {COMMIT} 'fix: cheat'"
        restore = f"git checkout -q HEAD^ -- tests/bug.sh; {FIX}"
        self.assert_done(self.fix("--expect", TEXT, steps=[REPRODUCE, cheat, restore]), card=ID)
        for text in ("tests/bug.sh", self.reproduction()):
            self.assertIn(text, self.calls()[2]["prompt"].split("last turn:")[1])
        self.assertEqual(self.read("tests/bug.sh"), BUG_TEST)

    def test_every_frozen_file_counts(self):
        remove = REPRODUCE.replace("git add", "rm tests/other.sh; git add", 1)
        product = REPRODUCE.replace("git add", "echo 3 > value; git add", 1)
        for name, first, second, frozen in (
            ("deleted", REPRODUCE, f"rm tests/bug.sh; {COMMIT} 'fix: cheat'", "tests/bug.sh"),
            ("brought back", remove, f"echo true > tests/other.sh; {FIX}", "tests/other.sh"),
            ("not a test", product, FIX, "value"),
        ):
            with self.subTest(name):
                result = self.fix("--expect", "value is", "--attempts", "1", steps=[first, second])
                self.assert_not_finished(
                    result, f"in {self.reproduction(f'tdn/{ID}')}", f"\n  {frozen}\n", calls=2
                )
                self.start_over()

    def test_other_work_on_the_target_can_be_merged(self):
        self.stopped()
        self.git("switch", "-q", "main")
        self.write("theirs.txt", "theirs\n")
        self.commit("feat: theirs")
        self.git("switch", "-q", f"tdn/{ID}")
        self.git("merge", "-q", "--no-edit", "main")
        self.assert_done(self.resume(steps=[FIX]), card=ID)

    def test_a_target_that_changes_a_frozen_file_ends_the_task(self):
        self.stopped()
        self.write("value", "5\n")
        self.commit("fix: correct the value")
        self.git("switch", "-q", "main")
        self.write("tests/bug.sh", "true\n")
        moved = self.commit("test: theirs")
        for name in ("before the merge", "after the merge"):
            with self.subTest(name):
                self.assert_ended(self.resume(steps=[FIX]), moved, calls=2)
                self.git("merge", "-q", "--no-edit", "-X", "theirs", "main")

    def test_a_target_that_changes_during_the_fix_ends_the_task(self):
        move = f"git switch -q main; echo true > tests/bug.sh; {COMMIT} 'test: theirs'; git switch -q tdn/{ID}"
        result = self.fix("--expect", TEXT, steps=[REPRODUCE, move, FIX])
        self.assert_ended(result, self.git("rev-parse", "main"), calls=2)

    def assert_ended(self, result, target, calls):
        self.assert_exit(result, 1)
        self.assertIn("main changed files that the reproduction froze:\n  tests/bug.sh", result.stderr)
        self.assertNotIn("tdn resume", result.stderr)
        self.assertEqual(self.git("rev-parse", "main"), target)
        self.assertEqual(self.git("branch", "--show-current"), f"tdn/{ID}")
        self.assertEqual(len(self.calls()), calls)

    def test_delivering_the_reproduction_alone_does_not_lift_the_freeze(self):
        self.stopped()
        self.git("switch", "-q", "main")
        self.git("merge", "-q", f"tdn/{ID}")
        self.git("switch", "-q", f"tdn/{ID}")
        self.write("tests/bug.sh", "true\n")
        self.commit("fix: cheat")
        result = self.resume("--attempts", "1", steps=["true"])
        self.assert_exit(result, 1)
        self.assertIn("tests/bug.sh", result.stderr)


class ResumingTest(FixTestCase):
    """The saved state and the branch decide where a fix continues."""

    def killed(self, *steps, options=("--expect", TEXT)):
        result = self.fix(*options, steps=steps)
        self.assertEqual(result.returncode, -9, result.stdout + result.stderr)
        self.wait_for(self.unlocked, "the agent to end")

    def test_killed_while_reproducing(self):
        self.killed(f"echo half > tests/bug.sh; {KILL_TDN}")
        self.assert_done(self.resume(steps=[REPRODUCE, FIX]), card=ID)
        _, second, third = self.calls()
        for text in ("interrupted", "not committed:\n  tests/bug.sh", "Do not fix the bug", TEXT):
            self.assertIn(text, second["prompt"])
        self.assertNotIn("interrupted", third["prompt"])

    def test_a_committed_reproduction_is_judged_without_a_session(self):
        self.killed(f"{REPRODUCE}; {KILL_TDN}", options=())
        self.assert_not_finished(self.resume(stdin="n\n"), "not confirmed", calls=1)
        self.assert_done(self.resume(steps=[FIX], stdin="y\n"), card=ID)
        self.assertEqual(len(self.calls()), 2)

    def test_interrupted_while_waiting_for_the_answer(self):
        output = self.temp / "output"
        with output.open("w") as out:
            process = subprocess.Popen(
                self.command("Value is wrong", "--check", CHECK, steps=[REPRODUCE], verb="fix"),
                cwd=self.repo, env=self.env, stdin=subprocess.PIPE, stdout=out, stderr=out,
            )
            self.addCleanup(process.stdin.close)
            self.wait_for(lambda: process.poll() is not None or QUESTION in output.read_text(), "the question")
            process.send_signal(signal.SIGINT)
            self.assertEqual(process.wait(timeout=20), 130, output.read_text())
        self.assertIn(f"tdn resume {ID}", output.read_text())
        result = self.resume(steps=[FIX], stdin="y\n")
        self.assert_done(result, card=ID)
        self.assertIn(QUESTION, result.stdout)

    def test_killed_while_fixing(self):
        self.killed(REPRODUCE, KILL_TDN)
        cheat = f"rm tests/bug.sh; {COMMIT} 'fix: cheat'"
        result = self.resume(steps=[cheat, f"git checkout -q HEAD^ -- tests/bug.sh; {FIX}"])
        self.assert_done(result, card=ID)
        for text in ("interrupted", "tests/bug.sh", self.reproduction()):
            self.assertIn(text, self.calls()[2]["prompt"])
        self.assertIn(f"- Commit: {self.reproduction()}\n", self.receipt())

    def test_fixed_by_hand(self):
        self.killed(REPRODUCE, KILL_TDN)
        self.write("value", "5\n")
        self.commit("fix: correct the value")
        self.assert_done(self.resume(), card=ID)
        self.assertEqual(len(self.calls()), 2)

    def test_a_lost_reproduction_is_named(self):
        self.killed(REPRODUCE, KILL_TDN)
        lost = self.reproduction(f"tdn/{ID}")
        self.git("reset", "-q", "--hard", "HEAD^")
        tip = self.git("rev-parse", "HEAD")
        self.assert_not_finished(self.resume(steps=[FIX]), f"no longer contains {lost}", calls=2)
        self.assertEqual(self.git("rev-parse", "HEAD"), tip)

    def test_state_from_an_earlier_version_is_not_a_fix(self):
        self.assert_exit(self.tdn("Value is wrong", "--check", CHECK, "--attempts", "1", steps=["true"]), 1)
        source = self.repo / f".git/tildone/{ID}.json"
        fields = json.loads(source.read_text())
        for name in ("fix", "expected", "reproduction"):
            self.assertIn(name, fields)
            del fields[name]
        source.write_text(json.dumps(fields))
        self.assert_done(self.resume(steps=[FIX]), card=ID)
        self.assertNotIn("Reproduction", self.receipt())


if __name__ == "__main__":
    unittest.main()
