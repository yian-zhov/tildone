import io
import pathlib
import tempfile
import unittest

from runner import envfile, taskfile
from runner.cli import main

TASKFILE = """\
# An example.
OUT = bin/app

clean:
    rm -f $OUT
lint:
build: clean lint
    cc -o "$OUT" main.c  # no optimization
    echo 'done: $OUT'
"""


class TaskfileTest(unittest.TestCase):
    def test_parse(self):
        found = taskfile.parse(TASKFILE)
        self.assertEqual(found.variables, {"OUT": "bin/app"})
        self.assertEqual(found.tasks["build"].needs, ["clean", "lint"])
        self.assertEqual(found.tasks["clean"].commands, [(5, "rm -f $OUT")])

    def test_order(self):
        found = taskfile.parse("a: b c\nb: c\nc:\n")
        self.assertEqual([task.name for task in found.order("a")], ["c", "b", "a"])
        with self.assertRaisesRegex(taskfile.TaskfileError, "a -> b -> a"):
            taskfile.parse("a: b\nb: a\n").order("a")
        with self.assertRaisesRegex(taskfile.TaskfileError, "no task 'x', needed by 'a'"):
            taskfile.parse("a: x\n").order("a")

    def test_mistakes(self):
        for text in ("    command\n", "a:\na:\n", "???\n"):
            with self.assertRaises(taskfile.TaskfileError):
                taskfile.parse(text)


class EnvfileTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(envfile.parse("# x\nA=1\nexport B='x y'\nC=a=b\n"), {"A": "1", "B": "x y", "C": "a=b"})
        with self.assertRaisesRegex(envfile.EnvError, "line 2"):
            envfile.parse("A=1\noops\n")


class CommandLineTest(unittest.TestCase):
    def run_main(self, text, *args):
        with tempfile.TemporaryDirectory() as folder:
            source = pathlib.Path(folder) / "Taskfile"
            source.write_text(text, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            return main(["--file", str(source), *args], out, err), out.getvalue(), err.getvalue()

    def test_dry_run(self):
        code, out, _ = self.run_main(TASKFILE, "--dry-run", "build")
        self.assertEqual(code, 0)
        self.assertEqual(out, "rm -f bin/app\ncc -o bin/app main.c\necho 'done: $OUT'\n")

    def test_only_the_named_task_gets_the_arguments(self):
        code, out, _ = self.run_main('first:\n    echo $# "$@"\nsecond: first\n    echo $# "$@"\n',
                                     "--dry-run", "second", "a b", "c")
        self.assertEqual((code, out), (0, "echo 0\necho 2 'a b' c\n"))

    def test_nothing_runs_if_a_line_is_wrong(self):
        code, out, err = self.run_main("a:\n    echo fine\n    echo ${x\n", "a")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("line 3", err)
