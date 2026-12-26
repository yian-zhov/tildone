# TilDone design

Status: the first version's scope is decided, and [`tdn fix`](#fix) is added to it. The README says which parts work
today.

## Problem

An agent session can end at any time, and its report is not evidence. Three failures can follow. How often they
happen depends on the model and the task; the [evaluation](evaluation.md) did not see them in uninterrupted work:

1. **It stops early.** Work ends when the session does, not when the task is done.
2. **It loses its place.** A new session trusts old notes instead of checking the real state.
3. **It claims without proof.** "Done" is a sentence, not evidence.

Prompts help, but a prompt is advice. Where a machine can judge a rule, the rule should run.

## Goals

- A new user gets one finished, verified task without writing any configuration.
- Interrupted work resumes from the actual state of the repository.
- Every closed task has a receipt a person can read.
- A bug fix can be required to show the bug first.
- Personal configuration plugs in without a fork.

## Non-goals for the first version

- Running agents across several machines.
- Pull request stacks, review bots and merge queues.
- Requiring tasks to be grouped.
- Running several tasks in parallel. Cards record dependencies from the start, so this can follow.
- Formal models such as TLA+.
- Supporting every agent. Claude Code comes first; the core avoids depending on it.

## Layers

| Layer | Holds | Installed by default |
|---|---|---|
| 1. Core | configuration, hook runner, receipts | yes |
| 2. Rules | a few enforced rules, one page of principles | yes |
| 3. Workflows | run, fix and resume | yes |
| 4. Packs | optional features, such as task groups | no |
| 5. Personal configuration | a user's own settings, rules and packs | user supplied |

A layer may depend only on the layers above it in this table. Nothing in layers 1 to 4 may name a
user's project, machine or path. Each layer has a short index, so an agent reads details only when it
needs them.

## The task card

One Markdown file per task. Five fields are required:

| Field | Meaning |
|---|---|
| `id` | stable identifier |
| `title` | the task in one line |
| `status` | `open`, `active`, `blocked` or `done` |
| `deps` | ids that must be done first; may be empty |
| `done_when` | checks that decide whether the task is done |

`tdn run "<request>"` writes the card, so nobody has to learn the format first.

Cards live in `.tildone/tasks/` and receipts in `.tildone/receipts/`, committed with the work, so another
person or machine can pick it up. To keep them private, have Git ignore `.tildone/`, for example in
`.git/info/exclude`. TilDone then uses the same files and never commits them.

## Three ways to work

The first version covers the first way. The other two come later.

1. **One task (default).** Describe it; TilDone creates the card.
2. **Several tasks.** Dependencies decide what can run in parallel.
3. **Groups (optional pack).** Related tasks share one acceptance and one approval. This suits teams
   where a reviewer's attention is the scarce resource.

## Run

`tdn` drives the run. It starts the agent, runs the checks itself and decides whether the card closes. The
agent does the work, but its own word is never the evidence.

1. **Intake:** create or read the card. Ask only when the answer changes the result.
2. **Plan:** settle the checks behind `done_when`. The user gives them, or the agent proposes them and the
   user accepts them. Run them once before any work, so the receipt shows what the change made pass.
   If they all pass already, say so: they cannot show that the task was done.
3. **Build:** the agent makes and commits the change on the task's own branch.
4. **Verify:** run the checks on the committed work. Failures go back to the agent, up to a fixed number of
   attempts.
5. **Close:** write the receipt and mark the card `done`. A failed or skipped check keeps it open.

The first version delivers directly to the branch the user chose. Pull request delivery is a later pack.

## Resume

`tdn resume` does not trust what the last run said. It judges the repository as it is now, and starts the
agent only if something is still missing.

1. Find the interrupted task. If more than one fits, ask; never pick the most recent by default.
2. Refuse while the earlier run, or an agent it started, is still working in the same directory.
3. Check the real state: the branch, its commits, uncommitted changes and the target branch.
4. Run the checks. If everything passes, close the task without starting the agent.
5. Otherwise start a new agent session with the task and the problems found now. Earlier errors are clues,
   not facts, so they are not passed on.

If the target branch moved, the user merges it into the task branch and resumes. The checks then run on the
merged work.

What a run needs to continue (target, base commit, results before the work, session ids) is kept inside the
Git directory. It never enters history, so a run can be resumed only in the directory where it started.

## Fix

`tdn fix "<bug>"` is a run that must show the bug before it fixes it. A test written after the fix may pass for any
reason; a test that failed on the old code and passes on the new code is evidence.

