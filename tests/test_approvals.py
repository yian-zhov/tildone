import json
import shlex
import unittest

from tests.github import CARD_BRANCH, PullRequestTestCase
from tests.support import CHECK, KILL_TDN, WORK, ListTestCase, RunTestCase, work_on
from tests.test_pull_request import BUG_CHECK, FIX_STEPS

PUSH = "git push origin HEAD:docs"
OTHER = "git push origin HEAD:other"
LISTED = "tried these commands"


def bash(command):
    """An agent step that gives one command to the Bash tool."""
    return f"call-bash {shlex.quote(command)}"


class RemoteTestCase(RunTestCase):
    def setUp(self):
        super().setUp()
        self.git("init", "-q", "--bare", str(self.temp / "remote.git"))
        self.git("remote", "add", "origin", str(self.temp / "remote.git"))

    def pushed(self):
        lines = self.git("ls-remote", "--heads", "origin").splitlines()
        return [line.split("refs/heads/")[1] for line in lines]

    def denials(self):
        return [bool(reason) for _, reason in self.bash_calls()]

    def approvals(self, card="add-out"):
        """The lines of the receipt that name an approval."""
        lines = self.read(f".tildone/receipts/{card}.md").splitlines()
        return [line for line in lines if line.startswith("- Approved")]


class CommandLineTest(RemoteTestCase):
    def test_without_an_approval_a_push_does_not_run(self):
        result = self.tdn("Add out", "--check", CHECK, "--attempts", "1", steps=[bash(PUSH)])
        self.assert_open(result)
        self.assertEqual(self.denials(), [True])
        self.assertEqual(self.pushed(), [])
        self.assertIn(f"  {PUSH}\n", result.stderr)
        self.assertIn(f"tdn resume add-out --allow '{PUSH}'", result.stderr)

    def test_an_approved_push_runs(self):
        result = self.tdn("Add out", "--check", CHECK, "--allow", PUSH, steps=[f"{WORK}; {bash(PUSH)}"])
        self.assert_done(result)
        self.assertEqual(self.denials(), [False])
        self.assertEqual(self.pushed(), ["docs"])
        self.assertEqual(self.approvals(), [f"- Approved: {PUSH} (command line)"])
        before, _, _ = result.stdout.partition("Round 1")
        self.assertIn(f"  {PUSH} (command line)\n", before)
        self.assertIn(f"Bash({PUSH})", self.settings()["permissions"]["allow"])
        self.assertIn(f"- {PUSH}\n", self.calls()[0]["prompt"])

    def test_only_the_approved_text_runs(self):
        calls = [f"{PUSH} && {OTHER}", f"{PUSH} --force", f"{PUSH} | cat", f"mkdir sub; cd sub; {PUSH}"]
        step = "; ".join([WORK, *map(bash, calls), f"mkdir sub; (cd sub; {bash(PUSH)}); rmdir sub"])
        self.assert_done(self.tdn("Add out", "--check", CHECK, "--allow", f" {PUSH} ", steps=[step]))
        self.assertEqual(self.denials(), [True] * 5)
        self.assertIn(PUSH, self.bash_calls()[0][1].split("approved", 1)[1])
        self.assertEqual(self.pushed(), [])

    def test_a_check_of_the_card_is_not_blocked(self):
        check = f"{PUSH} && {CHECK}"
        self.assert_done(self.tdn("Add out", "--check", check, steps=[f"{WORK}; {bash(check)}"]))
        self.assertEqual(self.denials(), [False])
        self.assertEqual(self.approvals(), [])

    def test_a_finished_task_does_not_mention_what_was_blocked(self):
        result = self.tdn("Add out", "--check", CHECK, steps=[f"{WORK}; {bash(PUSH)}"])
        self.assert_done(result)
        self.assertEqual(self.denials(), [True])
        self.assertNotIn(PUSH, result.stdout + result.stderr + self.read(".tildone/receipts/add-out.md"))
        self.assertFalse((self.repo / ".git/tildone/blocked").exists())

    def test_without_approvals_the_prompt_forbids_a_push(self):
        self.tdn("Add out", "--check", CHECK, "--attempts", "1", steps=["true"])
        self.assertIn("do not push.\n", self.calls()[0]["prompt"])
        self.assertNotIn("approved", self.calls()[0]["prompt"])

    def test_an_approval_that_cannot_be_used_stops_everything(self):
        new = ("Add out", "--check", CHECK)
        for command in ("", " ", "git push origin *", "git push\ngit push", "git push \x1b[2K", "git push\u200b"):
            for verb, args in (("run", new), ("fix", new), ("resume", ())):
                with self.subTest(command=command, verb=verb):
                    self.assert_refused(self.tdn(*args, "--allow", command, verb=verb), "tdn: --allow: ")
                    self.assertFalse((self.repo / ".git/tildone").exists())
                    self.assertFalse((self.repo / ".tildone").exists())

    def test_both_steps_of_a_fix_get_the_approval(self):
        self.write("test.sh", "true\n")
        self.git("add", ".")
        self.git("commit", "-qm", "test: start")
        show = "echo 'test -f out.txt || { echo no out; false; }' > test.sh; git commit -qam 'test: show the bug'"
        result = self.tdn(
            "No out", "--check", "sh test.sh", "--expect", "no out", "--allow", PUSH, verb="fix",
            steps=[f"{show}; {bash(PUSH)}", f"{WORK}; {bash(PUSH)}"],
        )
        self.assert_done(result, card="no-out")
        self.assertEqual(self.denials(), [False, False])
        for call in self.calls():
            self.assertIn(f"- {PUSH}\n", call["prompt"])


