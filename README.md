# TilDone

**Coding agents that work til it's done, and prove it.**

> Status: early. `tdn run` works; `tdn init` and `tdn resume` are planned. The tests use a scripted stand-in
> for the agent. With the real Claude Code, `tdn run` has finished one small task so far.
> [docs/design.md](docs/design.md) describes the whole first version.

Coding agents are good at starting work. They are less reliable at finishing it: they stop early, lose
their place after an interruption, or report success without checking. TilDone is a harness for the
part between "started" and "done".

- **Carry a task through.** One card holds the request and the checks that decide when it is done.
- **Prove it.** A task closes with a receipt: what ran, on which commit, and what the result was.
- **Resume from facts (planned).** After an interruption, check the real state before continuing.
- **Enforce what can be enforced (planned).** Rules a machine can judge are hooks, not reminders in a
  prompt.

## Install

Needs macOS or Linux, Python 3.9 or later, Git, and [Claude Code](https://claude.com/claude-code) as `claude`
on your `PATH`. TilDone is not on PyPI; install it from a clone, inside a virtual environment:

```bash
git clone <this repository> tildone
python3 -m pip install ./tildone
```

## Use

In a repository with no uncommitted files, on the branch that should receive the work:

```bash
tdn run "Add CSV export" --check "python3 -m unittest discover -s tests"
```

`tdn` then:

1. runs the checks once, to record how they stood before any work, and shows the last lines of output from
   any that fail, so you can see whether a check fails for the reason you expect;
2. writes a card in `.tildone/tasks/` and starts Claude Code on a new branch, `tdn/add-csv-export`;
3. runs the checks itself on the committed work, and sends failures back to the same agent session;
4. when everything passes, writes a receipt in `.tildone/receipts/`, marks the card `done`, fast-forwards
   your branch and deletes the task branch.

Repeat `--check` for several checks. Without it, the agent proposes some and you accept or refuse them. To
run an open card that already exists, give its id: `tdn run add-csv-export`. A single word in that form is
always read as an id, so describe a new request in more than one word. `tdn run --help` lists the limits on
rounds and time.

**It runs with your permissions.** `tdn` starts Claude Code with file edits, `git add`, `git commit` and your
checks allowed in advance, on top of your own Claude Code settings. The checks you give or accept are
ordinary shell commands. There is no sandbox, and Claude Code usage is billed as usual.

**If the task is not finished,** after three rounds by default or at the first agent error, `tdn` exits with
1 and prints what failed. Your branch is unchanged, the card stays `active`, and the work stays on the task
branch, which is left checked out. There is no resume yet: continue by hand, or delete the branch and start
again. `tdn` refuses to start from a task branch, so switch back to your own branch before the next task.

**To keep cards and receipts private,** add `.tildone/` to `.git/info/exclude`. `tdn` then writes the same
files and never commits them. Receipts leave out command output, because it can contain secrets.

## Planned

```bash
tdn init      # set up TilDone in a repository
tdn resume    # continue interrupted work
```

Personal settings and rules will live outside this repository and plug in through a documented interface.

## Development

The tests need only Python 3.9 or later and Git. They never start the real Claude Code.

```bash
git config core.hooksPath githooks      # once per clone
python3 -m unittest discover -s tests
python3 tools/check_english.py files
```

Everything in this repository is written in English, including commit messages. The hooks and CI
enforce it.

## License

[MIT](LICENSE)
