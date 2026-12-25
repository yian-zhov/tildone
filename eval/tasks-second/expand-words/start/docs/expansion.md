# How a command line becomes words

`expand(line, variables, args=())` returns a list of words. `variables` maps names to text. `args` are the
arguments that were given to the task. The rules are a part of what a POSIX shell does. Where this page is silent,
the shell's behaviour counts.

## Quotes

- Outside quotes, spaces, tabs and newlines separate words. A backslash takes the next character literally.
- In `'single quotes'`, everything is literal.
- In `"double quotes"`, expansions work. A backslash takes the next character literally if that is `$`, `` ` ``,
  `"` or `\`; before any other character the backslash stays.
- Quoted and unquoted parts that touch form one word. `''` and `""` make a word, even if it is empty.
- Outside quotes, `#` at the start of a word begins a comment, which runs to the end of the line.

## Parameters

A name is a letter or `_`, followed by letters, digits and `_`, all ASCII. A parameter is one of these:

| Parameter | Value |
|---|---|
| a name | the variable; unset if it is missing from `variables` |
| `1`, `2`, ... | that argument; unset if there are fewer. Without braces only one digit is read: `$10` is `${1}0` |
| `#` | the number of arguments |
| `@` | all arguments, see below |

`$parameter` and `${parameter}` give the value, or nothing if it is unset. A `$` that is followed by none of these
and by no `{` or `(` is an ordinary character.

Between braces, more is possible for names and numbered arguments:

| Form | Meaning |
|---|---|
| `${#p}` | the length of the value in characters |
| `${p-word}` | the value, or `word` if `p` is unset |
| `${p+word}` | `word` if `p` is set, otherwise nothing |
| `${p=word}` | like `-`, and the variable is set to `word` for the rest of this line; only for names |
| `${p?word}` | the value; if `p` is unset, an error with `word` as its message, or `NAME: not set` if `word` is empty |
| `${p%word}`, `${p%%word}` | the value without the shortest or longest end that matches the pattern `word` |
| `${p#word}`, `${p##word}` | the same for the start of the value |

- With a colon before `-`, `+`, `=` or `?`, an empty value counts as unset: `${p:-word}`.
- `word` runs up to the first `}` that is not quoted, escaped or part of an inner expansion. It can hold quotes and
  expansions, and unquoted blanks do not end it.
- `word` is expanded only if it is used. An error in its syntax is always an error.
- `variables` itself is never changed, not even by `=`.
- In a pattern, `*` matches any text, `?` any one character, and `[...]` one character of a set, with ranges such as
  `a-z` and with `!` first for "none of these". A `[` that is never closed is literal. Characters that are quoted
  or escaped in the pattern match only themselves. That is also true for the value of a quoted expansion, whereas
  the value of an unquoted one can contain wildcards.
- Inside double quotes, the word after `-`, `+`, `=` and `?` is read as text in double quotes, so a single quote in
  it is an ordinary character. A backslash can also escape a `}` there, and a `"` in it is an error. A pattern is
  always read as if it were outside double quotes.

## Splitting

- The value of an expansion outside double quotes is split at blanks (spaces, tabs, newlines). Blanks at its
  start or end also separate it from the text next to it: with `x=" b "`, `a$x'c'` is the three words `a`, `b`, `c`.
- An expansion outside quotes that gives nothing makes no word. If it touches other text, that text stays.
- Unquoted blanks in the `word` of `-` and `+` separate words too, if the whole expansion is outside double quotes.
  Its quoted parts are not split.
- The value of an expansion is never expanded again: quotes, `$` and backslashes in it are ordinary characters.
- `=` stores the word without splitting it. The expansion then gives the stored value like any other.
- There is no expansion of file names or of `~`.

`$@` outside quotes gives the arguments, each split as above. `"$@"` gives each argument as a word of its own,
unchanged. Text that touches it joins the first and the last word: with the arguments `1 2`, `"a$@b"` is `a1` and
`2b`. Without arguments, `"$@"` gives no word at all, but text that touches it stays. `$@` cannot be used in a
`word`.

## Errors

`expand` raises `ExpansionError` for: a quote or `${` that is never closed, a backslash at the end of the line,
an operator or parameter that is not described here inside `${...}`, `$(` and an unquoted or double-quoted `` ` ``
(there is no command substitution), `$@` in a `word`, and a failed `?`. An unescaped `"` in the word of an
expansion inside double quotes is one too.
