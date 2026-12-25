import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHINESE = "\u4e2d\u6587"


class CheckEnglishTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = pathlib.Path(temp.name)
        for name in ("tools", "githooks"):
            shutil.copytree(ROOT / name, self.repo / name)
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", "githooks")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True)

    def check(self, *args):
        command = ["python3", "tools/check_english.py", *args]
        return subprocess.run(command, cwd=self.repo, capture_output=True, text=True)

    def write(self, name, text):
        (self.repo / name).write_text(text, encoding="utf-8")

    def test_accepts_english_accents_and_symbols(self):
        self.write("a.md", "Plain text, caf\u00e9, \u201cquotes\u201d, \u2192, \u2705\n")
        result = self.check("files")
        self.assertEqual((result.returncode, result.stdout), (0, ""))

    def test_refuses_other_scripts_and_full_width_punctuation(self):
        for text in (CHINESE, "\u043f\u0440\u0438", "a\uff0cb", "\uff21"):
            with self.subTest(text=ascii(text)):
                self.write("a.md", f"ok\n{text}\n")
                result = self.check("files")
                self.assertEqual(result.returncode, 1)
                self.assertIn("a.md:2:", result.stdout)

    def test_refuses_a_file_name(self):
        self.write(f"{CHINESE}.md", "ok\n")
        self.assertEqual(self.check("files").returncode, 1)

    def test_checks_the_whole_repository_from_a_subdirectory(self):
        self.write("a.md", CHINESE)
        command = ["python3", "check_english.py", "files"]
        result = subprocess.run(command, cwd=self.repo / "tools", capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)

    def test_commit_reads_staged_content(self):
        self.write("a.md", CHINESE)
        self.git("add", "a.md")
        self.write("a.md", "fixed, but not staged\n")
        self.assertNotEqual(self.git("commit", "-m", "docs: add a").returncode, 0)
        self.git("add", "a.md")
        result = self.git("commit", "-m", "docs: add a")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_commit_message_and_log(self):
        self.write("a.md", "ok\n")
        self.git("add", "a.md")
        self.assertNotEqual(self.git("commit", "-m", CHINESE).returncode, 0)
        self.assertEqual(self.git("commit", "--no-verify", "-m", CHINESE).returncode, 0)
        self.assertEqual(self.check("log", "HEAD").returncode, 1)

    def test_an_unusable_call_is_an_error(self):
        self.assertEqual(self.check("nonsense").returncode, 2)
        self.assertEqual(self.check("log", "no-such-revision").returncode, 2)


if __name__ == "__main__":
    unittest.main()
