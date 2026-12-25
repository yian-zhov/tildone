"""Turn a command line into words, as docs/expansion.md describes.

The line is parsed completely before anything is expanded, so that a mistake is found even in a part that is not
used. A parsed word is a list of these nodes:

    Text    literal text
    Quoted  the inside of double quotes
    Value   an expansion
"""
import re
from dataclasses import dataclass, field

BLANKS = " \t\n"
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NUMBER = re.compile(r"[1-9][0-9]*")


class ExpansionError(Exception):
    """The line cannot be expanded. The message says why."""


@dataclass
class Text:
    text: str
    quoted: bool


@dataclass
class Quoted:
    nodes: list


@dataclass
class Value:
    parameter: str
    quoted: bool
    operator: str = ""  # "length", or as in the line
    word: list = field(default_factory=list)


def expand(line, variables, args=()):
    """Return the words of a line. docs/expansion.md has the rules."""
    nodes = Parser(line).line()
    return Expander(variables, args).words(nodes)


class Parser:
    def __init__(self, line):
        self.text, self.at = line, 0

    def peek(self, size=1):
        return self.text[self.at:self.at + size]

    def take(self, size=1):
        taken = self.peek(size)
        self.at += size
        return taken

    def match(self, pattern):
        found = pattern.match(self.text, self.at)
        return self.take(len(found[0])) if found else ""

    def line(self):
        """A list of words, each a list of nodes."""
        words, current = [], []
        while self.peek():
            char = self.peek()
            if char in BLANKS:
                self.take()
                words, current = [*words, current], []
            elif char == "#" and not current:
                end = self.text.find("\n", self.at)
                self.at = len(self.text) if end < 0 else end
            else:
                current.append(self.unquoted())
        return [word for word in [*words, current] if word]

    def unquoted(self):
        char = self.take()
        if char == "\\":
            if not self.peek():
                raise ExpansionError("a backslash at the end of the line")
            return Text(self.take(), True)
        if char == "'":
            end = self.text.find("'", self.at)
            if end < 0:
                raise ExpansionError("a single quote is never closed")
            text = self.take(end - self.at)
            self.take()
            return Text(text, True)
        if char == '"':
            nodes = []
            while self.peek() != '"':
                if not self.peek():
                    raise ExpansionError("a double quote is never closed")
                nodes.append(self.in_quotes('$`"\\'))
            self.take()
            return Quoted(nodes)
        return self.special(char, False)

    def in_quotes(self, escapable):
        char = self.take()
        if char == "\\" and self.peek() and self.peek() in escapable:
            return Text(self.take(), True)
        return self.special(char, True)

    def special(self, char, quoted):
        if char == "`" or char == "$" and self.peek() == "(":
            raise ExpansionError("there is no command substitution")
        if char == "$":
            if self.peek() == "{":
                self.take()
                return self.braces(quoted)
            name = self.match(NAME)
            if not name and self.peek() and self.peek() in "123456789#@":
                name = self.take()
            if name:
                return Value(name, quoted)
        return Text(char, quoted)

    def braces(self, quoted):
        if self.peek() == "#" and self.peek(2) != "#}":
            self.take()
            name = self.match(NAME) or self.match(NUMBER)
            if name and self.take() == "}":
                return Value(name, quoted, "length")
            raise ExpansionError("${#...} needs a name or a number")
        name = self.match(NAME) or self.match(NUMBER)
        if not name and self.peek() and self.peek() in "#@":
            name = self.take()
            if self.take() != "}":
                raise ExpansionError(f"nothing can follow ${{{name}")
            return Value(name, quoted)
        if not name:
            raise ExpansionError("${ without a parameter")
        if self.peek() == "}":
            self.take()
            return Value(name, quoted)
        operator = self.operator(name)
        word = self.word(quoted and operator[0] not in "%#")
        return Value(name, quoted, operator, word)

    def operator(self, name):
        for size in (2, 1):
            if self.peek(size) in (":-", ":+", ":=", ":?", "%%", "##", "-", "+", "=", "?", "%", "#"):
                operator = self.take(size)
                if operator[-1] == "=" and not NAME.fullmatch(name):
                    raise ExpansionError(f"${name} cannot be set")
                return operator
        raise ExpansionError(f"${{{name} is not closed or has an unknown operator")

    def word(self, in_quotes):
        nodes = []
        while self.peek() != "}":
            if not self.peek():
                raise ExpansionError("${ is never closed")
            if in_quotes and self.peek() == '"':
                raise ExpansionError("a double quote in the word of a quoted expansion")
            node = self.in_quotes('$`"\\}') if in_quotes else self.unquoted()
            inner = node.nodes if isinstance(node, Quoted) else [node]
            if any(isinstance(each, Value) and each.parameter == "@" for each in inner):
                raise ExpansionError("$@ cannot be used in a word")
            nodes.append(node)
        self.take()
        return nodes


