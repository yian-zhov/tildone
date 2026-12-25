import shlex
import unittest

from tests.support import CARD, CHECK, KILL_TDN, WORK, RunTestCase

HALF = "echo half > out.txt"


class ResumeTestCase(RunTestCase):
    def session(self, number):
        args = self.calls()[number]["args"]
        return args[args.index("--session-id") + 1]

    def killed(self, step, *options, steps=()):
        """Run a task whose agent kills tdn, then wait until that agent is gone too."""
        result = self.tdn("Add out", "--check", CHECK, *options, steps=[*steps, step])
        self.assertEqual(result.returncode, -9, result.stdout + result.stderr)
        self.wait_for(self.unlocked, "the agent to end")

    def killed_by_hook(self, name, condition, status=0):
        """Run a task that finishes its work, and kill tdn from a Git hook."""
        pid = self.temp / "git-pid"
        hook = self.hook(
            name, f"{condition} || exit 0\n{KILL_TDN}\necho $PPID > {shlex.quote(str(pid))}\nexit {status}"
        )
        result = self.tdn("Add out", "--check", CHECK, steps=[WORK])
        self.assertEqual(result.returncode, -9, result.stdout + result.stderr)
        self.wait_for(lambda: pid.exists() and pid.read_text().strip(), "the hook")
        self.assert_dies(pid)
        hook.unlink()

    def fail_once(self, title="Add out"):
        self.assert_exit(
            self.tdn(title, "--check", CHECK, "--attempts", "1", steps=["true"]), 1
        )

    def finish_by_hand(self):
        self.write("out.txt", "hello\n")
        self.git("add", "out.txt")
        self.git("commit", "-qm", "feat: add out")

    def assert_unchanged(self, result, code, message, state):
        self.assert_exit(result, code)
        self.assertIn(message, result.stderr)
        self.assertEqual(self.snapshot(), state)

    def snapshot(self):
        names = ("for-each-ref", "status --porcelain", "branch --show-current")
        return [self.git(*name.split()) for name in names] + [len(self.calls()), self.states()]


class KilledAgentTest(ResumeTestCase):
    """tdn was killed while the agent was working."""

    def test_an_agent_that_outlives_tdn_keeps_the_working_tree(self):
        go = self.temp / "go"
        wait = f"while [ ! -f {shlex.quote(str(go))} ]; do sleep 0.05; done"
        result = self.tdn("Add out", "--check", CHECK, steps=[f"{KILL_TDN}; {wait}; {WORK}"])
        self.assertEqual(result.returncode, -9)
        lock = str(self.repo / ".git/tildone/lock")
        self.assert_unchanged(self.resume(), 2, lock, self.snapshot())
        go.touch()
        self.wait_for(self.unlocked, "the agent to end")
        self.assert_done(self.resume())
        self.assertEqual(len(self.calls()), 1)

    def test_finished_work_closes_without_the_agent(self):
        self.killed(f"{WORK}; {KILL_TDN}")
        self.assert_done(self.resume())
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("after: exit 0", self.read(".tildone/receipts/add-out.md"))

    def test_half_finished_work_goes_to_a_new_session(self):
        self.killed(f"{HALF}; {KILL_TDN}")
        again = "git add out.txt; git commit -qm 'feat: half'; rm out.txt; git add -A"
        self.assert_done(self.resume(steps=[
            f"grep -q half out.txt || exit 98; {again}; git commit -qm 'fix: oops'", WORK
        ]))
        _, second, third = self.calls()
        self.assertEqual(self.read("out.txt"), "hello\n")
        for text in ("Add out", CHECK, "interrupted", "git log", "not committed:\n  out.txt"):
            self.assertIn(text, second["prompt"])
        self.assertNotEqual(self.session(0), self.session(1))
        self.assertEqual(third["args"][third["args"].index("--resume") + 1], self.session(1))
        receipt = self.read(".tildone/receipts/add-out.md")
        self.assertIn(f"{self.session(0)}, {self.session(1)}\n", receipt)
        self.assertIn("Rounds: 3\n", receipt)

    def test_a_private_task_resumes(self):
        self.write(".git/info/exclude", ".tildone/\n")
        self.killed(f"echo done > .tildone/tasks/add-out.md; {HALF}; {KILL_TDN}")
        self.assert_done(self.resume(steps=[WORK]))
        self.assertEqual(self.git("log", "--all", "--format=%H", "--", ".tildone"), "")
        self.assertEqual(self.git("rev-parse", "main~1"), self.base)
        self.assertTrue((self.repo / ".tildone/receipts/add-out.md").exists())

    def test_a_forged_receipt_is_still_noticed(self):
        forged = ".tildone/receipts/other.md"
        forge = f"mkdir -p .tildone/receipts; echo x > {forged}; git add {forged}"
        self.killed(f"{forge}; {WORK}; {KILL_TDN}")
        result = self.resume("--attempts", "1", steps=["true"])
        self.assert_exit(result, 1)
        self.assertIn(forged, result.stderr)
        self.assertEqual(self.git("rev-parse", "main"), self.base)

    def test_a_rewritten_first_commit_is_not_a_starting_point(self):
        forged = ".tildone/receipts/other.md"
        card = ".tildone/tasks/add-out.md"
        changes = {
            "another file": f"mkdir -p .tildone/receipts; echo x > {forged}; git add {forged}",
            "another card": f"echo x >> {card}; git add {card}",
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.killed(f"{change}; git commit -q --amend --no-edit; {WORK}; {KILL_TDN}")
                tip = self.git("rev-parse", "tdn/add-out")
                result = self.resume()
                self.assert_open_after_kill(result, tip)
                self.git("reset", "-q", "--hard")
                self.git("switch", "-q", "main")
                self.git("branch", "-D", "tdn/add-out")
                (self.temp / "calls").unlink()

    def assert_open_after_kill(self, result, tip):
        self.assert_exit(result, 1)
        self.assertIn("no longer begins with the commit", result.stderr)
        self.assertIn("git reflog", result.stderr)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("rev-parse", "tdn/add-out"), tip)
        self.assertEqual(len(self.calls()), 1)


