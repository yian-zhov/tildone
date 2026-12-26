import json
import shlex
import shutil
import subprocess
import unittest

from tests.support import CARD, CHECK, KILL_TDN, WORK, RunTestCase

LOOP = "until test -f done.txt; do sleep 5; done"
PUSH = "git push origin docs"


class ValuesTest(RunTestCase):
    """Which value wins, and what it changes."""

    def test_the_project_wins_over_the_user_and_the_command_line_over_both(self):
        cases = [
            ({"attempts": 1}, None, (), 1),
            ({"attempts": 1}, {"attempts": 2}, (), 2),
            ({"attempts": 1}, {"attempts": 3}, ("--attempts", "2"), 2),
        ]
        for user, project, options, rounds in cases:
            with self.subTest(rounds=rounds, options=options):
                self.configure(user, project)
                result = self.tdn("Add out", "--check", CHECK, *options, steps=["true"] * 4)
                self.assert_exit(result, 1)
                self.assertEqual(len(self.calls()), rounds)
                self.git("switch", "-q", "main")
                self.git("branch", "-D", "tdn/add-out")
                (self.temp / "calls").unlink()

    def test_the_time_limits(self):
        self.configure({"agent_timeout": 1}, {"check_timeout": 1})
        result = self.tdn("Add out", "--check", "sleep 30", steps=["sleep 30"])
        self.assert_open(result)
        self.assertIn("timed out after 1s: sleep 30", result.stdout)
        self.assertIn("timed out after 1s", result.stderr)

    def test_resume_reads_the_limits_too(self):
        self.assert_exit(self.tdn("Add out", "--check", CHECK, "--attempts", "1", steps=["true"]), 1)
        self.configure({"attempts": 2})
        self.assert_exit(self.resume(steps=["true"] * 3), 1)
        self.assertEqual(len(self.calls()), 3)

    def test_without_xdg_config_home_the_user_file_is_in_the_home_directory(self):
        self.env["HOME"] = str(self.temp)
        for value in (None, ""):
            with self.subTest(value):
                self.env.pop("XDG_CONFIG_HOME", None)
                if value is not None:
                    self.env["XDG_CONFIG_HOME"] = value
                path = self.temp / ".config/tildone/config.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('{"attempts": 0}')
                self.assert_refused(self.tdn("Add out", "--check", CHECK), str(path))

    def test_project_checks_are_added_to_the_ones_given(self):
        self.configure(project={"checks": ["true", CHECK]})
        result = self.tdn("Add out", "--check", CHECK, "--check", "test -d .", steps=[WORK])
        self.assert_exit(result, 0)
        self.assertIn(
            f"done_when:\n- true\n- {CHECK}\n- test -d .\n---", self.read(".tildone/tasks/add-out.md")
        )
        # The project file was never committed, and that is not the agent's doing.
        self.assertEqual(self.git("status", "--porcelain"), "?? .tildone/config.json")

    def test_project_checks_are_enough(self):
        self.configure(project={"checks": [CHECK]})
        self.assert_exit(self.tdn("Add out", steps=[WORK]), 0)
        self.assertEqual(len(self.calls()), 1)

    def test_an_existing_card_keeps_its_own_checks(self):
        self.write(".tildone/tasks/mine.md", CARD.format(id="mine", status="open", deps=""))
        self.configure(project={"checks": ["false"]})
        self.git("add", ".")
        self.git("commit", "-qm", "docs: add a card")
        self.assert_done(self.tdn("mine", steps=[WORK]), card="mine")


class AgentChangesTest(RunTestCase):
    """An agent that changes the project file neither gains from it nor finishes."""

    def test_a_changed_project_file_is_not_finished(self):
        change = """echo '{"rules": {"unbounded-wait": false}, "attempts": 1}' > .tildone/config.json"""
        for name in ("untracked", "private", "tracked"):
            with self.subTest(name):
                shutil.rmtree(self.repo / ".tildone", ignore_errors=True)
                self.write(".git/info/exclude", ".tildone/\n" if name == "private" else "")
                self.configure(project={"attempts": 2})
                if name == "tracked":
                    self.git("add", ".tildone/config.json")
                    self.git("commit", "-qm", "chore: configure")
                    self.base = self.git("rev-parse", "main")
                result = self.tdn("Add out", "--check", CHECK, steps=[f"{WORK}; {change}", "true"])
                self.assert_exit(result, 1)
                self.assertIn(".tildone/config.json was changed", result.stderr)
                self.assertEqual(self.git("rev-parse", "main"), self.base)
                self.assertEqual(self.settings(0)["hooks"], self.settings(1)["hooks"])
                self.git("reset", "-q", "--hard")
                self.git("switch", "-q", "main")
                self.git("branch", "-D", "tdn/add-out")
                (self.temp / "calls").unlink()

    def test_putting_it_back_is_enough(self):
        self.configure(project={"attempts": 2})
        file = ".tildone/config.json"
        steps = [f"{WORK}; cp {file} .git/saved; echo x > {file}", f"cp .git/saved {file}"]
        self.assert_exit(self.tdn("Add out", "--check", CHECK, steps=steps), 0)


