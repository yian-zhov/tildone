import json
import shlex
import signal
import unittest

from tests.groups import BRANCH, GroupTestCase
from tests.support import work_on
from tests.test_approvals import LISTED, OTHER, PUSH, RemoteTestCase, bash
from tests.test_group_pull_request import GroupPullRequestTestCase

APPROVED = f"- Approved: {PUSH} (command line)"


class GroupApprovalTestCase(RemoteTestCase, GroupTestCase):
    def how_to_approve(self, name, *commands):
        options = "".join(f" --allow '{command}'" for command in commands)
        return f"{name}: To continue and approve them, in {self.repo}: tdn resume {name}{options}\n"

    def write_user_file(self, **fields):
        return f"echo {shlex.quote(json.dumps(fields))} > {shlex.quote(str(self.user_file))}"


class CommandLineTest(GroupApprovalTestCase):
    def test_an_approval_applies_to_every_task_and_is_printed_once(self):
        self.given("ab")
        steps = {name: [f"{work_on(name)}; {bash(PUSH)}"] for name in "ab"}
        result = self.group("a", "b", "--allow", PUSH, steps=steps)
        text = self.assert_delivered(result, "a", "b")
        self.assertEqual(self.denials(), [False, False])
        self.assertEqual(self.pushed(), ["docs"])
        self.assertEqual(result.stdout.count(f"  {PUSH} (command line)\n"), 1)
        self.assertIn(f"  {PUSH} (command line)\n", result.stdout.split("Checks before any work")[0])
        for name in "ab":
            self.assertEqual(self.approvals(name), [APPROVED])
            self.assertIn(f"- {PUSH}\n", self.calls_of(name)[0]["prompt"])
        self.assertNotIn(PUSH, text)

    def test_only_the_root_of_the_own_working_tree_counts(self):
        self.given("ab")
        elsewhere = "; ".join(f"(cd {path}; {bash(PUSH)})" for path in (self.repo, self.temp, "sub"))
        step = f"mkdir sub; {elsewhere}; rmdir sub; {bash(f'cd . && {PUSH}')}; {bash(PUSH)}; {work_on('a')}"
        self.assert_delivered(self.group("a", "b", "--allow", PUSH, steps={"a": [step]}), "a", "b")
        self.assertEqual(self.denials(), [True, True, True, True, False])

    def test_the_setup_command_is_not_blocked(self):
        setup = "git push -q origin HEAD:refs/heads/setup"
        self.given("ab", setup=setup)
        result = self.group("a", "b", steps={"a": [f"{work_on('a')}; {bash(setup)}; {bash(PUSH)}"]})
        self.assert_delivered(result, "a", "b")
        self.assertEqual(self.denials(), [False, True])

    def test_an_approval_that_cannot_be_used_stops_everything(self):
        self.given("ab")
        self.assert_unchanged(lambda: self.group("a", "b", "--allow", "git push origin *"), 2, "tdn: --allow: ")

    def test_an_approval_still_counts_after_the_work_of_another_task_was_merged(self):
        steps = self.a_waits_for_the_checks_of_b("test ! -f a.txt || test -f both.txt")
        repair = "echo x > both.txt; git add both.txt; git commit -qm 'fix: both'"
        steps["b"] = [f"{work_on('b')}; {bash(PUSH)}", f"{repair}; {bash(PUSH)}"]
        result = self.group("a", "b", "--jobs", "2", "--allow", PUSH, steps=steps)
        self.assert_delivered(result, "a", "b")
        self.assertEqual(self.denials(), [False, False])
        self.assertEqual(self.approvals("b"), [APPROVED])


class UserFileTest(GroupApprovalTestCase):
    def test_every_task_gets_what_the_user_wrote(self):
        self.given("ab")
        message = "Ask me first: {command} \u2013 \u00e9\n\t\"now\""
        user = {"allow": [PUSH], "rules": {"unapproved-outbound": {"message": message}}}
        self.configure(json.dumps(user, ensure_ascii=False), {"groups": True})
        self.assertIn("\u2013 \u00e9".encode("utf-8"), self.user_file.read_bytes())
        steps = {name: [f"{work_on(name)}; {bash(PUSH)}; {bash(OTHER)}"] for name in "ab"}
        self.assert_delivered(self.group("a", "b", steps=steps), "a", "b")
        self.assertEqual(self.denials(), [False, True] * 2)
        for name, (_, reason) in zip("ab", self.bash_calls()[1::2]):
            self.assertIn(message.format(command=OTHER), reason)
            self.assertEqual(self.approvals(name), [f"- Approved: {PUSH} (user file)"])

    def test_an_agent_cannot_approve_for_a_task_that_starts_later(self):
        self.given("ab")
        self.configure({"attempts": 1}, {"groups": True})
        change = self.write_user_file(allow=[PUSH], attempts=2)
        result = self.group("a", "b", steps={"a": [f"{work_on('a')}; {change}"], "b": [bash(PUSH)]})
        self.assert_group_stopped(result, 1, "a", "b")
        self.assertEqual(self.denials(), [True])
        self.assertIn("b: Round 1 of 1", result.stdout)
        result = self.resume(steps={"b": [f"{work_on('b')}; {bash(PUSH)}"]})
        self.assert_delivered(result, "a", "b")
        self.assertEqual(result.stdout.count(f"  {PUSH} (user file)\n"), 1)
        self.assertEqual(self.denials(), [True, False])

    def test_a_resumed_group_keeps_what_it_read_too(self):
        self.given("ab")
        self.configure({"attempts": 1}, {"groups": True})
        self.assert_group_stopped(self.group("a", "b", steps={"a": ["true"]}), 1, "", "a, b")
        change = self.write_user_file(allow=[PUSH])
        result = self.resume("--allow", OTHER, steps={
            "a": [f"{work_on('a')}; {change}"], "b": [f"{bash(PUSH)}; {bash(OTHER)}"],
        })
        self.assert_group_stopped(result, 1, "a", "b")
        self.assertEqual(self.denials(), [True, False])