class KilledStepTest(ResumeTestCase):
    """tdn was killed between two of its own steps."""

    def assert_closed_once(self, calls=1):
        self.assert_done(self.last)
        self.assertEqual(len(self.calls()), calls)
        subjects = self.git("log", "--format=%s", "main").splitlines()
        self.assertEqual(subjects, [
            "chore: close task add-out", "feat: add out", "chore: start task add-out", "chore: start"
        ])

    def test_before_the_card_was_committed(self):
        self.killed_by_hook("pre-commit", "true", status=1)
        self.assertEqual(self.git("rev-parse", "tdn/add-out"), self.base)
        self.last = self.resume(steps=[WORK])
        self.assert_closed_once()
        self.assertIn("Rounds: 1\n", self.read(".tildone/receipts/add-out.md"))

    def test_while_the_closing_commit_was_made(self):
        self.killed_by_hook("pre-commit", "test -d .tildone/receipts", status=1)
        self.assertIn("receipts", self.git("status", "--porcelain"))
        self.last = self.resume()
        self.assert_closed_once()

    def test_after_the_closing_commit(self):
        self.killed_by_hook("post-commit", "git log -1 --format=%s | grep -q '^chore: close'")
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        verified = self.git("rev-parse", "tdn/add-out^")
        self.write(".tildone/receipts/add-out.md", "stale\n")
        self.git("commit", "-qa", "--amend", "--no-edit")
        self.last = self.resume()
        self.assertIn(f"exit 0: {CHECK}", self.last.stdout)
        self.assert_closed_once()
        receipt = self.read(".tildone/receipts/add-out.md")
        self.assertNotIn("stale", receipt)
        self.assertIn(f"Verified commit: {verified}\n", receipt)

    def test_after_the_delivery(self):
        self.killed_by_hook(
            "reference-transaction", 'test "$1" = committed && grep -q " refs/heads/main$"'
        )
        delivered = self.git("rev-parse", "main")
        self.assertNotEqual(delivered, self.base)
        self.assertEqual(self.git("branch", "--show-current"), "tdn/add-out")
        self.last = self.resume()
        self.assertNotIn("exit 0", self.last.stdout)
        self.assert_closed_once()
        self.assertEqual(self.git("rev-parse", "main"), delivered)