class ConfiguredRulesTest(RunTestCase):
    def finish(self, user=None, project=None):
        """Finish a task; return the hook commands the agent got and the rule lines of the receipt."""
        self.configure(user, project)
        self.assert_exit(self.tdn("Add out", "--check", CHECK, steps=[WORK]), 0)
        commands = [
            hook["command"]
            for entry in self.settings()["hooks"]["PreToolUse"]
            for hook in entry["hooks"]
            if (entry["matcher"], hook["type"]) == ("Bash", "command")
        ]
        receipt = self.read(".tildone/receipts/add-out.md")
        return commands, [line for line in receipt.splitlines() if line.startswith("- Rules")]

    def denial(self, command, tried=LOOP):
        result = subprocess.run(
            command, shell=True, cwd=self.repo, env=self.env, capture_output=True, text=True,
            input=json.dumps({"tool_input": {"command": tried}, "cwd": str(self.repo)}),
        )
        self.assert_exit(result, 0)
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecisionReason"]

    def test_a_built_in_rule_turned_off(self):
        commands, lines = self.finish({"rules": {"unbounded-wait": False}})
        self.assertIn("TilDone rule unapproved-outbound", self.denial(*commands, tried=f"{LOOP}; {PUSH}"))
        self.assertNotIn("unbounded-wait", self.denial(*commands, tried=f"{LOOP}; {PUSH}"))
        self.assertEqual(lines, ["- Rules: unapproved-outbound", "- Rules turned off: unbounded-wait"])

    def test_every_built_in_rule_turned_off(self):
        commands, lines = self.finish({"rules": {"unbounded-wait": False, "unapproved-outbound": False}})
        self.assertEqual(commands, [])
        self.assertEqual(lines, ["- Rules: none", "- Rules turned off: unbounded-wait, unapproved-outbound"])

    def test_the_project_turns_a_rule_on_again(self):
        commands, lines = self.finish(
            {"rules": {"unbounded-wait": False}}, {"rules": {"unbounded-wait": True}}
        )
        self.assertIn("TilDone rule unbounded-wait", self.denial(*commands))
        self.assertEqual(lines, ["- Rules: unbounded-wait, unapproved-outbound"])

    def test_the_project_turns_the_outbound_rule_on_again(self):
        commands, lines = self.finish(
            {"rules": {"unapproved-outbound": False}}, {"rules": {"unapproved-outbound": True}}
        )
        self.assertIn("TilDone rule unapproved-outbound", self.denial(*commands, tried=PUSH))
        self.assertEqual(lines, ["- Rules: unbounded-wait, unapproved-outbound"])

    def test_a_message_of_ones_own(self):
        message = "It's \"endless\": {loop}\nUse ${LIMIT} or {}, $(date), caf\u00e9."
        commands, lines = self.finish(
            {"rules": {"unbounded-wait": {"message": message}}}, {"rules": {"unbounded-wait": True}}
        )
        self.assertEqual(self.denial(*commands), message.replace("{loop}", LOOP))
        self.assertEqual(lines, ["- Rules: unbounded-wait, unapproved-outbound"])

    def test_a_message_of_ones_own_for_the_outbound_rule(self):
        message = "Not {command}, {loop}."
        commands, _ = self.finish({"rules": {"unapproved-outbound": {"message": message}}})
        self.assertEqual(self.denial(*commands, tried=f"make; {PUSH}"), f"Not {PUSH}, {{loop}}.")

    def test_an_added_rule(self):
        command = f"{shlex.quote(str(self.temp / 'my rule'))} --strict"
        commands, lines = self.finish({"rules": {"mine": {"command": command}}})
        self.assertEqual(commands[1:], [command])
        self.assertIn("TilDone rule unbounded-wait", self.denial(commands[0]))
        self.assertEqual(lines, ["- Rules: unbounded-wait, unapproved-outbound, mine"])


