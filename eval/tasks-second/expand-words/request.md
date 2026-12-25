Expand command lines the way docs/expansion.md describes

`runner` reads tasks from a file and runs their commands without a shell. `runner/words.py` turns a command line
into words, but it only knows simple quotes and `$NAME`. Make `expand` follow `docs/expansion.md` completely.

- `tests/cases.txt` has examples. They do not cover everything; the document decides.
- Commands are still run without a shell, and `expand` must not start one either.
- A `Taskfile` that worked before must keep working where the document agrees with the old behaviour.
