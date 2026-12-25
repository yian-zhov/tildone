# TilDone design

Status: the first version's scope is decided. The README says which parts work today.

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
| 3. Workflows | run and resume | yes |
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

## Open questions

1. Where `tdn` completes more than a plain session, if anywhere. Two suites, fourteen tasks in all, found no
   difference; see [evaluation.md](evaluation.md).
