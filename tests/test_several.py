import json
import shlex
import signal
import subprocess
import unittest

from tests.support import CHECK, WORK, ListTestCase, work_on

NO_LIST = "No list is saved; to try again, give the same command."


class BeforeTheFirstCardTest(ListTestCase):
    """The whole list is judged before anything runs."""

    def test_the_conditions_are_checked_in_this_order(self):
        self.card("a", "c")
        self.card("b", status="blocked")
        self.card("c", "a", "outside")
        self.card("outside")
        self.write("notes.txt", "mine\n")
        self.write(".git/tildone/list", json.dumps({"cards": ["x", "y"], "target": "main", "known": []}))
        args = ["a", "c", "b", "b", "csv", "--check", "true"]

        def refused(message, repair):
            with self.subTest(message):
                self.assert_refused(self.tdn(*args), message)
            repair()

        refused("notes.txt", (self.repo / "notes.txt").unlink)
        refused("'csv' is not the id of a card", lambda: args.remove("csv"))
        refused("an earlier list is not finished: x, y", self.list_file().unlink)
        refused("drop --check", lambda: args.__delitem__(slice(4, 6)))
        refused("b is given twice", args.pop)
        refused("b: status is blocked", lambda: self.card("b"))
        refused("c: depends on outside, which is open", lambda: self.card("outside", status="done"))
        refused("a -> c -> a", lambda: self.card("c"))
        self.assert_finished(self.tdn(*args, steps=[work_on("c"), work_on("a"), work_on("b")]), "c", "a", "b")

    def test_a_description_without_quotes_is_explained(self):
        self.card("add")
        for args in (("add", "csv", "export"), ("add", "Csv"), ("add", "../add")):
            with self.subTest(args):
                result = self.tdn(*args)
                self.assert_not_started(result, repr(args[1]))
                self.assertIn("Put quotes around a description", result.stderr)

    def test_a_card_that_cannot_be_read_is_named(self):
        self.card("a")
        self.write(".tildone/tasks/b.md", "no fields\n")
        self.assert_not_started(self.tdn("a", "b"), ".tildone/tasks/b.md: the card must start with")

    def test_a_card_that_cannot_run_is_refused_before_any_check(self):
        ran = self.temp / "ran"
        self.card("a", check=f"touch {shlex.quote(str(ran))}")
        for status, message in {
            "active": "set its status back to open in .tildone/tasks/b.md",
            "blocked": "b: status is blocked", "done": "b: status is done",
        }.items():
            with self.subTest(status):
                self.card("b", status=status)
                self.assert_not_started(self.tdn("a", "b"), message)
        self.card("b")
        with self.subTest("half private"):
            self.write(".git/info/exclude", ".tildone/receipts/b.md\n")
            self.assert_not_started(self.tdn("a", "b"), "Git must ignore")
            self.write(".git/info/exclude", "")
        with self.subTest("branch"):
            self.git("branch", "tdn/b")
            result = self.tdn("a", "b")
            self.assert_exit(result, 2)
            self.assertIn("branch tdn/b already exists", result.stderr)
            self.assertFalse(self.list_file().exists())
        self.assertFalse(ran.exists())

    def test_a_dependency_that_is_not_listed_must_be_done(self):
        self.card("a")
        for name, status in {"open": "open", "active": "active", "blocked": "blocked"}.items():
            with self.subTest(status):
                self.card(name, status=status)
                self.card("b", name)
                self.assert_not_started(self.tdn("a", "b"), f"b: depends on {name}, which is {status}")
        self.card("b", "nowhere")
        self.assert_not_started(self.tdn("a", "b"), "b: depends on nowhere")

    def test_cards_that_wait_for_each_other_are_shown_as_a_circle(self):
        for cards, circle in (
            ({"a": "c", "b": None, "c": "a"}, "a -> c -> a"),
            ({"a": "a", "b": None}, "a -> a"),
            ({"a": "b", "b": "c", "c": "d", "d": "b"}, "b -> c -> d -> b"),  # a only waits for them
        ):
            with self.subTest(circle):
                for name, dep in cards.items():
                    self.card(name, *([dep] if dep else []))
                result = self.tdn(*cards)
                self.assert_not_started(result, f"wait for each other: {circle}\n")

    def test_a_task_branch_is_refused_as_the_target(self):
        self.card("a")
        self.card("b")
        self.git("switch", "-q", "-c", "tdn/earlier")
        result = self.tdn("a", "b")
        self.assert_exit(result, 2)
        self.assertIn("tdn/earlier is a task branch", result.stderr)
        self.assertEqual(self.calls(), [])


