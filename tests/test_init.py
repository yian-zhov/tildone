import json
import shutil
import unittest

from tests.support import CHECK, WORK, RunTestCase


class InitTest(RunTestCase):
    def init(self, *args, **options):
        return self.tdn(*args, verb="init", **options)

    def project(self):
        return json.loads(self.read(".tildone/config.json"))

    def assert_nothing_written(self, result, message):
        self.assert_refused(result, message)
        self.assertFalse((self.repo / ".tildone").exists())

    def test_given_checks_are_run_and_written(self):
        result = self.init("--check", "true", "--check", "echo broken; false", "--check", "true")
        self.assert_exit(result, 0)
        self.assertEqual(self.project(), {"checks": ["true", "echo broken; false"]})
        for text in ("exit 0: true", "exit 1: echo broken; false\n    broken\n", "Commit"):
            self.assertIn(text, result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), "?? .tildone/")
        self.assertEqual(self.calls(), [])

    def test_a_task_runs_right_after_init(self):
        self.assert_exit(self.init("--check", CHECK), 0)
        self.assert_exit(self.tdn("Add out", steps=[WORK]), 0)
        self.assertEqual(self.git("status", "--porcelain"), "?? .tildone/config.json")

    def test_checks_are_asked_for(self):
        for stdin, checks in (("true\n test -d . \n\nfalse\n", ["true", "test -d ."]), ("true", ["true"]), ("", [])):
            with self.subTest(stdin):
                self.assert_exit(self.init(stdin=stdin), 0)
                self.assertEqual(self.project(), {"checks": checks})
                shutil.rmtree(self.repo / ".tildone")

    def test_private_files_are_kept_out_of_git(self):
        exclude = self.repo / ".git/info/exclude"
        exclude.write_text("*.log")  # no newline at the end
        for _ in range(2):
            result = self.init("--private", "--check", CHECK)
            self.assert_exit(result, 0)
            self.assertNotIn("Commit", result.stdout)
            self.assertEqual(exclude.read_text(), "*.log\n.tildone/\n")
            self.assertEqual(self.git("status", "--porcelain"), "")
            (self.repo / ".tildone/config.json").unlink()
        self.assert_exit(self.init("--private", "--check", CHECK), 0)
        self.assert_done(self.tdn("Add out", steps=[WORK]))
        self.assertEqual(self.git("log", "--all", "--format=%H", "--", ".tildone"), "")

    def test_private_works_in_a_linked_worktree_without_an_info_directory(self):
        shutil.rmtree(self.repo / ".git/info")
        tree = self.temp / "tree"
        self.git("worktree", "add", "-q", str(tree))
        self.assert_exit(self.init("--private", "--check", "true", cwd=tree), 0)
        self.assertEqual((self.repo / ".git/info/exclude").read_text(), ".tildone/\n")
        self.assertTrue((tree / ".tildone/config.json").exists())

    def test_private_is_refused_when_git_already_tracks_the_files(self):
        self.write(".tildone/tasks/old.md", "old\n")
        self.git("add", ".")
        self.git("commit", "-qm", "docs: add a card")
        self.base = self.git("rev-parse", "main")
        self.assert_refused(self.init("--private", "--check", "true"), ".tildone/tasks/old.md")
        self.assertFalse((self.repo / ".tildone/config.json").exists())

    def test_an_existing_file_is_kept(self):
        self.configure(project="mine")
        self.assert_refused(self.init("--check", "true"), "already exists")
        self.assertEqual(self.read(".tildone/config.json"), "mine")

    def test_what_run_refuses(self):
        self.assert_nothing_written(self.init("--check", "echo x >> README"), "README")
        self.git("checkout", "-q", "README")
        self.assert_nothing_written(self.init("--check", "a\nb"), "checks")
        self.git("config", "user.name", "")
        self.assert_nothing_written(self.init("--check", "true"), "ident")
        self.git("config", "user.name", "Test")
        (self.bin / "claude").unlink()
        only_git = self.temp / "only-git"
        only_git.mkdir()
        (only_git / "git").symlink_to(shutil.which("git"))
        self.env["PATH"] = str(only_git)
        self.assert_nothing_written(self.init("--check", "true"), "claude")


if __name__ == "__main__":
    unittest.main()
