import json
import re
import shlex
import shutil
import signal
import subprocess
import unittest

from tests.support import CARD, CHECK, ROOT, WORK, RunTestCase


class DeliveryTest(RunTestCase):
    """A finished task reaches the target branch, or leaves it alone."""

    def test_a_finished_task_is_delivered_with_a_receipt(self):
        result = self.tdn("Add out", "--check", CHECK, steps=[WORK])
        self.assert_done(result)
        self.assertEqual(self.read("out.txt"), "hello\n")
        receipt = self.read(".tildone/receipts/add-out.md")
        verified = self.git("rev-parse", "main~1")
        (call,) = self.calls()
        session = call["args"][call["args"].index("--session-id") + 1]
        outcomes = ("before: exit 1", "after: exit 0", "- out.txt", "- Rules: unbounded-wait, unapproved-outbound\n")
        for text in (self.base, verified, session, CHECK, *outcomes):
            self.assertIn(text, receipt)
        self.assertIn("Add out", call["prompt"])
        self.assertIn(CHECK, call["prompt"])
        settings = json.loads(call["args"][call["args"].index("--settings") + 1])
        self.assertIn(f"Bash({CHECK})", settings["permissions"]["allow"])

    def test_runs_from_a_subdirectory(self):
        (self.repo / "sub").mkdir()
        self.assert_done(self.tdn("Add out", "--check", CHECK, steps=[WORK], cwd=self.repo / "sub"))

    def test_an_edit_to_another_card_is_left_alone(self):
        other = CARD.format(id="other", status="open", deps="")
        self.write(".tildone/tasks/other.md", other)
        self.git("add", ".")
        self.git("commit", "-qm", "docs: add a card")
        self.write(".tildone/tasks/other.md", other + "More.\n")
        self.assert_exit(self.tdn("Add out", "--check", CHECK, steps=[WORK]), 0)
        self.assertEqual(self.git("status", "--porcelain"), "M .tildone/tasks/other.md")

    def test_private_files_stay_out_of_history(self):
        self.write(".git/info/exclude", ".tildone/\n")
        self.assert_done(self.tdn("Add out", "--check", CHECK, steps=[WORK]))
        self.assertTrue((self.repo / ".tildone/receipts/add-out.md").exists())
        self.assertEqual(self.git("log", "--all", "--format=%H", "--", ".tildone"), "")
        self.assertEqual(self.git("rev-parse", "main~1"), self.base)

    def test_a_target_that_moved_is_left_alone(self):
        move = "git update-ref refs/heads/main $(git commit-tree -p main -m other main^{tree})"
        result = self.tdn("Add out", "--check", CHECK, steps=[f"{WORK}; {move}"])
        self.assert_exit(result, 1)
        self.assertIn("main moved", result.stderr)
        self.assertEqual(self.git("log", "-1", "--format=%s", "main"), "other")
        self.assertIn("status: active\n", self.read(".tildone/tasks/add-out.md"))
        self.assertFalse((self.repo / ".tildone/receipts").exists())

    def test_a_refused_closing_commit_leaves_the_card_open(self):
        self.hook("pre-commit", "test ! -d .tildone/receipts || { echo refused >&2; exit 1; }")
        result = self.tdn("Add out", "--check", CHECK, steps=[WORK])
        self.assert_exit(result, 1)
        self.assertIn("refused", result.stderr)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("status: active\n", self.read(".tildone/tasks/add-out.md"))

    def test_a_refused_close_puts_an_earlier_receipt_back(self):
        self.write(".tildone/tasks/mine.md", CARD.format(id="mine", status="open", deps=""))
        self.write(".tildone/receipts/mine.md", "earlier\n")
        self.git("add", ".")
        self.git("commit", "-qm", "docs: open a card again")
        self.hook("pre-commit", "! grep -q Rounds .tildone/receipts/mine.md")
        self.assert_exit(self.tdn("mine", steps=[WORK]), 1)
        self.assertEqual(self.read(".tildone/receipts/mine.md"), "earlier\n")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_failed_cleanup_still_says_the_work_was_delivered(self):
        self.hook("post-checkout", "test ! -d .tildone/receipts || { echo refused >&2; exit 1; }")
        result = self.tdn("Add out", "--check", CHECK, steps=[WORK])
        self.assert_exit(result, 2)
        self.assertIn("Done. main has the work", result.stdout)
        self.assertIn("refused", result.stderr)
        self.assertNotEqual(self.git("rev-parse", "main"), self.base)