class OrderTest(ListTestCase):
    """Dependencies decide the order, and then the order in which the ids were given."""

    def test_the_order_is_printed_before_the_first_card(self):
        # The first card cannot start, so each case stops right after its order.
        for names, deps, order in (
            ("a b c", {}, "a, b, c"),
            ("c b a", {}, "c, b, a"),
            ("a b c", {"a": "c"}, "b, c, a"),
            ("a b c", {"a": "b", "b": "c"}, "c, b, a"),
            ("a b c d", {"b": "d"}, "a, c, d, b"),
            ("a b c d", {"a": "bc", "b": "d", "c": "d"}, "d, b, c, a"),
        ):
            with self.subTest(names=names, deps=deps):
                for name in names.split():
                    self.card(name, *deps.get(name, ""), check="echo x >> README")
                result = self.tdn(*names.split())
                self.assert_not_started(result, "README")
                self.assertIn(f": {order}.", result.stdout.splitlines()[0])
                self.git("checkout", "-q", "README")

    def test_each_card_starts_from_the_work_before_it(self):
        self.card("a", "c")
        self.card("b")
        self.card("c")
        self.commit_cards()
        # Each step also needs the files of the cards before it.
        steps = [work_on("b"), f"test -f b.txt && {work_on('c')}", f"test -f c.txt && {work_on('a')}"]
        self.assert_finished(self.tdn("a", "b", "c", steps=steps), "b", "c", "a")
        self.assertEqual(self.closed(), ["b", "c", "a"])
        self.assertEqual(self.git("status", "--porcelain"), "")
        commits = self.commits()
        for name, base in {
            "b": self.base, "c": commits["chore: close task b"], "a": commits["chore: close task c"]
        }.items():
            self.assertIn(f"- Base commit: {base}\n", self.read(f".tildone/receipts/{name}.md"))

    def test_private_cards_stay_out_of_history(self):
        self.make_private()
        self.card("a", "b")
        self.card("b")
        self.assert_finished(self.tdn("a", "b", steps=[work_on("b"), work_on("a")]), "b", "a")
        self.assertEqual(self.git("log", "--all", "--format=%H", "--", ".tildone"), "")
        self.assertEqual(list(self.commits()), ["feat: a", "feat: b", "chore: start"])

    def test_a_private_card_that_is_done_is_reported_while_another_one_is_open(self):
        self.make_private()
        for name in ("a", "b"):
            self.card(name)
        result = self.tdn("a", "b", "--attempts", "1", steps=[work_on("a"), "true"])
        self.assert_stopped(result, 1, "Stopped at b. Done: a. Left: none.", branch="tdn/b")

    def test_a_card_that_is_not_committed_enters_history_with_its_own_task(self):
        for name in ("a", "b", "list"):  # the names of the files that tdn saves are ids like any other
            self.card(name)
        steps = [work_on("a"), work_on("b"), work_on("list")]
        self.assert_finished(self.tdn("a", "b", "list", steps=steps), "a", "b", "list")
        self.assertEqual(
            self.git("log", "--format=%s", "--", ".tildone/tasks/b.md").splitlines(),
            ["chore: close task b", "chore: start task b"],
        )

    def test_limits_apply_to_every_card_wherever_the_ids_are(self):
        self.card("a")
        self.card("b")
        result = self.tdn("a", "--attempts", "1", "b", steps=[work_on("a"), "true"])
        self.assert_stopped(result, 1, "Stopped at b. Done: a. Left: none.", branch="tdn/b")
        self.assertIn("Round 1 of 1", result.stdout.split("Task b,")[1])

    def test_ids_on_both_sides_of_a_check_are_still_a_list(self):
        self.card("a")
        self.card("b")
        self.assert_not_started(self.tdn("a", "--check", "true", "b"), "drop --check")
        self.assert_not_started(self.tdn("a", "b", "--checks"), "unrecognized arguments: --checks")

    def test_the_configuration_is_read_again_for_each_card(self):
        self.card("a")
        self.card("b")
        on_main = 'test "$(git branch --show-current)" = main && test -f a.txt'
        self.hook("post-checkout", f"if {on_main}; then echo '{{\"attempts\": 1}}' > .tildone/config.json; fi")
        result = self.tdn("a", "b", steps=["true", work_on("a"), "true"])
        self.assert_stopped(result, 1, "Stopped at b. Done: a. Left: none.", branch="tdn/b")
        self.assertIn("Round 2 of 3", result.stdout)
        self.assertIn("Round 1 of 1", result.stdout)


