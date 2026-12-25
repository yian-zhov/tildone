# TilDone

**Coding agents that work til it's done, and prove it.**

> Status: design stage. Nothing is installable yet. The commands below are the planned interface;
> [docs/design.md](docs/design.md) is the current draft.

Coding agents are good at starting work. They are less reliable at finishing it: they stop early, lose
their place after an interruption, or report success without checking. TilDone is a harness for the
part between "started" and "done".

- **Carry a task through.** Plan, build, verify and close, with one card holding the definition of done.
- **Resume from facts.** After an interruption, check the real state of the work before continuing.
- **Prove it.** A task closes with a receipt: what ran, and what the result was.
- **Enforce what can be enforced.** Rules a machine can judge are hooks, not reminders in a prompt.

## Planned interface

```bash
tdn init                    # set up TilDone in a repository
tdn run "add CSV export"    # turn a request into a card and carry it through
tdn resume                  # continue interrupted work
```

It should work with no configuration. Personal settings and rules live outside this repository and plug
in through a documented interface.

## Development

Needs Python 3.9 or later and Git. There are no other dependencies.

```bash
git config core.hooksPath githooks      # once per clone
python3 -m unittest discover -s tests
python3 tools/check_english.py files
```

Everything in this repository is written in English, including commit messages. The hooks and CI
enforce it.

## License

[MIT](LICENSE)