class ReportingTest(RunTestCase):
    """What the checks show, and what is kept of it."""

    def test_the_end_of_a_failing_checks_output_is_shown_but_not_kept(self):
        check = "seq 1 12 | sed 's/^/line-/'; test -f out.txt"
        result = self.tdn(
            "Add out", "--check", check, "--check", "false", "--attempts", "1", steps=[WORK]
        )
        self.assert_exit(result, 1)
        before, rounds = result.stdout.split("Round 1", 1)
        shown = "".join(f"    line-{number}\n" for number in range(3, 13))
        self.assertIn(f"  exit 1: {check}\n{shown}  exit 1: false\n", before)
        self.assertNotIn("line-2\n", before)
        self.assertNotIn("line-", rounds.replace(check, ""))  # it passes after the work

        self.git("switch", "-q", "main")
        (self.temp / "calls").unlink()
        first = "echo x > a.txt; git add a.txt; git commit -qm 'feat: a'"
        result = self.tdn("Add out", "--check", check, steps=[first, WORK])
        self.assert_exit(result, 0)
        self.assertIn(shown, result.stdout.split("Round 1", 1)[1].split("Round 2", 1)[0])
        self.assertNotIn("line-", self.read(".tildone/receipts/add-out-2.md").replace(check, ""))

    def test_checks_that_already_passed_are_called_weak_evidence(self):
        weak = "every check already passed before any work, so these checks do not show"
        passes, fails = ("--check", "true"), ("--check", CHECK)
        for card, options, expected in [("add-out", passes + fails, False), ("add-more", passes, True)]:
            with self.subTest(card):
                title = card.replace("-", " ")
                work = f"{WORK} --allow-empty"
                result = self.tdn(title, *options, steps=[work])
                self.assert_done(result, card=card)
                self.assertEqual(weak in result.stdout, expected)
                self.assertEqual(weak in self.read(f".tildone/receipts/{card}.md"), expected)
                (self.temp / "calls").unlink()

    def test_untracked_files_made_by_a_check_are_not_the_agents(self):
        check = "echo x >> log.txt; test -f out.txt"
        result = self.tdn("Add out", "--check", check, steps=[WORK])
        self.assert_exit(result, 0)
        self.assertEqual(self.git("status", "--porcelain"), "?? log.txt")