class StoppingTest(ListTestCase):
    """The first card that is not finished stops the list."""

    def setUp(self):
        super().setUp()
        for name in ("a", "b", "c"):
            self.card(name)
        self.commit_cards()

    def test_failed_work_keeps_what_is_delivered(self):
        result = self.tdn("a", "b", "c", "--attempts", "1", steps=[work_on("a"), "true"])
        self.assert_stopped(result, 1, "Stopped at b. Done: a. Left: c.", branch="tdn/b")
        self.assertIn("status: active\n", self.read(".tildone/tasks/b.md"))
        self.assertEqual(self.closed(), ["a"])
        self.assertEqual(self.git("branch", "--list", "tdn/*", "--format=%(refname:short)"), "tdn/b")
        self.assertEqual(self.states(), ["b.json"])
        self.assertEqual({name: value for name, value in self.saved_list().items() if value is not None}, {
            "cards": ["a", "b", "c"], "target": "main", "known": [],
        })
        self.assertIn("To continue: tdn resume b", result.stderr)
        self.assertNotIn("tdn resume", result.stdout)  # once is enough

    def test_a_card_that_cannot_start_leaves_the_target_checked_out(self):
        self.card("b", check="test ! -f a.txt || echo x >> README")
        self.commit_cards()
        result = self.tdn("a", "b", "c", steps=[work_on("a")])
        self.assert_stopped(result, 2, "Stopped at b. Done: a. Left: c.")
        self.assertIn("the checks change tracked files:\n  README", result.stderr)
        self.assertIn("To continue: tdn resume b", result.stdout)
        self.assertEqual(self.git("status", "--porcelain"), "M README")
        self.assertEqual(self.git("branch", "--list", "tdn/*"), "")
        self.assertEqual(self.states(), [])
        self.assertEqual(self.closed(), ["a"])

    def test_a_first_card_that_cannot_start_saves_no_list(self):
        self.card("a", check="echo x >> README")
        result = self.tdn("a", "b", steps=[work_on("a")])
        self.assert_not_started(result, "README")
        self.assertIn("Stopped at a. Done: none. Left: b.", result.stdout)
        self.assertIn(NO_LIST, result.stdout)
        self.assertNotIn("tdn resume", result.stdout + result.stderr)

    def test_a_failed_cleanup_says_that_the_work_was_delivered(self):
        self.hook("post-checkout", "test ! -d .tildone/receipts || { echo refused >&2; exit 1; }")
        result = self.tdn("a", "b", steps=[work_on("a")])
        self.assert_exit(result, 2)
        self.assertIn("refused", result.stderr)
        self.assertIn("Stopped after a. Done: a. Left: b.", result.stdout)
        self.assertIn("To continue: tdn resume b", result.stdout)

    def test_a_branch_without_any_work_is_resumed(self):
        hook = self.hook("post-checkout", 'test "$(git branch --show-current)" != tdn/b || exit 1')
        result = self.tdn("a", "b", steps=[work_on("a")])
        self.assert_stopped(result, 2, "Stopped at b. Done: a. Left: none.", branch="tdn/b")
        self.assertIn("To continue: tdn resume b", result.stdout)
        hook.unlink()
        self.assert_finished(self.resume(steps=[work_on("b")]), "a", "b")

    def interrupted(self, number, pid, steps):
        process = subprocess.Popen(
            self.command("a", "b", "c", steps=steps), cwd=self.repo, env=self.env,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            # Whether SIGHUP is ignored is inherited, so it must not depend on how the tests were started.
            preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_DFL),
        )
        self.wait_for(pid.exists, "the command that waits")
        process.send_signal(number)
        output, _ = process.communicate(timeout=20)
        self.assert_dies(pid)
        return subprocess.CompletedProcess(process.args, process.returncode, output, "")

    def wait(self, pid):
        name = shlex.quote(str(pid))
        return f"echo $$ > {name}.new; mv {name}.new {name}; exec sleep 30"

    def test_an_interrupt_during_the_work(self):
        for number in (signal.SIGINT, signal.SIGHUP):
            with self.subTest(number):
                pid = self.temp / f"pid-{int(number)}"
                result = self.interrupted(number, pid, [work_on("a"), self.wait(pid)])
                self.assert_stopped(result, 130, "Stopped at b. Done: a. Left: c.", branch="tdn/b")
                self.assertIn("status: active\n", self.read(".tildone/tasks/b.md"))
                self.assertEqual(result.stdout.count("To continue: tdn resume b"), 1)
                self.git("switch", "-q", "main")
                self.git("branch", "-D", "tdn/b")
                self.git("reset", "-q", "--hard", self.base)
                self.list_file().unlink()
                (self.temp / "calls").unlink()

    def test_an_interrupt_before_the_work(self):
        pid = self.temp / "pid"
        self.card("b", check=self.wait(pid))
        self.commit_cards()
        result = self.interrupted(signal.SIGINT, pid, [work_on("a")])
        self.assert_stopped(result, 130, "Stopped at b. Done: a. Left: c.")
        self.assertIn("To continue: tdn resume b", result.stdout)
        self.assertEqual(self.git("branch", "--list", "tdn/*"), "")
        self.assertEqual(self.states(), [])
        self.assertEqual(self.git("status", "--porcelain"), "")