class UnfinishedTest(GroupApprovalTestCase):
    def test_each_task_names_what_was_blocked_for_it(self):
        self.given("ab")
        both = " && ".join(f"test -e {self.temp}/blocked-{name}" for name in "ab")
        result = self.group("a", "b", "--jobs", "2", "--attempts", "1", steps={
            name: [f"{bash(command)}; {self.touch(f'blocked-{name}')}; {self.until(both)}"]
            for name, command in (("a", PUSH), ("b", OTHER))
        })
        self.assert_group_stopped(result, 1, "", "a, b")
        for name, own, others in (("a", PUSH, OTHER), ("b", OTHER, PUSH)):
            self.assertIn(self.how_to_approve(name, own), result.stdout)
            self.assertIn(f"{name}: To continue, in {self.repo}: tdn resume {name}\n", result.stdout)
            self.assertIn(f"{name}:   {own}\n", result.stdout)
            self.assertNotIn(f"{name}:   {others}\n", result.stdout)
        result = self.resume("b", "--allow", PUSH, "--allow", OTHER, steps={
            "a": [f"{work_on('a')}; {bash(PUSH)}"], "b": [f"{work_on('b')}; {bash(OTHER)}"],
        })
        self.assert_delivered(result, "a", "b")
        self.assertEqual(self.denials(), [True, True, False, False])

    def test_resume_needs_the_approval_again(self):
        self.given("abc")
        result = self.group("a", "b", "c", "--attempts", "1", "--allow", PUSH, steps={"b": [bash(PUSH)]})
        self.assert_group_stopped(result, 1, "a", "b, c")
        self.assertNotIn(LISTED, result.stdout)
        result = self.resume("--attempts", "1", steps={"b": [bash(PUSH)]})
        self.assert_group_stopped(result, 1, "a", "b, c")
        self.assertIn(self.how_to_approve("b", PUSH), result.stdout)
        self.assertNotIn(PUSH, self.calls_of("b")[1]["prompt"])
        result = self.resume("--allow", OTHER, steps={
            "b": [f"{work_on('b')}; {bash(OTHER)}"], "c": [f"{work_on('c')}; {bash(OTHER)}; {bash(PUSH)}"],
        })
        self.assert_delivered(result, "a", "b", "c")
        self.assertEqual(result.stdout.count(f"  {OTHER} (command line)\n"), 1)
        self.assertEqual(self.denials(), [False, True, False, False, True])
        other = f"- Approved: {OTHER} (command line)"
        self.assertEqual([self.approvals(name) for name in "abc"], [[APPROVED], [APPROVED, other], [other]])

    def test_a_group_that_the_user_interrupts_names_them_too(self):
        self.given("ab")
        process = self.started("a", "b", steps={"a": [f"{bash(PUSH)}; {self.touch('blocked')}; sleep 30"]})
        self.wait_for((self.temp / "blocked").exists, "the agent")
        process.send_signal(signal.SIGINT)
        result = self.ended(process)
        self.assert_exit(result, 130)
        self.assertIn(self.how_to_approve("a", PUSH), result.stdout)

    def test_nothing_is_approved_when_every_task_is_done(self):
        self.given("ab", done_when={"a": "test -f a.txt && { test ! -f b.txt || test -f repair.txt; }"})
        self.assert_group_stopped(self.group("a", "b"), 1, "a, b", "")
        self.commit_in(self.acceptance, "repair.txt")
        result = self.resume("--allow", PUSH)
        text = self.assert_delivered(result, "a", "b")
        self.assertNotIn("Approved", result.stdout + text + self.read(".tildone/receipts/a.md"))


class PullRequestTest(GroupPullRequestTestCase):
    def receipt(self, name):
        return self.on_remote("show", f"{BRANCH}:.tildone/receipts/{name}.md")

    def test_the_receipts_of_the_tasks_show_the_approvals(self):
        result = self.deliver("--allow", PUSH, steps={"b": [f"{work_on('b')}; {bash(PUSH)}"]})
        self.assert_exit(result, 0)
        (_, reasons), = self.bash_calls()
        self.assertEqual(reasons, "")
        self.assertEqual(sorted(self.remote_refs()), ["docs", "main", BRANCH])
        for name in "abc":
            self.assertIn(f"{APPROVED}\n", self.receipt(name))
        self.assertNotIn(PUSH, self.pulls()[-1]["body"] + self.receipt("group.a"))

    def test_an_approval_changes_nothing_when_only_the_delivery_is_left(self):
        self.plan(create="refuse")
        self.assert_group_stopped(self.deliver(), 1, "a, b, c", "")
        accepted = self.git("rev-parse", BRANCH)
        self.plan()
        self.configure({"allow": "x"}, {"groups": True, "setup": self.log()})
        self.assert_exit(self.resume("--allow", "git push *"), 2)
        self.assertEqual(self.pulls(), [])
        result = self.resume("--allow", PUSH)
        pull = self.assert_opened(result)
        self.assertEqual((pull["headRefOid"], self.accepted(), len(self.calls())), (accepted, 1, 3))
        self.assertNotIn("Approved", result.stdout + self.receipt("a"))


if __name__ == "__main__":
    unittest.main()