class JudgingTest(RunTestCase):
    """tdn judges the work itself, whatever the agent says."""

    def test_a_failure_goes_back_to_the_same_session(self):
        first = "echo wrong > out.txt; git add out.txt; git commit -qm 'feat: try'"
        check = "cat out.txt; grep -q hello out.txt"
        result = self.tdn("Add out", "--check", check, steps=[first, WORK])
        self.assert_done(result)
        one, two = self.calls()
        session = one["args"][one["args"].index("--session-id") + 1]
        self.assertEqual(two["args"][two["args"].index("--resume") + 1], session)
        self.assertNotIn("--session-id", two["args"])
        for text in (check, "exit 1", "wrong"):
            self.assertIn(text, two["prompt"])
        self.assertIn("Rounds: 2", self.read(".tildone/receipts/add-out.md"))

    def test_a_claim_without_a_passing_check_stays_open(self):
        work = "date >> a.txt; git add a.txt; git commit -qm 'feat: a' --allow-empty"
        result = self.tdn("Add out", "--check", CHECK, steps=[work] * 3)
        self.assert_open(result)
        self.assertEqual(len(self.calls()), 3)
        self.assertIn(CHECK, result.stderr)

    def test_uncommitted_files_are_not_finished(self):
        result = self.tdn(
            "Add out", "--check", CHECK, "--attempts", "1", steps=[f"{WORK}; echo x > left.txt"]
        )
        self.assert_open(result)
        self.assertIn("left.txt", result.stderr)

    def test_no_commit_is_not_finished(self):
        result = self.tdn("Add out", "--check", "true", "--attempts", "1", steps=["true"])
        self.assert_open(result)
        self.assertIn("no new commit", result.stderr)

    def test_editing_the_card_is_not_finished(self):
        source = ".tildone/tasks/add-out.md"
        edit = f"sed -i.bak 's/^- .*/- true/; s/active/done/' {source}; rm {source}.bak"
        for name, step in {
            "left": f"{WORK}; {edit}",
            "committed": f"{edit}; git add .tildone; {WORK}",
            "agent error": f"{edit}; exit 3",
        }.items():
            with self.subTest(name):
                result = self.tdn("Add out", "--check", CHECK, "--attempts", "1", steps=[step])
                self.assert_open(result)
                self.assertIn(CHECK, self.read(".tildone/tasks/add-out.md"))
                if name != "agent error":
                    self.assertIn(".tildone/tasks/add-out.md", result.stderr)
                self.git("reset", "-q", "--hard")
                self.git("switch", "-q", "main")
                self.git("branch", "-D", "tdn/add-out")
                (self.temp / "calls").unlink()

    def test_committing_a_forged_receipt_is_not_finished(self):
        forged = ".tildone/receipts/other.md"
        forge = f"mkdir -p .tildone/receipts; echo forged > {forged}; git add {forged}"
        result = self.tdn("Add out", "--check", CHECK, "--attempts", "1", steps=[f"{forge}; {WORK}"])
        self.assert_exit(result, 1)
        self.assertIn(forged, result.stderr)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("branch", "--show-current"), "tdn/add-out")
        self.assertIn("status: active\n", self.read(".tildone/tasks/add-out.md"))
        self.assertFalse((self.repo / ".tildone/receipts/add-out.md").exists())

    def test_editing_a_private_card_is_not_finished(self):
        self.write(".git/info/exclude", ".tildone/\n")
        step = f"{WORK}; echo more >> .tildone/tasks/add-out.md"
        result = self.tdn("Add out", "--check", CHECK, "--attempts", "1", steps=[step])
        self.assert_open(result)
        self.assertIn(".tildone/tasks/add-out.md", result.stderr)

    def test_a_check_that_changes_tracked_files_is_not_finished(self):
        check = "test ! -f out.txt || echo x >> README"
        result = self.tdn("Add out", "--check", check, "--attempts", "1", steps=[WORK])
        self.assert_open(result)
        self.assertIn("README", result.stderr)

    def test_a_check_that_commits_is_not_finished(self):
        check = "test ! -f out.txt || git commit -q --allow-empty -m x"
        result = self.tdn("Add out", "--check", check, "--attempts", "1", steps=[WORK])
        self.assert_open(result)
        self.assertIn("moved HEAD", result.stderr)


class RulesTest(RunTestCase):
    """The agent works under TilDone's rules, in every round."""

    def test_the_agents_settings_block_an_unbounded_wait(self):
        self.tdn("Add out", "--check", CHECK, "--attempts", "2", steps=["true"] * 2)
        calls = self.calls()
        self.assertEqual(len(calls), 2)
        for call in calls:
            settings = json.loads(call["args"][call["args"].index("--settings") + 1])
            (entry,) = settings["hooks"]["PreToolUse"]
            (hook,) = entry["hooks"]
            self.assertEqual((entry["matcher"], hook["type"]), ("Bash", "command"))
            for command, denied in (("while true; do sleep 1; done", True), ("sleep 1", False)):
                result = subprocess.run(
                    hook["command"], shell=True, cwd=self.repo, env=self.env, text=True,
                    input=json.dumps({"tool_input": {"command": command}, "cwd": str(self.repo)}), capture_output=True,
                )
                self.assert_exit(result, 0)
                self.assertEqual('"permissionDecision": "deny"' in result.stdout, denied)

    def test_the_hook_runs_from_a_path_with_spaces(self):
        copy = self.temp / "a copy's place"
        shutil.copytree(ROOT / "tildone", copy / "tildone")
        self.env["PYTHONPATH"] = str(copy)
        self.test_the_agents_settings_block_an_unbounded_wait()
        settings = json.loads(self.calls()[0]["args"][-1])
        command = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertIn(str(copy / "tildone/hook.py"), shlex.split(command))