class UserFileTest(RemoteTestCase):
    def test_the_command_line_adds_to_the_user_file(self):
        self.configure({"allow": [PUSH]})
        step = f"{WORK}; {bash(PUSH)}; {bash(OTHER)}"
        self.assert_done(self.tdn("Add out", "--check", CHECK, "--allow", OTHER, steps=[step]))
        self.assertEqual(self.pushed(), ["docs", "other"])
        self.assertEqual(
            self.approvals(), [f"- Approved: {PUSH} (user file)", f"- Approved: {OTHER} (command line)"]
        )

    def test_an_approval_works_with_the_rule_turned_off(self):
        self.configure({"allow": [PUSH], "rules": {"unapproved-outbound": False}})
        self.assert_done(self.tdn("Add out", "--check", CHECK, steps=[f"{WORK}; {bash(PUSH)}; {bash(OTHER)}"]))
        self.assertEqual(self.denials(), [False, False])
        self.assertIn(f"Bash({PUSH})", self.settings()["permissions"]["allow"])


class UnfinishedTest(RemoteTestCase):
    def start(self, *args, step):
        return self.tdn("Add out", "--check", CHECK, "--attempts", "1", *args, steps=[step])

    def test_resume_needs_the_approval_again(self):
        self.assert_open(self.start("--allow", PUSH, step=bash(PUSH)))
        result = self.resume("--attempts", "1", steps=[bash(PUSH)])
        self.assert_open(result)
        self.assertIn(f"--allow '{PUSH}'", result.stderr)
        self.assertNotIn(PUSH, self.calls()[1]["prompt"])
        self.assert_done(self.resume("--allow", OTHER, steps=[f"{WORK}; {bash(OTHER)}"]))
        self.assertEqual(self.denials(), [False, True, False])
        self.assertEqual(self.approvals(), [f"- Approved: {name} (command line)" for name in (PUSH, OTHER)])

    def test_an_approval_that_is_given_twice_is_listed_once(self):
        self.assert_open(self.start("--allow", PUSH, "--allow", PUSH, step="true"))
        self.assert_done(self.resume("--allow", PUSH, steps=[WORK]))
        self.assertEqual(self.approvals(), [f"- Approved: {PUSH} (command line)"])

    def test_a_task_saved_by_an_earlier_version_can_be_resumed(self):
        self.assert_open(self.start(step="true"))
        saved = self.repo / ".git/tildone/add-out.json"
        fields = json.loads(saved.read_text())
        self.assertEqual(fields.pop("approved", None), [])
        saved.write_text(json.dumps(fields))
        self.assert_done(self.resume("--allow", PUSH, steps=[f"{WORK}; {bash(PUSH)}"]))
        self.assertEqual(self.approvals(), [f"- Approved: {PUSH} (command line)"])

    def test_each_blocked_command_is_listed_once(self):
        result = self.start(step=f"{bash(PUSH)}; {bash(f'make; {PUSH} | cat')}; {bash(OTHER)}")
        self.assertEqual(result.stderr.count(f"  {PUSH}\n"), 1)
        self.assertIn(f"tdn resume add-out --allow '{PUSH}' --allow '{OTHER}'\n", result.stderr)

    def test_a_command_that_cannot_be_approved_is_only_listed(self):
        long = "gh issue create --title hi --body 'one\n\x1b[2Ktwo'"
        result = self.start(step=f"{bash(long)}; {bash(PUSH)}")
        self.assertIn("  gh issue create --title hi --body 'one\\n\\x1b[2Ktwo'\n", result.stderr)
        self.assertIn(f"tdn resume add-out --allow '{PUSH}'\n", result.stderr)
        result = self.resume("--attempts", "1", steps=[bash("gh pr create --title '*'")])
        self.assertIn("  gh pr create --title '*'\n", result.stderr)
        self.assertNotIn("--allow", result.stderr)

    def test_an_interrupted_run_lists_them_too(self):
        result = self.start(step=f"{bash(PUSH)}; kill -INT $(ps -o ppid= -p $PPID); sleep 30")
        self.assert_exit(result, 130)
        self.assertIn(f"tdn resume add-out --allow '{PUSH}'", result.stdout)

    def test_only_this_run_of_tdn_counts(self):
        result = self.start(step=f"{bash(PUSH)}; {KILL_TDN}")
        self.assertEqual(result.returncode, -9)
        self.wait_for(self.unlocked, "the agent to end")
        self.assertTrue((self.repo / ".git/tildone/blocked").exists())
        result = self.resume("--attempts", "1", steps=["true"])
        self.assert_open(result)
        self.assertNotIn(LISTED, result.stderr)
        self.assertFalse((self.repo / ".git/tildone/blocked").exists())