| Option | Meaning |
|---|---|
| `--check CMD` | as in `tdn run`; repeatable |
| `--expect TEXT` | one line of printable text that the failing output must contain; if it does, `tdn` goes on without asking |
| `--repro CMD` | a command that already fails because of the bug; the reproduce step is skipped |
| `--attempts`, `--agent-timeout`, `--check-timeout` | as in `tdn run`; each step below gets `attempts` rounds |

Instead of a description, the id of an open card works as in `tdn run`. Exit codes are also the same.

### Steps

1. **Intake and plan**, as in a run: settle the checks, run them once, create the branch and commit the card. When
   the agent proposes the checks, `tdn` tells it that a test for the bug will follow, so it should propose
   commands that pass now and will run that test.
2. **Reproduce:** the agent adds a test that fails because of the bug, commits it and does not fix anything. `tdn`
   runs the checks on that commit and judges the failure, as below. Problems go back to the agent.
3. **Fix:** a new agent session gets the bug, the failing checks and the list of frozen files. This step is the
   build and verify of a run: it needs a new commit after the reproduction, and then every check must pass,
   those that showed the bug included.
4. **Close**, as in a run. The target branch gets the separate commits, so a check fails at one point in its history.

The agent does not name a command that shows the bug. The reproduction must make one of the card's own checks
fail. So `tdn` runs only commands that the user gave or accepted, the agent is allowed to run the same ones, the
card needs no change after the work began, and the new test is part of the project's checks from then on.

If every check already fails before any work, none of them can show the bug. `tdn` then exits with 2 before it
starts the agent on the task.

### What counts as a reproduction

A check is any shell command, so its exit code cannot tell a failed assertion from a broken import. `tdn` therefore
judges two things: that the new commit changed the result, and what the output says.

- At least one check that passed before any work must now exit with a code other than 0. A check that already
  failed proves nothing and is ignored in this step.
- A crash counts, because a crash can be the bug. A timeout does not: a slow machine looks the same. A check that
  passed before and now times out goes back to the agent, also when another check shows the bug. A test for a hang
  needs its own, shorter limit.
- The reproduction must change at least one file outside `.tildone/`. Without that, the tree is the old one, and a
  check that fails now is only unstable.
- With `--expect`, every check that passed before and fails now must contain the text. It is compared as plain
  text, with case, against all of the output, standard error included. A check that fails without it, such as a
  linter that rejects the new test, goes back to the agent. After the freeze it could not be repaired.
- Without `--expect`, `tdn` shows the last lines of each such failure and the files that the reproduction added,
  changed or deleted, and asks: `Do all of these failures show the bug? [y/N]`. No answer, as without a terminal,
  is no.

With `--expect`, `tdn` prints the same output and files, but does not wait. The text should be something that a
broken test would not print, such as the wrong value. The agent is told the text, so `--expect` catches a wrong
reproduction, not a forged one.

**If the user says no** to a reproduction, the command ends with exit code 1. The agent does not try again,
because only the user knows what was wrong. The user can correct the test, commit and resume, or start again with a
better description.

**If the rounds run out without a reproduction,** nothing is fixed. The command ends with exit code 1, the card
stays `active` and the work stays on the task branch. The target branch does not change.

### A command that already fails

`--repro CMD` adds the command to the card's checks. If there are no others, the agent is not asked to propose any.
For an existing card, which keeps its own checks, the command must be one of them.

`tdn` still runs it on the old code, in the run before any work. It must exit with a code other than 0, and
`--expect` or the question applies to its output. Otherwise `tdn` exits with 2 and has created nothing.

There is no reproduction commit in this case, so no file is frozen. `tdn` cannot know which files a command reads.
The receipt says so.

### Freeze

The files that the reproduction added, changed or deleted are frozen: those that `git diff <target>...<reproduction>`
names when it is confirmed, outside `.tildone/`. The list is saved then: once the target contains the reproduction
commit, the same command names nothing. When the fix is judged, each must be the same, byte for byte, as in the
reproduction commit; a deleted file must still be missing. `tdn` compares the two commits, not the working tree. If
a frozen file differs, the task is not done. The agent is told which files, which commit to restore them from, and
to fix the bug elsewhere.

`tdn` cannot tell a test from product code. The agent is told to change only tests in the reproduce step, and the
freeze is enough to enforce what matters: a product file changed there can no longer hold the fix, and damage
done there to make a test fail would have to stay in the finished work. The files are also shown and recorded. A
wrong reproduction that was confirmed costs a new task.

The freeze does not stop a change elsewhere that keeps the test from running, such as a new test configuration.
The receipt lists all changed files, so a reviewer can see it.

If the target branch changes a frozen file (`git diff <reproduction>...<target>`), the task stops with exit code 1,
before the agent gets another round and whether or not the branch was merged. Restoring the file would undo someone
else's work, and accepting it would break the freeze. The user starts again from the new target, so the message does
not offer `tdn resume`.