class StoppingTest(RunTestCase):
    """Errors, time limits and interrupts stop the run and everything it started."""

    def test_a_hanging_check_times_out_with_its_children(self):
        pid = self.temp / "pid"
        check = f"test ! -f out.txt || {{ sleep 30 & echo $! > {shlex.quote(str(pid))}; wait; }}"
        result = self.tdn(
            "Add out", "--check", check, "--attempts", "1", "--check-timeout", "1", steps=[WORK]
        )
        self.assert_open(result)
        self.assertIn("timed out after 1s", result.stderr)
        self.assert_dies(pid)

    def test_a_background_child_of_a_passing_check_dies(self):
        pid = self.temp / "pid"
        check = f"test -f out.txt && {{ sleep 30 & echo $! > {shlex.quote(str(pid))}; }}"
        self.assert_done(self.tdn("Add out", "--check", check, steps=[WORK]))
        self.assert_dies(pid)

    def test_an_agent_error_stops_at_once(self):
        steps = {
            "exit code": "echo 'no credit left' >&2; exit 1",
            "is_error": """echo '{"is_error": true, "result": "no credit left"}'""",
            "not JSON": "echo no credit left",
        }
        for name, step in steps.items():
            with self.subTest(name):
                result = self.tdn("Add out", "--check", CHECK, steps=[step])
                self.assert_open(result)
                self.assertIn("no credit left", result.stderr)
                self.assertEqual(len(self.calls()), 1)
                self.git("switch", "-q", "main")
                self.git("branch", "-D", "tdn/add-out")
                (self.temp / "calls").unlink()

    def test_an_agent_timeout_stops_at_once(self):
        result = self.tdn("Add out", "--check", CHECK, "--agent-timeout", "1", steps=["sleep 30"])
        self.assert_open(result)
        self.assertIn("timed out after 1s", result.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_leaving_the_branch_stops_at_once(self):
        result = self.tdn("Add out", "--check", CHECK, steps=["git switch -q main"])
        self.assert_exit(result, 1)
        self.assertIn("left tdn/add-out", result.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_an_interrupt_kills_the_agent(self):
        for number in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(number):
                pid = self.temp / f"pid-{number}"
                name = shlex.quote(str(pid))
                step = f"echo $$ > {name}.new; mv {name}.new {name}; exec sleep 30"
                command = self.command(f"Add {int(number)}", "--check", CHECK, steps=[step])
                process = subprocess.Popen(
                    command, cwd=self.repo, env=self.env,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                )
                self.wait_for(pid.exists, "the agent")
                process.send_signal(number)
                output, _ = process.communicate(timeout=20)
                self.assertEqual(process.returncode, 130)
                self.assertIn(f"tdn resume add-{int(number)}", output)
                self.assert_dies(pid)
                self.git("switch", "-q", "main")
                (self.temp / "calls").unlink()


class StartingTest(RunTestCase):
    """What stops a run before it costs anything."""

    def test_a_second_run_in_the_same_working_tree_is_refused(self):
        go = self.temp / "go"
        step = f"while [ ! -f {shlex.quote(str(go))} ]; do sleep 0.05; done; {WORK}"
        command = self.command("Add out", "--check", CHECK, steps=[step])
        first = subprocess.Popen(command, cwd=self.repo, env=self.env, stdout=subprocess.DEVNULL)
        self.wait_for(self.calls, "the agent")
        for verb, args in (("run", ("Add more", "--check", CHECK)), ("resume", ())):
            with self.subTest(verb):
                result = self.tdn(*args, steps=[step], verb=verb)
                self.assert_exit(result, 2)
                self.assertIn(str(self.repo / ".git/tildone/lock"), result.stderr)
        self.assertEqual(len(self.calls()), 1)
        go.touch()
        self.assertEqual(first.wait(timeout=20), 0)

    def test_an_empty_request_is_refused(self):
        self.assert_refused(self.tdn(" ", steps=["true"]), "empty")

    def test_a_dirty_tree_is_refused(self):
        self.write("notes.txt", "mine\n")
        self.assert_refused(self.tdn("Add out", "--check", CHECK, steps=[WORK]), "notes.txt")

    def test_a_place_without_a_branch_to_deliver_to_is_refused(self):
        self.git("switch", "-q", "--detach")
        self.assert_refused(self.tdn("Add out", "--check", CHECK, steps=[WORK]), "detached")
        self.git("switch", "-q", "main")
        self.assert_refused(
            self.tdn("Add out", "--check", CHECK, steps=[WORK], cwd=self.temp), "not a git repository"
        )
        empty = self.temp / "empty"
        empty.mkdir()
        self.git("init", "-q", str(empty))
        self.assert_refused(self.tdn("Add out", "--check", CHECK, steps=[WORK], cwd=empty), "no commits")

    def test_a_task_branch_is_refused_as_the_target(self):
        self.git("switch", "-q", "-c", "tdn/earlier")
        result = self.tdn("Add out", "--check", CHECK, steps=[WORK])
        self.assert_exit(result, 2)
        self.assertIn("tdn/earlier is a task branch", result.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("branch", "--format=%(refname:short)"), "main\ntdn/earlier")
        self.assertEqual(self.git("branch", "--show-current"), "tdn/earlier")
        self.assertEqual(self.git("status", "--porcelain", "--ignored"), "")

    def test_an_id_without_a_card_is_refused(self):
        for options in ((), ("--check", CHECK)):
            with self.subTest(options):
                result = self.tdn("fix-logn", *options, steps=[WORK, WORK], stdin="y\n")
                self.assert_refused(result, "no card .tildone/tasks/fix-logn.md")
                self.assertIn("more than one word", result.stderr)
                self.assertEqual(self.git("branch", "--show-current"), "main")
                self.assertEqual(self.git("status", "--porcelain", "--ignored"), "")

    def test_a_missing_agent_is_refused(self):
        only_git = self.temp / "only-git"
        only_git.mkdir()
        (only_git / "git").symlink_to(shutil.which("git"))
        self.env["PATH"] = str(only_git)
        self.assert_refused(self.tdn("Add out", "--check", CHECK), "claude")

    def test_a_check_that_changes_tracked_files_before_work_is_refused(self):
        result = self.tdn("Add out", "--check", "echo x >> README", steps=[WORK])
        self.assert_refused(result, "README")

    def test_numbers_must_be_positive(self):
        for option in ("--attempts", "--agent-timeout", "--check-timeout"):
            with self.subTest(option):
                result = self.tdn("Add out", "--check", CHECK, option, "0", steps=[WORK])
                self.assert_refused(result, option)

    def test_half_private_files_are_refused(self):
        self.write(".git/info/exclude", ".tildone/receipts/\n")
        self.assert_refused(self.tdn("Add out", "--check", CHECK, steps=[WORK]), "ignore")


class IntakeTest(RunTestCase):
    """Proposed checks, existing cards and new ids."""

    def test_a_proposed_check_runs_only_when_accepted(self):
        proof = self.temp / "ran"
        check = f"touch {shlex.quote(str(proof))}; test -f out.txt"
        reply = json.dumps({"is_error": False, "structured_output": {"checks": [check]}})
        propose = f"printf '%s' {shlex.quote(reply)}"
        for stdin in ("n\n", ""):
            with self.subTest(stdin):
                result = self.tdn("Add out", steps=[propose], stdin=stdin)
                self.assert_refused(result, "--check", calls=1)
                self.assertIn(check, result.stdout)
                self.assertFalse(proof.exists())
                self.assertFalse((self.repo / ".tildone").exists())
                (self.temp / "calls").unlink()
        self.assert_done(self.tdn("Add out", steps=[propose, WORK], stdin="y\n"))
        args = self.calls()[0]["args"]
        self.assertEqual(args[args.index("--tools") + 1], "Read,Glob,Grep")
        self.assertIn(check, self.read(".tildone/tasks/add-out.md"))

    def test_the_agent_is_told_what_a_usable_check_is(self):
        self.tdn("Add out", steps=["true"])
        (call,) = self.calls()
        schema = json.loads(call["args"][call["args"].index("--json-schema") + 1])
        # fullmatch, because Python's `$` also matches before a final newline and ECMAScript's does not.
        pattern = re.compile(schema["properties"]["checks"]["items"]["pattern"])
        for check in ("python3 -m unittest", """test -f "a b" && grep -q 'x' "a b\"""", "x"):
            with self.subTest(check):
                self.assertTrue(pattern.fullmatch(check))
        for check in ('python3 -c "a\nb"', "true\n", "\ntrue", "a\tb", "a\u001bb", "a\u0085b", "  ", ""):
            with self.subTest(ascii(check)):
                self.assertFalse(pattern.fullmatch(check))
        self.assertIn("inline scripts", call["prompt"])

    def test_a_proposal_that_could_hide_text_is_refused(self):
        reply = json.dumps({"structured_output": {"checks": ["true \u001b[2K"]}})
        result = self.tdn("Add out", steps=[f"printf '%s' {shlex.quote(reply)}"], stdin="y\n")
        self.assert_refused(result, "unusable checks", calls=1)

    def test_an_existing_card_runs_by_id(self):
        self.write(".tildone/tasks/first.md", CARD.format(id="first", status="done", deps=""))
        self.write(".tildone/tasks/mine.md", CARD.format(id="mine", status="open", deps="\n- first"))
        self.git("add", ".")
        self.git("commit", "-qm", "docs: add cards")
        self.assert_done(self.tdn("mine", steps=[WORK]), card="mine")
        self.assertIn("Add out, please.", self.calls()[0]["prompt"])

    def test_an_existing_card_that_cannot_run_is_refused(self):
        cards = {
            "active": CARD.format(id="active", status="active", deps=""),
            "waiting": CARD.format(id="waiting", status="open", deps="\n- active"),
            "orphan": CARD.format(id="orphan", status="open", deps="\n- nowhere"),
            "misnamed": CARD.format(id="other", status="open", deps=""),
            "ready": CARD.format(id="ready", status="open", deps=""),
        }
        for name, text in cards.items():
            self.write(f".tildone/tasks/{name}.md", text)
        for name, message in {
            "active": "status is active", "waiting": "waiting: depends on active, which is active",
            "orphan": "orphan: depends on nowhere", "misnamed": "id",
        }.items():
            with self.subTest(name):
                self.assert_refused(self.tdn(name, steps=[WORK]), message)
        self.assert_refused(self.tdn("ready", "--check", "true", steps=[WORK]), "--check")

    def test_an_active_card_without_a_branch_is_not_sent_to_resume(self):
        self.write(".tildone/tasks/mine.md", CARD.format(id="mine", status="active", deps=""))
        result = self.tdn("mine", steps=[WORK])
        self.assert_refused(result, "set its status back to open in .tildone/tasks/mine.md")
        self.assertNotIn("tdn resume", result.stderr)  # it would find nothing to resume
        self.assert_refused(self.resume("mine"), "no saved state")

    def test_a_new_card_avoids_taken_names(self):
        self.write(".tildone/tasks/add-out.md", CARD.format(id="add-out", status="done", deps=""))
        self.git("add", ".")
        self.git("commit", "-qm", "docs: add a card")
        self.git("branch", "tdn/add-out-2")
        result = self.tdn("Add out", "--check", CHECK, steps=[WORK])
        self.assert_exit(result, 0)
        self.assertIn("status: done\n", self.read(".tildone/tasks/add-out-3.md"))


if __name__ == "__main__":
    unittest.main()
