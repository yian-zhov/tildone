"""Read shell text far enough to find its loops and the commands in them. Nothing is run.

This is not a full shell grammar. Text it cannot follow raises Unreadable.
"""
import re

REDIRECT = re.compile(r"&>>?|<<<|<<-?|[<>]&|<>|>>|>\||[<>]")
SEPARATOR = re.compile(r"&&|\|\||\|&|;|&|\|")
CASE_END = re.compile(r";;&|;;|;&")
# These only divide a compound command; the commands around them are read all the same.
DIVIDERS = {"then", "else", "elif", "time", "coproc"}
CLOSERS = {"do", "done", "fi", "esac", "}"}


class Unreadable(Exception):
    pass


class Command:
    """One simple command. A word is unquoted text in which $() stands for any command substitution."""

    def __init__(self, words, negated=False):
        self.words = words
        self.text = ""  # the same with its quotes and redirections, and one space between two parts
        self.negated = negated
        self.stdin = None  # the body of a heredoc


class Loop:
    """`commands[start:body]` is the loop's condition and `commands[body:end]` its body."""

    def __init__(self, kind, start, body, end, text):
        self.kind, self.start, self.body, self.end, self.text = kind, start, body, end, text


def read(text):
    """Return every command in the text, in order, and every loop."""
    reader = Reader(text, [], [])
    reader.block()
    return reader.commands, reader.loops