class ResumedConfigTest(RunTestCase):
    """A task keeps the project file it started with; the user file is read again."""

    def test_an_agent_cannot_change_the_rules_of_a_resumed_task(self):
        self.write(".git/info/exclude", ".tildone/\n")
        off = """echo '{"rules": {"unbounded-wait": false}}' > .tildone/config.json"""
        for project in (None, {"attempts": 2}):
            with self.subTest(project):
                self.configure(project=project)
                result = self.tdn("Add out", "--check", CHECK, steps=[f"{off}; {KILL_TDN}"])
                self.assertEqual(result.returncode, -9, result.stderr)
                self.wait_for(self.unlocked, "the agent to end")
                self.assert_done(self.resume(steps=[WORK]))
                self.assertEqual(self.settings(1)["hooks"], self.settings(0)["hooks"])
                receipt = self.read(".tildone/receipts/add-out.md")
                self.assertIn("- Rules: unbounded-wait, unapproved-outbound\n- Fin", receipt)
                self.git("reset", "-q", "--hard", self.base)
                shutil.rmtree(self.repo / ".tildone")
                (self.temp / "calls").unlink()

    def test_the_user_can_turn_a_rule_off_for_a_resumed_task(self):
        self.assert_exit(self.tdn("Add out", "--check", CHECK, "--attempts", "1", steps=["true"]), 1)
        self.configure({"rules": {"unbounded-wait": False}})
        self.assert_done(self.resume(steps=[WORK]))
        self.assertIn("unbounded-wait", json.dumps(self.settings(0)["hooks"]))
        self.assertNotIn("unbounded-wait", json.dumps(self.settings(1)["hooks"]))
        self.assertIn("- Rules turned off: unbounded-wait\n", self.read(".tildone/receipts/add-out.md"))

    def test_the_users_own_edit_of_the_project_file_is_left_alone(self):
        self.configure(project={"attempts": 1})
        self.assert_exit(self.tdn("Add out", "--check", CHECK, steps=["true"]), 1)
        self.configure(project={"attempts": 2})
        result = self.resume(steps=[WORK])
        self.assert_exit(result, 0)
        self.assertIn("Round 1 of 1", result.stdout)
        self.assertEqual(json.loads(self.read(".tildone/config.json")), {"attempts": 2})


class InvalidTest(RunTestCase):
    """Nothing starts with a configuration that cannot be used."""

    def assert_invalid(self, cases, name):
        for value, key in cases:
            with self.subTest(value):
                self.configure(**{name: value})
                path = getattr(self, f"{name}_file")
                result = self.tdn("Add out", "--check", CHECK, steps=[WORK])
                self.assert_refused(result, f"{path if name == 'user' else '.tildone/config.json'}: {key}")

    def test_the_user_file(self):
        self.assert_invalid([
            ({"checks": ["true"]}, "checks"),
            ({"rules": {"unbounded-wait": {"command": "true"}}}, "rules.unbounded-wait"),
            ({"rules": {"My rule": {"command": "true"}}}, "rules.My rule"),
            ({"rules": {"mine": {"command": " "}}}, "rules.mine.command"),
            ({"rules": {"mine": {"command": ["true"]}}}, "rules.mine.command"),
            ({"rules": {"mine": False}}, "rules.mine"),
            ({"rules": {"unapproved-outbound": {"message": "Not {loop}."}}}, "rules.unapproved-outbound.message"),
            ({"allow": PUSH}, "allow"),
            ({"allow": [1]}, "allow"),
            ({"allow": [" "]}, "allow"),
            ({"allow": ["git push origin *"]}, "allow"),
            ({"allow": ["git push\ngit push"]}, "allow"),
        ], "user")

    def test_the_project_file(self):
        self.assert_invalid([
            ("{", ""),
            ('{"attempts": 1, "attempts": 2}', "attempts"),
            ('{"rules": {"unbounded-wait": true, "unbounded-wait": false}}', "unbounded-wait"),
            ([], ""),
            ({"attempt": 1}, "attempt"),
            ({"attempts": 0}, "attempts"),
            ({"agent_timeout": True}, "agent_timeout"),
            ({"check_timeout": "5"}, "check_timeout"),
            ({"checks": "true"}, "checks"),
            ({"checks": [1]}, "checks"),
            ({"checks": ["true\nfalse"]}, "checks"),
            ({"checks": [""]}, "checks"),
            ({"allow": [PUSH]}, "allow"),
            ({"allow": []}, "allow"),
        ], "project")

    def test_the_rules_of_the_project_file(self):
        self.assert_invalid([
            ({"rules": ["unbounded-wait"]}, "rules"),
            ({"rules": {"mine": {"command": "true"}}}, "rules.mine"),
            ({"rules": {"mine": False}}, "rules.mine"),
            ({"rules": {"unbounded-wait": None}}, "rules.unbounded-wait"),
            ({"rules": {"unbounded-wait": {}}}, "rules.unbounded-wait"),
            ({"rules": {"unbounded-wait": {"text": "{loop}"}}}, "rules.unbounded-wait.text"),
            ({"rules": {"unbounded-wait": {"message": "Stop."}}}, "rules.unbounded-wait.message"),
            ({"rules": {"unbounded-wait": {"message": 1}}}, "rules.unbounded-wait.message"),
            ({"rules": {"unapproved-outbound": False}}, "rules.unapproved-outbound"),
        ], "project")

    def test_the_project_file_holds_only_built_in_rules(self):
        for setting in (True, False, {"message": "{loop}"}, {"command": "true"}):
            with self.subTest(setting):
                self.configure({"rules": {"mine": {"command": "true"}}}, {"rules": {"mine": setting}})
                self.assert_refused(
                    self.tdn("Add out", "--check", CHECK),
                    ".tildone/config.json: rules.mine: a project file may name only built-in rules",
                )

    def test_a_relative_xdg_config_home(self):
        self.env["XDG_CONFIG_HOME"] = "config"
        self.assert_refused(self.tdn("Add out", "--check", CHECK), "XDG_CONFIG_HOME")


if __name__ == "__main__":
    unittest.main()
