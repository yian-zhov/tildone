import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.getcwd())

from runner.words import ExpansionError, expand

VARIABLES = {
    "v": "value", "two": "x y", "pad": "  b  ", "empty": "", "file": "/srv/data/in.tar.gz", "s": "*", "q": "a?c",
    "set": "[ab]", "raw": "$v '\"\\ `x`", "dots": "a.b.c", "nl": "p\nq", "star": "x*y*z", "dash": "a-b]c",
}
ARGS = ("one two", "", "3")


class Acceptance(unittest.TestCase):
    def check(self, cases, args=ARGS):
        for line, expected in cases:
            before = dict(VARIABLES)
            with self.subTest(line=line):
                self.assertEqual(expand(line, VARIABLES, args), expected)
            self.assertEqual(VARIABLES, before)

    def test_quotes(self):
        self.check([
            (r'''a"b"'c'\d "" '' ''', ["abcd", "", ""]),
            (r'''"a\b\$v\"" '\' \  "'" ''', ['a\\b$v"', "\\", " ", "'"]),
            ("a\nb # c\nd", ["a", "b", "d"]),
            ("a# #", ["a#"]),
        ])

    def test_defaults(self):
        self.check([
            ("${none-$v} ${none:-${empty:-$two}}", ["value", "x", "y"]),
            ('${none:-"$two" $two}', ["x y", "x", "y"]),
            ('"${none:-$two \'$v\'}"', ["x y 'value'"]),
            ("${empty+set} ${empty:+set} ${v:+$two}", ["set", "x", "y"]),
            ("a${none:-b c}d", ["ab", "cd"]),
            (r"${none:-a\ b} ${none:-'c  d'}", ["a b", "c  d"]),
            ('${none:-""} ${none:-}', [""]),
            (r'"${none:-a\}b\"c}"', ['a}b"c']),
            ("${4-none} ${2-none} ${2:-none}", ["none", "none"]),
        ])

    def test_assignment(self):
        self.check([
            ('${n:=a  b} "$n" ${n-x}', ["a", "b", "a  b", "a", "b"]),
            ("${empty=x}. ${empty:=$v}. $empty", [".", "value.", "value"]),
            ("${v+x}${n=1} ${v:-${n=2}} $n", ["x1", "value", "1"]),
        ])

    def test_an_unused_word_is_not_expanded(self):
        self.check([("${v:-${none:?no}} ${none+${none?no}} ${v:-${later=x}} ${later-unset}", ["value", "value", "unset"])])

    def test_patterns(self):
        self.check([
            ("${file##*/} ${file#/*/} ${file%.*} ${file%%.*}",
             ["in.tar.gz", "data/in.tar.gz", "/srv/data/in.tar", "/srv/data/in"]),
            (r'''${star#x\*} ${star#x'*'} "${star##x"*"}" ${star##x*y}''', ["y*z", "y*z", "y*z", "*z"]),
            ("${v%[a-e]} ${v%[!a-e]} ${v#[!a-u]} ${v%[}", ["valu", "value", "alue", "value"]),
            ("${dash%%[]-]*} ${dots%[.x]c} ${dots#[a]?}", ["a", "a.b", "b.c"]),
            ('"${nl%%?q}" "${nl#*}" "${nl##*}"', ["p", "p\nq", ""]),
            ("${dots%.${none-c}} ${file#${file%/*}}", ["a.b", "/in.tar.gz"]),
        ])

    def test_wildcards_from_a_value(self):
        """The value of an unquoted expansion can contain wildcards, that of a quoted one cannot."""
        self.check([
            ("${star%%$s} ${dots#$s.} ${v#${none:-$s}l}", ["b.c", "ue"]),
            ('${star%%"$s"} "${dots#"$s".}"', ["x*y*z", "a.b.c"]),
            ('${none-abc}${v#$set}${v%"$set"}', ["abcvaluevalue"]),
        ])

    def test_splitting(self):
        self.check([
            ("x${pad}y", ["x", "b", "y"]),
            ('"x"${pad}"y" x"$pad"y', ["x", "b", "y", "x  b  y"]),
            ("$empty$none $empty'' x$empty", ["", "x"]),
            ("$raw", ["$v", "'\"\\", "`x`"]),
            ('"$raw"', ["$v '\"\\ `x`"]),
            ("$nl$two", ["p", "qx", "y"]),
            ("$s ~ {a,b}", ["*", "~", "{a,b}"]),
        ])

    def test_arguments(self):
        self.check([
            ('"$@" $@', ["one two", "", "3", "one", "two", "3"]),
            ('x"$@"y "a $@"', ["xone two", "", "3y", "a one two", "", "3"]),
            ("$#$10 ${#1} ${#} ${1#* }", ["3one", "two0", "7", "3", "two"]),
        ])
        self.check([('"$@"', []), ('x"$@"', ["x"]), ('"$@" $@ $#', ["0"]), ('" $@"', [" "])], args=())
        self.check([("${10} $1", ["j", "a"])], args=tuple("abcdefghij"))

    def test_plain_dollars(self):
        self.check([("$ a$ $. \"$\" $'x'", ["$", "a$", "$.", "$", "$x"])])

    def test_errors(self):
        for line in (
            "'a", '"a', "a\\", "${v", "${v:-'}", "${v:-${w}", "${}", "${v!}", "${v:x}", "${v x}", "${2x}", "${2:=x}",
            "$(x)", '"$(x)"', "`x`", '"`x`"', "${v:-$(x)}", "${v:-${w!}}", '"${v:-"x"}"', "${v:-$@}",
            "${none?}", "${empty:?}", '${v:-"$@"}',
        ):
            with self.subTest(line=line), self.assertRaises(ExpansionError):
                expand(line, VARIABLES, ARGS)

    def test_messages(self):
        for line, message in (("${none?}", "none: not set"), ("${empty:?no  $v}", "no  value"), ("${9?}", "9: not set")):
            with self.assertRaises(ExpansionError) as caught:
                expand(line, VARIABLES, ARGS)
            self.assertEqual(str(caught.exception), message)

    def test_the_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            source = pathlib.Path(folder) / "Taskfile"
            source.write_text('F = a.c\nb:\n    cc -o "${F%.c}" $F  # x\n    echo ${1:-none} "$@"\n', encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "runner.cli", "--file", str(source), "--dry-run", "b", "x y"],
                capture_output=True, text=True,
            )
        self.assertEqual((result.returncode, result.stdout), (0, "cc -o a a.c\necho x y 'x y'\n"), result.stderr)


if __name__ == "__main__":
    unittest.main()