class UntrackedFilesTest(ListTestCase):
    """What the checks of one card leave behind does not stop the next one."""

    def test_the_next_card_starts_over_the_files_of_the_last_checks(self):
        self.card("a", check="echo x >> log.txt; test -f a.txt")
        self.card("b", check="echo x >> more.txt; test -f b.txt")
        self.card("c")
        steps = [work_on("a"), work_on("b"), "true"]
        result = self.tdn("a", "b", "c", "--attempts", "1", steps=steps)
        self.assert_stopped(result, 1, "Stopped at c. Done: a, b. Left: none.", branch="tdn/c")
        self.assertEqual(self.saved_list()["known"], ["?? log.txt", "?? more.txt"])
        self.assertEqual(self.git("status", "--porcelain").splitlines(), ["?? log.txt", "?? more.txt"])

    def test_any_other_file_stops_it(self):
        self.card("a")
        self.card("b")
        self.commit_cards()
        on_main = 'test "$(git branch --show-current)" = main && test -f a.txt'
        self.hook("post-checkout", f"if {on_main}; then echo mine > notes.txt; fi")
        result = self.tdn("a", "b", steps=[work_on("a")])
        self.assert_stopped(result, 2, "Stopped at b. Done: a. Left: none.")
        self.assertIn("commit, stash or ignore these files first:\n  notes.txt", result.stderr)