class Expander:
    def __init__(self, variables, args):
        self.variables, self.args = dict(variables), list(args)
        self.done, self.current = [], None  # finished words, and the one that is being built

    def words(self, parsed):
        for nodes in parsed:
            self.emit(nodes)
            self.finish()
        return self.done

    def finish(self):
        if self.current is not None:
            self.done.append(self.current)
        self.current = None

    def add(self, text):
        self.current = (self.current or "") + text

    def add_split(self, text):
        for char in text:
            if char in BLANKS:
                self.finish()
            else:
                self.add(char)

    def emit(self, nodes):
        for node in nodes:
            if isinstance(node, Quoted):
                only_arguments = node.nodes and all(
                    isinstance(each, Value) and each.parameter == "@" for each in node.nodes)
                if not only_arguments:
                    self.add("")
                self.emit(node.nodes)
            elif isinstance(node, Text):
                (self.add if node.quoted else self.add_split)(node.text)
            elif node.parameter == "@":
                for number, arg in enumerate(self.args):
                    if number:
                        self.finish()
                    (self.add if node.quoted else self.add_split)(arg)
            else:
                word = self.replacement(node)
                if word is not None:
                    self.emit(word)
                else:
                    (self.add if node.quoted else self.add_split)(self.value(node))

    def get(self, parameter):
        if parameter == "#":
            return str(len(self.args))
        if parameter.isdigit():
            return self.args[int(parameter) - 1] if int(parameter) <= len(self.args) else None
        return self.variables.get(parameter)

    def is_missing(self, node):
        value = self.get(node.parameter)
        return value is None or node.operator[0] == ":" and not value

    def replacement(self, node):
        """The word of - or +, if it takes the place of the value."""
        if node.operator in ("-", ":-") and self.is_missing(node):
            return node.word
        if node.operator in ("+", ":+") and not self.is_missing(node):
            return node.word
        return None

    def value(self, node):
        """The value of an expansion as one text."""
        value, operator = self.get(node.parameter) or "", node.operator
        if operator == "length":
            return str(len(value))
        if operator in ("+", ":+"):
            return ""
        if operator in ("=", ":=") and self.is_missing(node):
            value = self.variables[node.parameter] = self.text(node.word)
        elif operator in ("?", ":?") and self.is_missing(node):
            raise ExpansionError(self.text(node.word) or f"{node.parameter}: not set")
        elif operator and operator[0] in "%#":
            return trim(value, operator, pattern(self.characters(node.word)))
        return value

    def text(self, nodes):
        return "".join(char for char, _ in self.characters(nodes))

    def characters(self, nodes, quoted=False):
        """Pairs of a character and whether it is quoted, without any splitting."""
        found = []
        for node in nodes:
            if isinstance(node, Quoted):
                found += self.characters(node.nodes, True)
            elif isinstance(node, Text):
                found += [(char, node.quoted) for char in node.text]
            else:
                word = self.replacement(node)
                if word is not None:
                    found += self.characters(word, quoted)
                else:
                    found += [(char, node.quoted) for char in self.value(node)]
        return found


def trim(value, operator, wanted):
    """Remove the shortest or longest start or end that matches."""
    sizes = range(len(value) + 1)
    for size in reversed(sizes) if len(operator) == 2 else sizes:
        if operator[0] == "#" and wanted.fullmatch(value[:size]):
            return value[size:]
        if operator[0] == "%" and wanted.fullmatch(value[len(value) - size:]):
            return value[:len(value) - size]
    return value


def pattern(characters):
    """Compile a pattern. Only unquoted characters can be special."""
    parts, at = [], 0
    while at < len(characters):
        char, quoted = characters[at]
        at += 1
        if quoted or char not in "*?[":
            parts.append(re.escape(char))
        elif char in "*?":
            parts.append(".*" if char == "*" else ".")
        else:
            found = one_of_a_set(characters, at)
            parts.append(found[0] if found else re.escape("["))
            at = found[1] if found else at
    return re.compile("".join(parts), re.DOTALL)


def one_of_a_set(characters, at):
    """The expression for a set that starts after its [, and where it ends, or None if it is never closed."""
    negated = characters[at:at + 1] == [("!", False)]
    at += negated
    end = at + 1  # a ] that comes first is a member
    while end < len(characters) and characters[end] != ("]", False):
        end += 1
    if end >= len(characters):
        return None
    members, ranges = characters[at:end], []
    while members:
        if len(members) > 2 and members[1] == ("-", False):
            first, last, members = members[0][0], members[2][0], members[3:]
        else:
            first, last, members = members[0][0], members[0][0], members[1:]
        if first <= last:
            ranges.append(f"{re.escape(first)}-{re.escape(last)}")
    if not ranges:
        return ("." if negated else "(?!)"), end + 1
    return f"[{'^' if negated else ''}{''.join(ranges)}]", end + 1