### Receipt

The receipt gets a `Reproduction` section:

| Field | Value |
|---|---|
| Commit | the reproduction commit; with `--repro`, the base commit |
| Failed there | each check that showed the bug, with its outcome and time |
| Confirmed by | `the user`, or `expected text` followed by the text |
| Frozen files | each file and whether it was added, changed or deleted; with `--repro`, `none` |

The failing output is not in the receipt, because it can contain secrets. The note that every check passed before
any work is left out, on the terminal too: here that is the normal start.

### Resuming a fix

`tdn resume` needs no new option. The saved state gets three fields: whether the task is a fix, the expected text,
and the confirmed reproduction (its commit, the failed checks with outcome and time, and the frozen files). Who
confirmed it follows from the expected text. The last field is saved only after confirmation, and it decides where to
continue:

| Interrupted | What resume does |
|---|---|
| while reproducing, or while waiting for the answer | judges the branch as a reproduction: runs the checks, then matches the text or asks again; starts a new session only if there are problems |
| after confirmation, while fixing | judges the branch as a fix, frozen files included; closes the task, or starts a new session to fix the bug |

If the branch no longer contains the confirmed reproduction, resume stops and says which commit to restore.

State written by an earlier version has none of the three fields. They default to "not a fix", which is what those
tasks are, so they resume as before.

### Not included

- Fixing without a reproduction, or an option to skip or replace a confirmed one.
- Repeated runs for a bug that appears only sometimes. One failure and one pass are the evidence.
- Recognizing test frameworks, test files or kinds of failure.
- Getting past a commit hook that refuses a failing test. In such a repository the reproduction cannot be
  committed, and the task ends as not reproduced.

## Rules

A rule can block an action only if it meets all of these:

- it comes from a real failure;
- a machine can judge it without guessing;
- its message says how to fix the problem;
- its false-positive rate is measured and acceptable;
- it is useful outside the project it came from.

| Kind | Example | Treatment |
|---|---|---|
| Clear verdict | a wait loop with no upper bound | block |
| Only a sign | "done" with no recorded check | ask for evidence |
| Needs judgment | "fix the root cause" | documentation |

Rules can also be retired. When one no longer earns its cost, it is removed and the reason is recorded.

The first rule blocks unbounded waits; [rules.md](rules.md) has its measured error rate. Closing without
evidence needs no rule, because `tdn` decides that itself. The next candidate is unapproved outward or
destructive actions.

## Configuration

Two optional JSON files, both with the same keys. Precedence, lowest to highest: defaults, user, project,
command line.

- User: `~/.config/tildone/config.json`, or under `$XDG_CONFIG_HOME`.
- Project: `.tildone/config.json`, written by `tdn init`.

| Key | Meaning |
|---|---|
| `checks` | commands every task in the project must pass, in addition to its own; project file only |
| `attempts`, `agent_timeout`, `check_timeout` | the limits of a run |
| `rules` | by rule name: `false` turns a rule off, `{"message": ...}` replaces its text, `{"command": ...}` adds a rule |

An added rule is any program that speaks Claude Code's hook protocol, so rules can live in another repository
and in any language. Only the user file may add one: cloning a repository must not install a hook. The receipt
names the rules that were on and the default rules that were off.

An invalid configuration is an error that names the file and the key. It is never silently ignored.

## Setup

`tdn run` works without setup. `tdn init` checks that the repository and Claude Code are ready, asks for the
project's own checks and writes the project file. With `--private` it also keeps `.tildone/` out of Git.

## Evaluation

Run the same tasks with and without TilDone, several times each. Report completion rate, false claims of
completion, false blocks, time and cost. Publish losses as well as wins.

## Decisions

| Decision | Reason |
|---|---|
| Python 3.9 or later, standard library only | runs from a clone, with nothing else to install |
| Cards live in the repository and can be kept private | work can move between people and machines |
| Grouping is optional | one person with one task should not pay for a team's process |
| The first version is run, resume, a few rules and the evaluation | the smallest set that shows the whole idea |
| Resume checks first and uses a new agent session | the old session may be missing, or wrong about the state |
| `tdn` starts the agent and runs the checks | the party that did the work should not also judge it |
| A fix is a separate command with its own reproduce step | most tasks are not bugs, and a run should not guess |
| A reproduction must fail one of the card's own checks | the agent should not choose the command that judges it |
| The expected text or the user confirms a reproduction | an exit code does not say why a command failed |
| The reproduction's files are frozen | a test that changes with the fix does not show that the fix worked |

## Open questions

1. Where `tdn` completes more than a plain session, if anywhere. Two suites, fourteen tasks in all, found no
   difference; see [evaluation.md](evaluation.md).