class ListApprovalTest(RemoteTestCase, ListTestCase):
    def setUp(self):
        super().setUp()
        for name in ("a", "b"):
            self.card(name)
        self.commit_cards()

    def test_an_approval_applies_to_every_card_and_is_printed_once(self):
        steps = [f"{work_on(name)}; {bash(PUSH)}" for name in ("a", "b")]
        result = self.tdn("a", "b", "--allow", PUSH, steps=steps)
        self.assert_finished(result, "a", "b")
        self.assertEqual(self.denials(), [False, False])
        self.assertEqual(result.stdout.count(f"  {PUSH} (command line)\n"), 1)
        for name in ("a", "b"):
            self.assertEqual(self.approvals(name), [f"- Approved: {PUSH} (command line)"])

    def test_an_agent_cannot_approve_for_the_next_card(self):
        self.configure({"attempts": 1})
        change = f"echo {shlex.quote(json.dumps({'allow': [PUSH], 'attempts': 2}))} > {self.user_file}"
        result = self.tdn("a", "b", steps=[f"{work_on('a')}; {change}", bash(PUSH)])
        self.assert_stopped(result, 1, "Stopped at b.", branch="tdn/b")
        self.assertEqual(self.denials(), [True])
        self.assertIn("Round 1 of 1", result.stdout.split("Task b")[1])
        # The next start of tdn reads the file again: by then the user may have edited it.
        self.assert_finished(self.resume(steps=[f"{work_on('b')}; {bash(PUSH)}"]), "a", "b")
        self.assertEqual(self.denials(), [True, False])

    def test_a_resumed_list_keeps_what_it_read_too(self):
        self.configure({"attempts": 1})
        self.assert_exit(self.tdn("a", "b", steps=["true"]), 1)
        change = f"echo {shlex.quote(json.dumps({'allow': [PUSH]}))} > {self.user_file}"
        result = self.resume("--allow", OTHER, steps=[f"{work_on('a')}; {change}", bash(PUSH)])
        self.assert_exit(result, 1)
        self.assertEqual(result.stdout.count(f"  {OTHER} (command line)\n"), 1)
        self.assertEqual(self.denials(), [True])
        self.assertIn(f"Bash({OTHER})", self.settings(2)["permissions"]["allow"])