class ChoosingTest(ResumeTestCase):
    """Which task to resume, and from where."""

    def test_a_failed_task_fixed_by_hand(self):
        self.fail_once()
        self.finish_by_hand()
        self.assert_done(self.resume())
        self.assertEqual(len(self.calls()), 1)

    def test_from_another_branch(self):
        check = f"echo x >> log.txt; {CHECK}"
        self.assert_exit(
            self.tdn("Add out", "--check", check, "--attempts", "1", steps=["true"]), 1
        )
        self.finish_by_hand()
        self.git("switch", "-q", "main")
        self.write("notes.txt", "mine\n")
        self.assert_unchanged(self.resume(), 2, "notes.txt", self.snapshot())
        (self.repo / "notes.txt").unlink()
        self.assert_exit(self.resume(), 0)
        self.assertEqual(self.git("status", "--porcelain"), "?? log.txt")

    def test_two_tasks_need_an_id(self):
        self.fail_once()
        self.git("switch", "-q", "main")
        (self.temp / "calls").unlink()
        self.fail_once("Add more")
        before = self.snapshot()
        result = self.resume()
        self.assert_unchanged(result, 2, "add-out: Add out", before)
        self.assertIn("add-more: Add more", result.stderr)
        self.assert_exit(self.resume("add-out", steps=[WORK]), 0)
        self.assertEqual(self.git("branch", "--list", "tdn/*"), "tdn/add-more")
        self.assertEqual(self.states(), ["add-more.json"])

    def test_nothing_to_resume(self):
        self.assert_refused(self.resume(), "nothing to resume")
        self.assert_refused(self.resume("add-out"), "add-out")
        self.git("branch", "tdn/add-out")
        self.assert_unchanged(self.resume("add-out"), 2, "no saved state", self.snapshot())

    def test_a_deleted_branch_is_not_resumed(self):
        self.fail_once()
        self.git("switch", "-q", "main")
        self.git("branch", "-D", "tdn/add-out")
        self.assert_refused(self.resume(), "nothing to resume", calls=1)
        self.assert_refused(self.resume("add-out"), "tdn/add-out", calls=1)

    def test_an_unreadable_state_file_is_named(self):
        self.fail_once()
        source = self.repo / ".git/tildone/add-out.json"
        for text in ("{", "[]", "{}", source.read_text().replace("status: active", "status: odd")):
            with self.subTest(text[:9]):
                source.write_text(text)
                self.assert_unchanged(self.resume(), 2, str(source), self.snapshot())


class MovedTargetTest(ResumeTestCase):
    """The target branch changed while the task was open."""

    def test_work_that_was_merged_unverified_is_not_called_done(self):
        self.fail_once()
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "tdn/add-out")
        self.assert_unchanged(self.resume(), 1, "never verified", self.snapshot())

    def test_a_target_that_moved_is_merged_first(self):
        self.killed(f"{WORK}; {KILL_TDN}")
        self.git("switch", "-q", "main")
        self.write(".tildone/tasks/other.md", CARD.format(id="other", status="open", deps=""))
        self.write("theirs.txt", "theirs\n")
        self.git("add", ".")
        self.git("commit", "-qm", "feat: theirs")
        moved = self.git("rev-parse", "main")
        result = self.resume()
        self.assert_exit(result, 1)
        for text in ("main moved", "git merge main", "tdn resume add-out"):
            self.assertIn(text, result.stderr)
        self.assertEqual(self.git("rev-parse", "main"), moved)
        self.assertIn("status: active\n", self.read(".tildone/tasks/add-out.md"))

        self.git("merge", "-q", "--no-edit", "main")
        # A card that changes again after the merge is not the agent's doing either.
        self.git("switch", "-q", "main")
        self.write(".tildone/tasks/other.md", CARD.format(id="other", status="blocked", deps=""))
        self.git("commit", "-qam", "docs: block other")
        result = self.resume()
        self.assert_exit(result, 1)
        self.assertIn("main moved", result.stderr)

        self.git("merge", "-q", "--no-edit", "main")
        self.assert_done(self.resume())
        self.assertEqual(len(self.calls()), 1)
        changed = self.read(".tildone/receipts/add-out.md").split("## Changed files")[1]
        self.assertEqual(changed.split(), ["-", "out.txt"])

    def test_a_target_with_rewritten_history_is_left_alone(self):
        self.git("commit", "-q", "--allow-empty", "-m", "chore: more")
        self.base = self.git("rev-parse", "main")
        self.killed(f"{WORK}; {KILL_TDN}")
        self.git("switch", "-q", "main")
        self.git("commit", "-q", "--amend", "--allow-empty", "-m", "chore: reworded")
        other = self.git("rev-parse", "main")
        result = self.resume()
        self.assert_exit(result, 1)
        self.assertIn(f"main no longer contains {self.base}", result.stderr)
        self.assertEqual(self.git("rev-parse", "main"), other)


if __name__ == "__main__":
    unittest.main()
