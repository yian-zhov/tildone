# TilDone

**Coding agents that work til it's done, and prove it.**

> Status: early. `tdn init`, `tdn run`, `tdn fix` and `tdn resume` work with the real Claude Code on small tasks,
> also when `tdn run` gets several cards. `tdn run --pr` opened [pull requests](#open-a-pull-request) on the real GitHub
> for two small tasks. `tdn group` was tried once with the real Claude Code and delivered
> [three small cards together](#deliver-several-tasks-together). [docs/design.md](docs/design.md) describes the whole
> first version.

A coding agent's "done" is a statement, and its session can end halfway. TilDone is a harness for the part between
"started" and "done": it runs the checks itself, keeps a record of the result, and continues work that was
interrupted.

**It does not make the agent complete more tasks, as far as we have measured.** In an
[evaluation](docs/evaluation.md) with fourteen tasks, plain Claude Code and `tdn` both completed every trial, in
about the same time and at about the same cost. What `tdn` adds is evidence that does not depend on the agent's word.

- **Carry a task through.** One card holds the request and the checks that decide when it is done.
- **Prove it.** A task closes with a receipt: what ran, on which commit, and what the result was.
- **Resume from facts.** After an interruption, judge the real state of the work before continuing.
- **Enforce what can be enforced.** Rules a machine can judge are hooks, not reminders in a prompt. Two rules
  work so far: one blocks shell wait loops that have no upper bound, the other blocks a push or a change on
  GitHub that you did not approve. See [docs/rules.md](docs/rules.md).

## Install

Needs macOS or Linux, Python 3.9 or later, Git, and [Claude Code](https://claude.com/claude-code) as `claude`
on your `PATH`. TilDone is not on PyPI; install it from a clone, inside a virtual environment:

```bash
git clone https://github.com/yian-zhov/tildone.git
python3 -m venv tildone-venv
. tildone-venv/bin/activate
python3 -m pip install ./tildone
```

`tdn` is on your `PATH` while that environment is active. Without activating it, for example in a new terminal
or inside your project's own virtual environment, run `tildone-venv/bin/tdn` by its full path. Checks run in the
environment that `tdn` was started from.

## Set up a repository (optional)

```bash
tdn init
```

`tdn run` works without this. `tdn init` checks that `tdn` can work in the repository, asks for the commands that
must pass before any task is done, runs each once to show how it stands, and writes them to
`.tildone/config.json` for you to commit. It never starts the agent. Give the commands as `--check CMD` to skip
the question. With `--private`, it also adds `.tildone/` to `.git/info/exclude`.

## Use

In a repository with no uncommitted files, on the branch that should receive the work:

```bash
tdn run "Add CSV export" --check "python3 -m unittest discover -s tests"
```

`tdn` then:

1. runs the checks once, to record how they stood before any work, and shows the last lines of output from
   any that fail, so you can see whether a check fails for the reason you expect. If every check already
   passes, it says that they cannot show the task was done;
2. writes a card in `.tildone/tasks/` and starts Claude Code on a new branch, `tdn/add-csv-export`;
3. runs the checks itself on the committed work, and sends failures back to the same agent session;
4. when everything passes, writes a receipt in `.tildone/receipts/`, marks the card `done`, fast-forwards
   your branch and deletes the task branch.

Repeat `--check` for several checks. They are added to the checks in `.tildone/config.json`. If there are none
in either place, the agent proposes some and you accept or refuse them. An existing card keeps its own checks.
To run an open card that already exists, give its id: `tdn run add-csv-export`. A single word in that form is
always read as an id, so describe a new request in more than one word, in quotes. `tdn run --help` lists the
limits on rounds and time.

**It runs with your permissions.** `tdn` starts Claude Code with file edits, `git add`, `git commit` and your
checks allowed in advance, on top of your own Claude Code settings. The checks you give or accept are
ordinary shell commands. There is no sandbox, and Claude Code usage is billed as usual.

**Two rules are enforced.** While the agent works on a task, a hook blocks Bash commands that wait in a loop with
no upper bound, and commands that change something outside your computer: `git push`, and `gh` when it writes.
The agent is told why and what to do instead. `tdn` passes the hook to that session only and does not change
your settings files. [docs/rules.md](docs/rules.md) says what the rules block, what they miss and how often they
were wrong. You can turn them off, change their messages or add rules: see [Configuration](#configuration).

**To approve a push or a change on GitHub,** give the exact command:

```bash
tdn run "Publish the docs branch" --check "make docs" --allow "git push origin docs"
```

`--allow` can be repeated. It works for `tdn run`, `tdn fix`, `tdn group` and `tdn resume`, only for that one start of
`tdn`, and for every card of a list or a group. The agent must run the command alone, exactly as you wrote it, from the
root of the working tree that it works in. The receipt lists what you approved, so do not approve a command that
contains a secret. This is not a sandbox: a script that pushes is not seen.

**If the task is not finished,** after three rounds by default or at the first agent error, `tdn` exits with 1 and
prints what failed, and any command that needs your approval. Your branch is unchanged, the card stays `active`, and
the work stays on the task branch, which is left checked out. Continue it with `tdn resume`, or delete the branch and
start again. `tdn run` refuses to start from a task branch, so switch back to your own branch before the next task.

**To keep cards and receipts private,** use `tdn init --private`, or add `.tildone/` to `.git/info/exclude`
yourself. `tdn` then writes the same files and never commits them. Receipts leave out command output, because it
can contain secrets.

## Run several tasks

Several arguments are the ids of cards, which run one after another. `tdn run "<request>"` writes one card and starts
it at once, so write the cards of a list yourself. Each one is a file in `.tildone/tasks/`, named after its `id`.
This is `.tildone/tasks/add-csv-export.md`:

```markdown
---
id: add-csv-export
title: Add CSV export
status: open
deps:
- split-report-module
done_when:
- python3 -m unittest discover -s tests
---

`python3 -m report --csv` prints the same rows as the text report, after a line with the column names.
Add tests for a value that contains a comma or a quote.
```

- All five fields are needed. An `id` may hold only `a-z`, `0-9` and `-`.
- `deps` lists the ids that must be done first. Without any, leave `deps:` alone on its line.
- `done_when` lists the checks, at least one. The `checks` in `.tildone/config.json` are not added to a card that
  already exists, so repeat them.
- The text below the fields is what the agent gets. Without it, the agent gets the title.

You can commit the cards first, but need not. Then name them:

```bash
tdn run add-csv-export split-report-module
```

`tdn` looks at the whole list before it starts and refuses it if one card does not fit: every card must be `open`, and
every dependency must be `done` or on the list. It prints the order: each card comes after those it depends on, and
otherwise in the order that you gave. Here `split-report-module` runs first. Each card is a run as above, with its own
branch and receipt, and is delivered to your branch before the next one starts. You are asked nothing on the way.

**The first card that is not finished stops the list.** The cards before it stay delivered, its own work stays on its
task branch, and `tdn` prints which cards are left. `tdn resume` finishes that card and goes on with the others. If you
delete the task branch, `tdn resume` starts the card again. Two kinds of card need you first: set a private card back to
`open`, and write a card that was never committed again, because its only copy was on that branch.

**If a card that is still to come changes during the work,** `tdn` stops and names the file. The agent might have
marked it `done` or changed its checks. Read it, then use `tdn resume`.

**To drop a list,** delete the file that remembers it. No card and no branch changes:

```bash
rm "$(git rev-parse --absolute-git-dir)/tildone/list"
```

A new list cannot start before the earlier one is finished or dropped. `tdn run` and `tdn fix` with one task can.

## Open a pull request

```bash
tdn run "Add CSV export" --check "python3 -m unittest discover -s tests" --pr
```

With `--pr`, `tdn run` and `tdn fix` leave your branch as it is. When every check has passed, `tdn` pushes the task
branch to GitHub, opens a pull request, deletes the local task branch and prints the address. It does not wait for CI,
a review or the merge.

**Tried on the real GitHub with two small tasks,** and with the real Claude Code. One run opened its pull request. In
the other, opening it failed at first; `tdn resume` then opened exactly one, without a new agent session. Not tried
there: a private card, `tdn fix --pr`, and a repository that you may not push to. The tests cover these only with a
local repository and a stand-in for `gh`.

It needs GitHub's command [`gh`](https://cli.github.com), logged in, and a branch that follows a branch on github.com
and is at the same commit. `tdn` checks this, and that the push would be accepted, before it starts the agent. It takes
one task, not a list; a [group](#deliver-several-tasks-together) can become one pull request. There is no key for it in
the configuration files.

**What others can see.** The pull request holds the commits, the card and the receipt. For a private card it holds
only the commits: the branch on GitHub gets a random name, the title is the subject of a commit, and the text lists the
subjects and says how many checks passed. `tdn` stops before the push if a commit message contains the name of the
local task branch, as the message of a merge does. It cannot judge what else the agent wrote into its commits.

**It needs no approval.** `tdn` pushes the work itself. `--allow` is only for what the agent sends out. The receipt
lists those approvals, also the ones from your user file, so a pull request with a committed card shows them. In one for
a group, they are in the receipts of the tasks. One for a private card does not show them.

**If the push or the pull request fails,** `tdn` exits with 1. `tdn resume` looks at GitHub and continues from there. It
never overwrites the remote branch and never opens a second pull request for the same work.

**Until the merge,** a committed card is `done` only in the pull request. It cannot run again while your repository
knows its branch on GitHub, and cards that depend on it wait until you have pulled the merge. A private card is `done`
at once; before a card that depends on it starts, `tdn` asks GitHub whether the pull request is merged. To start a task
again after its pull request was closed, delete the branch on GitHub and run `git fetch --prune`. Set a private card
back to `open` instead.

## Deliver several tasks together

A group carries several cards to one shared delivery. Your branch gets nothing until every task is done and all checks
pass together. Tasks can run at the same time, each in a working tree of its own. A failure holds back the whole
group, so prefer a [list](#run-several-tasks) unless the work should be reviewed or released as one piece.

**Tried once with the real Claude Code,** with three small cards and `--jobs 2`. Two of them changed the same line, an
agent resolved the conflict in its own worktree, and all three were delivered together. Not tried there: `tdn resume`
after a task or the checks on the whole group failed, and a group with `--allow`, `--pr` or `setup`. The tests cover
these only with stand-ins for Claude Code and `gh`, so begin with two small cards.

Groups are off until the project file or your user file turns them on. The project file can also name one command,
`setup`:

```json
{"groups": true, "setup": "uv sync --locked"}
```

Commit it together with the cards, which are the same as for a list, and name them:

```bash
tdn group add-csv-export split-report-module --jobs 2
```

1. Each task starts on a group branch, `tdn-group/add-csv-export`, once the cards that it depends on are there. It works
   in a new Git worktree beside your repository, such as `../<repository>.tdn.add-csv-export`.
2. A task that passes is added to the group branch. If another task was added since its checks ran, `tdn` merges that
   work first and runs them again. Conflicts go to the agent. Then the worktree is removed, with every file in it that
   Git does not track.
3. When every task is there, `tdn` runs the checks of all cards and of the project once more, on the final commit.
4. Your branch moves to that commit, or with `--pr` one pull request gets it. The receipts of the tasks are in it, and
   one for the group.

`--jobs` says how many agents may work at the same time; without it, one does. Each uses your account. You can go on
in your own working tree meanwhile. Without `--pr`, your branch must be checked out there in the end. If it moved, `tdn`
says where to merge it.

**A new worktree has only what is committed.** Installed dependencies and files such as `.env` are missing. `setup` is
the command that prepares it. It runs before every run of the checks, with your permissions, so it should be quick when
there is nothing to do. Worktrees do not separate ports, databases or caches, and an activated Python environment that
has your project installed in editable mode still points to your own working tree.

**If a task is not finished,** no other task starts, those that run go on to their end, and your branch does not
change. Ctrl-C stops all of them. `tdn resume` in your own working tree continues the group; give `--jobs` and
`--allow` again.

**If the checks fail on the whole group,** `tdn` starts no agent, because no card describes the repair. Commit one in
the worktree that the message names, by hand or with `tdn run "<what to fix>"` there. Then use `tdn resume` in your
own working tree.

Cards that Git ignores cannot be in a group. `tdn run` and `tdn fix` refuse a card of a group that is not finished. When
you give another list or group, `tdn` shows the commands that drop the earlier one.

## Fix a bug

```bash
tdn fix "The total ignores the discount" --check "python3 -m unittest discover -s tests" --expect "110.00"
```

This is a run that must show the bug before it fixes it:

1. The agent adds a test for the bug and commits it, without fixing anything. A check that passed before any work must
   now fail. A timeout does not count.
2. The failure is confirmed, as below.
3. A new agent session fixes the bug. The task is done when every check passes, as in a run.

At least one check must pass before the work begins and be able to run the new test, so give the command for the whole
test suite. The receipt adds which commit showed the bug, which checks failed there, and who confirmed it.

**There are three ways to confirm that the failure is the bug:**

- `--expect TEXT`: every check that newly fails must have this text in its output. If it does, `tdn` goes on without
  asking. Choose text that a broken test would not print, such as the wrong value.
- Without `--expect`, `tdn` shows the end of the output and the files that changed, and asks you. No answer is no.
- `--repro CMD`: you already have a command that fails because of the bug. `tdn` runs it before any work, applies
  `--expect` or asks you, and starts the agent with the fix.

**The files of the reproduction are frozen.** If the fix changes one of them, the task is not done, and the agent is
told to restore it. If your own branch changes one in the meantime, the task ends, and you start again from there. With
`--repro` nothing is frozen, because `tdn` cannot know which files the command reads. So look in the receipt's list of
changed files for the ones that your command uses.

**If the bug is not reproduced,** or you answer no, nothing is fixed. `tdn` exits with 1, your branch is unchanged and
the work stays on the task branch. Correct the test there, commit it and use `tdn resume`, or start again with a better
description. A wrong test that was confirmed cannot be changed later; start again.

## Resume

```bash
tdn resume              # the only unfinished task, list or group
tdn resume add-csv-export
```

This continues a task that failed, was interrupted, or lost its terminal. It ignores what the last run said and
judges the repository as it is now:

- If the work is committed and the checks pass, it closes the task without starting the agent. So you can also
  fix the last problem by hand, commit, and resume.
- Otherwise it starts a new agent session with the task and the problems it just found. Uncommitted work on the
  task branch is kept for that session. The limit on rounds starts again.
- For `tdn fix`, it also knows whether the bug was already shown and confirmed. If not, it first judges what is on the
  task branch as a test for the bug, and may ask you again.
- If the work was already delivered, it only cleans up. If someone merged the task branch before the checks
  passed, it says so and changes nothing.
- Approvals do not carry over. Give `--allow` again if the work still needs it. If an unapproved command was blocked,
  `tdn` has printed the `tdn resume` command that approves it. If only the delivery is left, or the last checks of a
  group, no agent starts, and `--allow` changes nothing.
- For a list of tasks, it finishes the interrupted card first and then starts the ones that are left, from your branch
  as it is now. A card that is `done` by then is skipped. The id of any card on the list stands for the whole list.
- For a group, it checks the unfinished tasks in their worktrees, starts the ones that are left, and runs the checks on
  the whole group again. It never deletes a worktree or a task branch with work that the group branch does not have.

**If your branch moved** in the meantime, `tdn` does not deliver work that was never checked together with the
new commits. Merge your branch into the task branch and resume:

```bash
git switch tdn/add-csv-export
git merge main
tdn resume add-csv-export
```

**If you stop `tdn`,** with Ctrl-C or by closing the terminal, it also stops the agent or the check that is running, and
the commands that they started. A time limit does the same. A command that was already detached goes on, for example a
server started with `&` by a shell that has ended, so look for it yourself.

**Limits.** What `tdn` needs to continue is kept in the Git directory, under `tildone/`. A task can therefore be
resumed only in the working tree where it started, not in another clone. Only one `tdn` can work in a working
tree at a time. If `tdn` was killed and its agent is still running, `tdn resume` refuses until the agent ends,
and names the lock file so you can find the process.

## Configuration

Two optional JSON files. The project file wins over the user file, and command-line options win over both.

- User: `~/.config/tildone/config.json`, or `$XDG_CONFIG_HOME/tildone/config.json` if that variable is set.
- Project: `.tildone/config.json`, written by `tdn init`.

| Key | Value | Default |
|---|---|---|
| `checks` | list of commands that every new task must pass; project file only | none |
| `attempts` | rounds the agent gets | 3 |
| `agent_timeout` | seconds for each round | 3600 |
| `check_timeout` | seconds for each check | 600 |
| `allow` | list of outbound commands that you approve for every repository; user file only | none |
| `groups` | `true` lets `tdn group` run | `false` |
| `setup` | command that prepares a new worktree of a group before the checks; project file only | none |
| `rules` | object with one entry for each rule, as below | the built-in rules are on |

| Entry in `rules` | Effect |
|---|---|
| `"unbounded-wait": false` | turns the rule off; the receipt says so |
| `"unbounded-wait": true` | in the project file, turns on again what the user file turned off |
| `"unbounded-wait": {"message": "..."}` | replaces the text the agent gets; `{loop}` stands for the blocked loop |
| `"unapproved-outbound": ...` | the same three, with `{command}` for the blocked command; only the user file can turn it off |
| `"my-rule": {"command": "..."}` | adds a rule of your own; user file only |

A key or value that `tdn` does not know is an error, and nothing starts. `tdn` reads the files once, when it
starts. A task whose agent changes the project file is not finished until the file is as it was.

A task keeps the project file it started with, also when you resume it. To change a limit or a rule for a task
that is already open, use the user file or the command line; `tdn resume` reads those again.

### Add a rule

A rule is any program that speaks the protocol of Claude Code's `PreToolUse` hooks. It gets the call as JSON on
stdin before each Bash command. Exit 0 lets the command through; exit 2 blocks it, and the agent gets what the
program wrote to stderr.

```python
#!/usr/bin/env python3
import json
import sys

if "npm publish" in json.load(sys.stdin)["tool_input"]["command"]:
    sys.stderr.write("Do not publish the package. Go on without it.\n")
    sys.exit(2)
```

Name it in the user file. The command runs in a shell:

```json
{"rules": {"no-publish": {"command": "~/my-rules/no-publish.py"}}}
```

A project file can name only built-in rules. It cannot add one, because cloning a repository must not install a
program that runs on every command.

**Read a cloned repository's `.tildone/config.json` before you use `tdn` in it.** Its `checks`, and in a group its
`setup`, are shell commands that run with your permissions, before and after the agent's work.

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
