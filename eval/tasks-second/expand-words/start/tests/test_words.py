"""Runs tests/cases.txt."""
import ast
import pathlib
import unittest

from runner.words import ExpansionError, expand

CASES = pathlib.Path(__file__).with_name("cases.txt")
VARIABLES = {
    "a": "one", "two": "x y", "pad": " b ", "empty": "", "blank": " \t ", "path": "/usr/local/lib/tool.tar.gz",
    "star": "a*b*c", "raw": "$a '\"\\", "s": "*", "lines": "p\nq", "_x1": "u",
}
ARGS = ("first arg", "2", "", "four")


def cases():
    """(line number, section, line, expected words or None for an error)"""
    section = ""
    for number, text in enumerate(CASES.read_text(encoding="utf-8").splitlines(), 1):
        if text.startswith("## "):
            section = text[3:]
        elif text and not text.startswith("# "):
            line, _, expected = text.rpartition(" => ")
            yield number, section, line, None if expected == "error" else ast.literal_eval(expected)


class WordsTest(unittest.TestCase):
    def check(self, *sections):
        chosen = [case for case in cases() if case[1] in sections]
        self.assertTrue(chosen)
        for number, _, line, expected in chosen:
            with self.subTest(case=number, line=line):
                if expected is None:
                    with self.assertRaises(ExpansionError):
                        expand(line, VARIABLES, ARGS)
                else:
                    self.assertEqual(expand(line, VARIABLES, ARGS), expected)

    def test_quotes(self):
        self.check("quotes")

    def test_parameters(self):
        self.check("parameters")

    def test_defaults(self):
        self.check("defaults")

    def test_patterns(self):
        self.check("patterns")

    def test_splitting(self):
        self.check("splitting")

    def test_arguments(self):
        self.check("arguments")

    def test_errors(self):
        self.check("errors")

    def test_no_arguments(self):
        self.assertEqual(expand('"$@"', {}), [])
        self.assertEqual(expand('a "$@" b', {}), ["a", "b"])
        self.assertEqual(expand('"a$@"', {}), ["a"])
        self.assertEqual(expand("$# $1 ${1-none}", {}), ["0", "none"])

    def test_message(self):
        for line, message in (("${x?}", "x: not set"), ("${x:?set $y first}", "set Y first"),
                              ('"${x:?it\'s missing}"', "it's missing")):
            with self.assertRaises(ExpansionError) as caught:
                expand(line, {"y": "Y"})
            self.assertEqual(str(caught.exception), message)

    def test_variables_are_not_changed(self):
        variables = {"a": ""}
        self.assertEqual(expand("${a:=x} ${b=y} $a$b", variables), ["x", "y", "xy"])
        self.assertEqual(variables, {"a": ""})