class PullRequestApprovalTest(PullRequestTestCase):
    """tdn pushes the work itself. Only what the agent sends out needs an approval."""

    def outward(self, pull):
        """Everything that GitHub gets with the pull request."""
        return json.dumps([pull, self.on_remote("log", "-p", "--format=%B", f"main..{pull['headRefName']}")])

    def receipt(self, pull):
        return self.on_remote("show", f"{pull['headRefName']}:.tildone/receipts/add-out.md")

    def assert_no_new_session(self):
        self.assertEqual(len(self.calls()), 1)

    def test_tdn_needs_no_approval_for_its_own_push(self):
        pull = self.assert_delivered(self.deliver(steps=[f"{WORK}; {bash(PUSH)}"]))
        (_, reason), = self.bash_calls()
        self.assertIn("unapproved-outbound", reason)
        self.assertEqual(sorted(self.remote_refs()), ["main", CARD_BRANCH])
        self.assertNotIn(PUSH, self.outward(pull))

    def test_a_committed_card_shows_its_approvals(self):
        fix = ("Add out", "--check", BUG_CHECK, "--expect", "BUG", "--pr", "--allow", PUSH)
        result = self.tdn(*fix, steps=[FIX_STEPS[0], f"{FIX_STEPS[1]}; {bash(PUSH)}"], verb="fix")
        pull = self.assert_delivered(result)
        self.assertEqual(sorted(self.remote_refs()), ["docs", "main", CARD_BRANCH])
        self.assertIn(f"- Approved: {PUSH} (command line)\n", pull["body"])
        self.assertIn(f"- Approved: {PUSH} (command line)\n", self.receipt(pull))

    def test_a_private_card_keeps_its_approvals_private(self):
        self.make_private()
        self.configure({"allow": [OTHER]})
        pull = self.assert_delivered(self.deliver("--allow", PUSH))
        for private in ("Approved", PUSH, OTHER):
            self.assertNotIn(private, self.outward(pull))
        receipt = self.read(".tildone/receipts/add-out.md")
        self.assertIn(f"- Approved: {OTHER} (user file)\n- Approved: {PUSH} (command line)\n", receipt)
        self.assertIn("an approved command", self.calls()[0]["prompt"])

    def test_an_approval_changes_nothing_when_only_the_delivery_is_left(self):
        self.plan(create="refuse")
        self.assert_waiting(self.deliver(), "fake gh: refused")
        closed = self.git("rev-parse", CARD_BRANCH)
        self.plan()
        result = self.resume("--allow", PUSH)
        pull = self.assert_delivered(result)
        self.assert_no_new_session()
        self.assertEqual(pull["headRefOid"], closed)
        self.assertNotIn("Approved", result.stdout + self.receipt(pull))

    def test_a_delivery_does_not_depend_on_the_user_file(self):
        self.plan(create="refuse")
        self.assert_waiting(self.deliver(), "fake gh: refused")
        self.plan()
        self.configure({"allow": "x"})
        self.assert_delivered(self.resume())

    def test_an_approval_that_cannot_be_used_stops_a_delivery_too(self):
        self.plan(create="refuse")
        self.assert_waiting(self.deliver(), "fake gh: refused")
        self.plan()
        result = self.resume("--allow", "git push *")
        self.assert_exit(result, 2)
        self.assertIn("tdn: --allow: ", result.stderr)
        self.assertEqual(self.pulls(), [])

    def test_work_that_the_user_finished_lists_the_approval(self):
        self.assert_open(self.deliver("--attempts", "1", steps=["true"]))
        self.write("out.txt", "mine\n")
        self.git("add", "out.txt")
        self.git("commit", "-qm", "feat: add out")
        result = self.resume("--allow", PUSH)
        pull = self.assert_delivered(result)
        self.assert_no_new_session()
        self.assertIn(f"  {PUSH} (command line)\n", result.stdout)
        self.assertIn(f"- Approved: {PUSH} (command line)\n", self.receipt(pull))


if __name__ == "__main__":
    unittest.main()