class ChangedCardTest(ListTestCase):
    """The cards still to come must not change while the agent works."""

    CARD = ".tildone/tasks/b.md"
    CHANGES = {
        "done": f"sed -i.bak 's/^status: .*/status: done/' {CARD}; rm {CARD}.bak",
        "other checks": f"sed -i.bak 's/^- .*/- true/' {CARD}; rm {CARD}.bak",
        "deleted": f"rm {CARD}",
    }

    def assert_noticed(self, *changes, prepare=lambda: None):
        """Each change stops the list after a is delivered, whether or not Git shows it."""
        for change in changes:
            with self.subTest(change):
                for name in ("a", "b", "c"):
                    self.card(name)
                prepare()
                result = self.tdn("a", "b", "c", steps=[f"{work_on('a')}; {self.CHANGES[change]}"])
                # Whatever b says now, only the agent says it.
                self.assert_stopped(result, 2, "Stopped after a. Done: a. Left: b, c.")
                self.assertIn(f"changed while tdn worked on a:\n  {self.CARD}\n", result.stderr)
                self.assertNotIn("c.md", result.stderr)
                self.assertIn("To continue: tdn resume b", result.stdout)
                self.assertEqual(self.git("branch", "--list", "tdn/*"), "")
                self.assertEqual(self.states(), [])
                self.assertEqual(len(self.calls()), 1)
                self.git("reset", "-q", "--hard", self.base)
                self.git("clean", "-qfdx")
                self.list_file().unlink()
                (self.temp / "calls").unlink()

    def test_a_private_card(self):
        self.make_private()
        self.assert_noticed("done", "other checks", "deleted")

    def test_a_card_that_was_never_committed(self):
        self.assert_noticed("done", "other checks", "deleted")

    def test_a_card_with_an_uncommitted_edit(self):
        for name in ("a", "b", "c"):
            self.card(name)
        self.commit_cards()
        self.assert_noticed("done", "other checks", prepare=lambda: self.write(
            self.CARD, self.read(self.CARD) + "More.\n"
        ))

    def test_resume_takes_the_card_as_it_is_then(self):
        self.make_private()
        for name in ("a", "b", "c"):
            self.card(name)
        step = f"{work_on('a')}; {self.CHANGES['other checks']}"
        self.assert_exit(self.tdn("a", "b", "c", steps=[step]), 2)
        self.assertIn("- true\n", self.read(self.CARD))  # tdn does not undo the change
        self.assert_finished(self.resume(steps=[work_on("b"), work_on("c")]), "a", "b", "c")
        self.assertIn("    true\n", self.read(".tildone/receipts/b.md"))

    def test_a_changed_card_is_also_named_when_the_work_fails(self):
        self.make_private()
        for name in ("a", "b"):
            self.card(name)
        result = self.tdn("a", "b", "--attempts", "1", steps=[self.CHANGES["done"]])
        self.assert_stopped(result, 1, "Stopped at a. Done: none. Left: b.", branch="tdn/a")
        self.assertIn(f"changed while tdn worked on a:\n  {self.CARD}\n", result.stdout)
        self.assertIn("no new commit", result.stderr)

    def test_a_change_while_a_card_is_resumed(self):
        self.make_private()
        for name in ("b", "a", "c"):
            self.card(name)
        self.assert_exit(self.tdn("b", "a", "c", "--attempts", "1", steps=[work_on("b"), "true"]), 1)
        # b is done, but its turn would come again if the agent could open it unseen.
        reopen = f"sed -i.bak 's/^status: .*/status: open/' {self.CARD}; rm {self.CARD}.bak"
        result = self.resume(steps=[f"{work_on('a')}; {reopen}"])
        self.assert_stopped(result, 2, "Stopped after a. Done: a. Left: b, c.")
        self.assertIn(f"changed while tdn worked on a:\n  {self.CARD}\n", result.stderr)


class OneListTest(ListTestCase):
    """A working tree has at most one list."""

    def setUp(self):
        super().setUp()
        for name in ("a", "b", "c", "d"):
            self.card(name)
        self.commit_cards()
        self.assert_exit(self.tdn("a", "b", "--attempts", "1", steps=["true"]), 1)
        self.git("switch", "-q", "main")
        (self.temp / "calls").unlink()

    def test_a_second_list_is_refused_until_the_first_is_dropped(self):
        result = self.tdn("c", "d", steps=[work_on("c")])
        self.assert_exit(result, 2)
        for text in ("a, b", "`tdn resume` continues it", f"delete {self.list_file()}"):
            self.assertIn(text, result.stderr)
        self.assertEqual(self.calls(), [])
        self.list_file().unlink()
        self.assert_exit(self.tdn("c", "d", steps=[work_on("c"), work_on("d")]), 0)
        self.assertEqual(self.closed(), ["c", "d"])
        self.assertEqual(self.states(), ["a.json"])  # what the first list left is untouched

    def test_one_task_works_as_before(self):
        saved = self.saved_list()
        self.assert_exit(self.tdn("c", steps=[work_on("c")]), 0)
        self.assert_exit(self.tdn("Add out", "--check", CHECK, steps=["exit 99", WORK]), 0)
        self.assertEqual(self.saved_list(), saved)

    def test_a_list_that_cannot_be_read_is_named(self):
        for text in ("{", "[]", "{}"):
            with self.subTest(text):
                self.list_file().write_text(text)
                for result in (self.tdn("c", "d"), self.resume()):
                    self.assert_exit(result, 2)
                    self.assertIn(str(self.list_file()), result.stderr)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