class Reader:
    def __init__(self, text, commands, loops):
        self.text, self.commands, self.loops = text, commands, loops
        self.at = 0
        self.heredocs = []  # opened on this line; the bodies start on the next one

    def next_is(self, *options):
        return self.text.startswith(options, self.at)

    def match(self, pattern):
        found = pattern.match(self.text, self.at)
        if found:
            self.at = found.end()
        return found

    def find(self, mark):
        """Return the text up to the mark, and move past it."""
        end = self.text.find(mark, self.at)
        if end < 0:
            raise Unreadable(f"no closing {mark}")
        found, self.at = self.text[self.at:end], end + len(mark)
        return found

    # Commands

    def block(self, *ends):
        """Read commands up to one of the closing words or signs, and return it."""
        negated = False
        while True:
            self.blanks()
            if self.at == len(self.text):
                if ends or self.heredocs:
                    raise Unreadable("the text ends too early")
                return None
            if self.next_is("\n"):
                negated = False
                self.newline()
            elif self.next_is(")"):
                self.at += 1
                if ")" not in ends:
                    raise Unreadable("unexpected )")
                return ")"
            elif self.match(CASE_END):
                if ";;" not in ends:
                    raise Unreadable("unexpected ;;")
                return ";;"
            elif not self.next_is("&>") and self.match(SEPARATOR):
                negated = False
            elif self.next_is("(("):
                self.commands.append(Command(["((", self.arithmetic()], negated))
            elif self.next_is("("):
                self.at += 1
                self.block(")")
            else:
                start = self.at
                word = "" if self.match_redirect() else self.word()
                source = self.text[start:self.at]
                if source in ends:
                    return source
                if source in CLOSERS:
                    raise Unreadable(f"unexpected {source}")
                if source == "!":
                    negated = not negated
                elif source not in DIVIDERS and not self.compound(source, start):
                    self.simple(source, word, start, negated)

    def compound(self, name, start):
        """Read the rest of a compound command, if that is what the word begins."""
        if name in ("while", "until"):
            first = len(self.commands)
            self.block("do")
            self.loop(name, start, first)
        elif name in ("for", "select"):
            self.blanks()
            if self.next_is("(("):
                self.arithmetic()
            else:
                self.arguments()
            self.block("do")
            self.loop(name, start, len(self.commands))
        elif name == "if":
            self.block("fi")
        elif name == "{":
            self.block("}")
        elif name == "case":
            self.case()
        elif name == "function":
            self.blanks()
            self.word()
            self.match(re.compile(r"\s*\(\s*\)"))
        else:
            return False
        return True

    def loop(self, kind, start, first):
        body = len(self.commands)
        self.block("done")
        text = self.text[start:self.at]
        self.loops.append(Loop(kind, first, body, len(self.commands), text))

    def case(self):
        self.arguments(stop="in")
        end = ";;"
        while end == ";;":
            self.space()
            if self.match(re.compile(r"esac\b")):
                return
            self.match(re.compile(r"\("))
            while not self.next_is(")"):
                self.blanks()
                if not self.match(re.compile(r"\|")) and not self.next_is(")"):
                    self.word()
            self.at += 1
            end = self.block(";;", "esac")

    def simple(self, source, word, start, negated):
        if self.match(re.compile(r"\(\s*\)")):
            return  # `name()`: the function's body follows as a command of its own
        command = Command([], negated)
        self.commands.append(command)
        if source == "[[":
            command.words = ["[[", *self.condition()]
        else:
            self.at = start
            command.words = self.arguments(command)

    def arguments(self, command=None, stop=None):
        """Read words up to the end of the command, or up to and including the stop word."""
        words = []
        while True:
            self.blanks()
            if self.at == len(self.text) or (self.next_is(*"\n;&|)") and not self.next_is("&>")):
                if stop:
                    raise Unreadable(f"no {stop}")
                return words
            start = self.at
            if not self.redirect(command):
                words.append(self.word())
                if words[-1] == stop:
                    return words
            if command:
                command.text = f"{command.text} {self.text[start:self.at]}".lstrip()

    def condition(self):
        """Read the inside of [[ ]], where < > ( ) && and || do not divide commands."""
        words = []
        while True:
            self.space()
            sign = self.match(re.compile(r"&&|\|\||[<>()|&]"))
            words.append(sign.group() if sign else self.word())
            if words[-1] == "]]":
                return words

    def match_redirect(self):
        """Is this command one that begins with a redirection? Leaves the position alone."""
        return re.compile(r"\d*(?:&>|[<>](?!\())").match(self.text, self.at)

    def redirect(self, command):
        if not self.match_redirect():
            return False
        self.match(re.compile(r"\d*"))
        sign = self.match(REDIRECT).group()
        self.blanks()
        start = self.at
        target = self.word()
        if sign in ("<<", "<<-"):
            raw = self.text[start:self.at]
            self.heredocs.append((target if raw != target else raw, sign == "<<-", command))
        return True

    # Space

    def blanks(self):
        """Skip spaces, continued lines and a comment."""
        self.match(re.compile(r"(?:[ \t\r]|\\\n)*(?:#[^\n]*)?"))

    def space(self):
        self.blanks()
        while self.next_is("\n"):
            self.newline()
            self.blanks()

    def newline(self):
        self.at += 1
        for mark, tabs, command in self.heredocs:
            lines = []
            while True:
                if self.at >= len(self.text):
                    raise Unreadable(f"no closing {mark}")
                end = self.text.find("\n", self.at)
                end = len(self.text) if end < 0 else end
                line = self.text[self.at:end]
                line = line.lstrip("\t") if tabs else line
                if line == mark:
                    self.at = end  # keep the newline: it ends the line
                    break
                self.at = end + 1
                lines.append(line)
            if command:
                command.stdin = "\n".join(lines)
        self.heredocs = []

    # Words

    def word(self):
        parts = []
        start = self.at
        while self.at < len(self.text):
            char = self.text[self.at]
            if self.next_is("<(", ">("):
                self.at += 2
                self.block(")")
                parts.append("<()")
            elif char == "(" and re.fullmatch(r"\w+\+?=", self.text[start:self.at]):
                self.array()
            elif char in " \t\r\n;&|()<>":
                break
            elif char == "\\":
                parts.append(self.text[self.at + 1:self.at + 2].strip("\n"))
                self.at += 2
            elif char == "'":
                self.at += 1
                parts.append(self.find("'"))
            elif char == '"':
                self.at += 1
                parts.append(self.double_quoted())
            elif self.next_is("$'"):
                parts.append(self.match_or_fail(r"\$'((?:[^'\\]|\\.)*)'"))
            elif char in "$`":
                parts.append(self.expansion())
            else:
                self.at += 1
                parts.append(char)
        if self.at == start:
            raise Unreadable("a word is missing")
        return "".join(parts)

    def match_or_fail(self, pattern):
        found = self.match(re.compile(pattern, re.S))
        if not found:
            raise Unreadable("no closing quote")
        return found.group(1)

    def array(self):
        self.at += 1
        self.space()
        while not self.next_is(")"):
            self.word()
            self.space()
        self.at += 1

    def double_quoted(self):
        parts = []
        while not self.next_is('"'):
            if self.at >= len(self.text):
                raise Unreadable('no closing "')
            if self.next_is("\\"):
                pair = self.text[self.at:self.at + 2]
                parts.append("" if pair == "\\\n" else pair[1:] if pair[1:] in tuple('$`"\\') else pair)
                self.at += 2
            elif self.next_is("$", "`"):
                parts.append(self.expansion())
            else:
                parts.append(self.text[self.at])
                self.at += 1
        self.at += 1
        return "".join(parts)

    def expansion(self):
        start = self.at
        if self.next_is("$(("):
            self.at += 1
            return f"$(({self.arithmetic()}))"
        if self.next_is("$("):
            self.at += 2
            self.block(")")
            return "$()"
        if self.next_is("`"):
            self.at += 1
            inner = self.match_or_fail(r"((?:[^`\\]|\\.)*)`")
            Reader(re.sub(r"\\([$`\\])", r"\1", inner), self.commands, self.loops).block()
            return "$()"
        if self.next_is("${"):
            self.at += 2
            while not self.next_is("}"):
                if self.at >= len(self.text):
                    raise Unreadable("no closing }")
                if self.next_is("$", "`"):
                    self.expansion()
                elif self.next_is('"'):
                    self.at += 1
                    self.double_quoted()
                else:
                    self.at += 2 if self.next_is("\\") else 1
        self.at += 1
        return self.text[start:self.at]

    def arithmetic(self):
        """Read ((...)) and return what is inside."""
        self.at += 2
        start, depth = self.at, 0
        while depth or not self.next_is("))"):
            if self.at >= len(self.text) or (not depth and self.next_is(")")):
                raise Unreadable("no closing ))")
            depth += {"(": 1, ")": -1}.get(self.text[self.at], 0)
            self.at += 1
        self.at += 2
        return self.text[start:self.at - 2]
