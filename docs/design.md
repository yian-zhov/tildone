# TilDone design

Status: the first version's scope is decided. [`tdn fix`](#fix), [several tasks](#several-tasks) in one run, delivery
as a [pull request](#pull-requests), the rule for [unapproved outbound commands](#unapproved-outbound-commands) and
[task groups](#task-groups) are added to it. The README says which parts work today.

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
- Pull request stacks, review bots and merge queues. One task can be one [pull request](#pull-requests).
- Requiring tasks to be grouped.
- Running tasks in parallel by default. [Several tasks](#several-tasks) run one after another; only an optional pack,
  [task groups](#task-groups), can run them side by side.
- Formal models such as TLA+.
- Supporting every agent. Claude Code comes first; the core avoids depending on it.

## Layers

| Layer | Holds | Installed by default |
|---|---|---|
| 1. Core | configuration, hook runner, receipts | yes |
| 2. Rules | a few enforced rules, one page of principles | yes |
| 3. Workflows | run, fix and resume | yes |
| 4. Packs | optional features, such as [task groups](#task-groups) | shipped, but turned off |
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

`tdn run "<request>"` writes the card, so nobody has to learn the format first. Only a run of
[several tasks](#several-tasks) needs cards that already exist.

Cards live in `.tildone/tasks/` and receipts in `.tildone/receipts/`, committed with the work, so another
person or machine can pick it up. To keep them private, have Git ignore `.tildone/`, for example in
`.git/info/exclude`. TilDone then uses the same files and never commits them.

## Three ways to work

The first two ways work without any configuration. The third is turned on by a key.

1. **One task (default).** Describe it; TilDone creates the card.
2. **[Several tasks](#several-tasks).** Name their cards. Dependencies decide the order, and each task is delivered
   before the next one starts.
3. **[Groups](#task-groups) (optional pack).** Related tasks share one acceptance and one delivery, which can be
   one pull request. This suits teams where a reviewer's attention is the scarce resource.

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

The work goes directly to the branch the user chose. With `--pr`, it goes to a [pull request](#pull-requests) instead.

### When a run is stopped

Ctrl-C, SIGTERM, a closed terminal or a time limit stops the agent or the check that is running, and every process below
it. Claude Code starts each command in a session of its own, so killing the agent's process group is not enough. `tdn`
reads the list of processes, pauses what belongs to the agent and reads the list again, until nothing new appears. Only
then does it kill them. More signals in the meantime change nothing.

If `ps` cannot list the processes, `tdn` kills those it knows and says that some commands may still be running. Two
kinds of commands can go on without such a message:

- A detached one. Its parent has ended, for example the shell that started it with `&`, so no list shows that it belongs
  to the agent.
- One that runs as another user, for example under `sudo`.

When an agent or a check ends by itself, `tdn` only kills what is left in its process group. A command in a session of
its own goes on, because the agent may have started it to stay, such as a server.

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

[Resuming a list](#resuming-a-list) says how several tasks are resumed.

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

## Several tasks

`tdn run a b c` takes several open cards to a verified finish, one after another. Each card is a run of its own, with
its own branch, agent sessions and receipt. What is new is the order, and a list that remembers which cards belong
together.

With two or more arguments, each one must be the id of a card. One argument is a request or an id, as in
[a run](#run). `--attempts`, `--agent-timeout` and `--check-timeout` apply to every card, wherever they stand between
the ids. The cards already have their checks, so `tdn` asks nothing on the way.

### Before the first card

`tdn` looks at the whole list before it runs anything. If one card does not fit, it exits with 2 and has created
nothing. It goes through these conditions in this order and names the first one that fails:

1. The repository is ready, as for one task: a branch that can receive the work, and no uncommitted files.
2. Every argument is the id of a card that can be read. Otherwise the message names the argument, and says that several
   arguments are read as ids and that a description needs quotes. This is what `tdn run add csv export` gets, so it
   comes before anything else about the cards.
3. No earlier list is unfinished; see [One list at a time](#one-list-at-a-time).
4. There is no `--check`, because the cards have their own checks, and no id is given twice.
5. Every card is `open` and has no task branch, and Git ignores all of its files or none.
6. Every dependency is `done` or on the list. The message names the card, the dependency and its status, or why the
   dependency cannot be read. `tdn` does not add it by itself.
7. No cards wait for each other. The message shows the circle, such as `a -> c -> a`.

The checks on the cards are not run at this point. Their results count only on the code that the earlier cards leave.

### Order

A card comes after all of its dependencies on the list. Where that leaves a choice, the card written first goes first.
So if `a` depends on `c`, then `tdn run a b c` runs `b`, `c`, `a`. `tdn` prints the order before it starts, and keeps to
it.

### Each card

A card starts when the one before it is delivered and its branch is deleted. It starts as with `tdn run <id>`:

- It begins at the target branch as it is then, with the earlier cards' work in it. That is also where its checks run
  before any work.
- The card is read again. It must be `open`, and all of its dependencies must be `done`.
- The configuration files are read again, so each card keeps the project file that it started with. Once there are
  [approvals](#approval), the user file is read only once for the whole list.
- Uncommitted files stop it, with one exception: untracked files that were there after the last checks of the card
  before it. Many checks leave such files, and `tdn` already does not count them as the agent's.

**The cards still to come must not change while the agent works.** An agent might mark the next card `done`, or edit its
checks. Git shows this only for a committed card. So `tdn` compares the files of the cards still to come before and
after the work on each card. If one differs, `tdn` does not go on: it exits with 2, names the file and asks the user to
read it. The user may have made the edit, so `tdn` does not undo it, and `tdn resume` takes the card as it is then. If
the work on the card ends in another way, the changed files are named too. Only when `tdn` itself is killed is there no
comparison.

### When it stops

The first card that is not finished stops the list. The cards before it stay delivered. The exit code is the one that
this card would give alone:

| What happened | Exit code | What is left |
|---|---|---|
| every card is `done` | 0 | the target branch is checked out; no list |
| the work on a card failed | 1 | its task branch, checked out, and its card, `active` |
| a card could not start, for example because its checks change tracked files | 2 | the target branch, checked out, with any files that its checks changed; no branch or state for this card |
| Ctrl-C, or the terminal was closed | 130 | as for a failure during the work; as for a card that could not start before it |

In the end `tdn` prints which cards are done, where it stopped and which cards are left. A card that changed during the
work is not called done, whatever it says now. If the card where it stopped has no unfinished work, `tdn` also prints
the `tdn resume` command; otherwise the message for one task already has it. If the first card of a new list cannot
start, no list is saved, and the user gives the same command again.

### What is saved

The state of each task stays as it is, so state that an earlier version wrote resumes as before. A list adds one file,
`tildone/list` in the Git directory:

| Field | Value |
|---|---|
| `cards` | all ids, in the order of the run |
| `target` | the branch that receives the work |
| `known` | the untracked files, outside `.tildone/`, that were there after the last delivered card's checks; empty before the first delivery |

It has no `.json` suffix, because every `*.json` there is the state of the card with that name, and a card may have any
id. The file is written when the first card starts, just before that card's own state. `known` is updated after each
delivery, before the task branch is deleted. The file is deleted when no card is left. It does not record which cards
are done: the cards say so.

### Resuming a list

`tdn resume` finishes the interrupted card and then goes on with the list. It takes two steps:

1. Every card on the list that has saved state and a task branch is resumed as for one task. If the user gave the id of
   one of them, that one is first. The files in `known` neither stop it nor count as its work. All other cards on the
   list count as still to come here, also those that are `done`: step 2 reads each of them again.
2. `tdn` switches to the target branch, if another one is checked out, and refuses uncommitted files as above. Then it
   goes through the list in order. It skips a card that is `done` and starts any other as described above.

| Situation | What follows |
|---|---|
| stopped in the middle of a card | step 1 checks the work and closes the card, or starts a new session |
| delivered, but the task branch is still there | step 1 only cleans up |
| stopped between two cards | step 2 starts the next one, also when another branch is checked out |
| the target branch moved while a card was open | step 1 stops with 1, as for one task; merge and resume |
| the target branch moved between two cards | the next card starts from it |
| a card that is left was finished in another way | it is skipped |
| a card that is left was edited | it is used as it is now; if a new dependency is not `done`, `tdn` exits with 2 and names it |
| a card that is left is missing or invalid | `tdn` exits with 2 and names the file, once it is that card's turn |
| the task branch of a failed card was deleted | the card starts again if it is `open` on the target branch; see below |
| every card is `done` | `tdn` says so, deletes the list and exits with 0 |

Deleting the task branch gives up the work, as for one task. A card that was committed before the run is then `open`
again. A private card still says `active`, and the user must set it back to `open`; the message says so. A card that was
never committed was only on that branch, so it is now missing.

Without an id, the list and the interrupted cards on it count as one candidate. If there is also an unfinished task that
is not on the list, `tdn` asks for an id, as it does today. Any id on the list stands for the list. The id of another
task resumes only that task and leaves the list alone.

### One list at a time

A working tree has at most one list. While it exists:

- `tdn run` with several cards exits with 2. The message shows the cards of the earlier list, and says that `tdn resume`
  continues it and that deleting the file, which it names, drops it. Dropping a list changes no card and no branch.
- `tdn run` and `tdn fix` with one task work as before, also for a card on the list. If they finish that card, the list
  skips it later. If they do not, it is an interrupted card on the list like any other.

### Receipts and private cards

A receipt does not change, and there is none for the list. Each one names the base commit, so the order can be seen.

With a private `.tildone/`, everything above holds: cards are read from the working tree, and Git does not touch them
when it switches branches. Cards that are not committed work too. Each one enters history with its own task.

### Not included

- Running cards in parallel. They share one working tree, and each card is checked with the earlier ones' work.
  [Task groups](#task-groups) are for that.
- `tdn fix` with several bugs. Whether a failure shows the bug can be a question to the user, once for each bug.
- An option for all open cards, or adding dependencies by itself. The user names the work that is started and paid for.
- Going on with unrelated cards after a failure. The failed work stays checked out, so that the user can look at it.
- Delivering all cards together. One failure would hold back work that is already verified. Whoever wants that asks
  for a [group](#task-groups).
- Writing the cards. A list runs without questions only because the user has already settled each card's checks.
- A command to change or drop a list. Deleting one file drops it, and `tdn run` starts a new one.

## Pull requests

`tdn run --pr` and `tdn fix --pr` deliver the verified work as a pull request on GitHub and leave the target branch
alone. The task is finished when the pull request is open, and the command exits with 0. `tdn` does not wait for CI, a
review or the merge, because they can take days and other people decide them.

`tdn` itself pushes the branch, and opens the pull request with GitHub's `gh` command. The agent is still told not to
push. `--pr` exists only on the command line: pushing publishes work, and a project file that came with a clone must
not turn that on.

`--pr` takes one task. With several cards `tdn run` exits with 2, because each card builds on the ones before it, and
their work would not be in the target branch yet. The message points to `tdn group`, because a
[task group](#task-groups) delivers several cards as one pull request.

### Before the work

A run that cannot deliver should not cost an agent session. If one of these conditions fails, `tdn` exits with 2 and
has created nothing:

1. The target branch has an upstream branch in a repository on github.com, and its remote also pushes there. The task
   branch is pushed to that repository, and the pull request asks to merge into that upstream branch.
2. `gh` is installed and can list the pull requests of that repository. This also shows that the user is logged in.
3. After a fetch, the target branch is at the same commit as its upstream. If it is behind, the work would start from
   old code. If it is ahead, the pull request would hold commits that are not part of the task.
4. The remote has no branch with the name of the task branch, also as far as Git here knows, and it accepts a push as a
   dry run. Git runs the project's own `pre-push` hook in a dry run too, so a hook that refuses the name shows up now.

`tdn` then prints the repository, the branch names and what will be visible there. It does not ask, because `--pr` is
the user's decision.

### What becomes visible

| | Committed card | Private card |
|---|---|---|
| Remote branch | `tdn/<id>` | `tdn/` and a random name, chosen once for the task |
| Commits | the work, the card and the receipt | the work only |
| Title | the card's title | the subject of the first commit; for a fix, the first one after the reproduction |
| Text | the card's text, and the receipt without the list of changed files | the subjects of the commits, the base and the verified commit, and how many checks passed |

The text never holds the output of a check, because it can contain secrets. The receipt of a committed card names the
[approved commands](#approval), so they are visible too. For a private card they are not, and the agent is told not to
quote them.

The id of a new card is made from its title, so a private card needs another branch name. Its checks are private too,
so the text only counts them. The local branch is still `tdn/<id>`, and Git writes that name into the message of a
merge commit. If a commit message contains it, `tdn` stops with exit code 1 before it pushes anything. It cannot judge
the rest of what the agent commits. It tells the agent that the commits will be published and must not quote the task.

### Delivery

When every check has passed, `tdn` closes the task on its own branch, pushes that branch and opens the pull request.
It then switches to the target branch, deletes the local task branch and prints the address of the pull request.

- **The target moved meanwhile.** The pull request is opened anyway. A direct delivery refuses here, because `tdn`
  moves the branch itself. The merge of a pull request is not in its hands, and the target can also move later. The
  text names the commit that was checked. Only if the target no longer contains the base commit does `tdn` stop with
  exit code 1.
- **The push or the pull request fails.** The command ends with exit code 1, and `tdn resume` continues from there.
  The closed task is not undone, because a push can arrive and still report an error.
- **The remote branch is never overwritten.** `tdn` does not force a push.

This step takes a verified commit, the place to deliver it, a title and a text, and knows nothing about cards. It
makes sure that the remote branch is at that commit and has exactly one pull request. A
[task group](#task-groups) uses the same step.

### Until the merge

A committed card is `done` in the pull request and still `open` on the target branch. The target branch shows it as
`done` after the merge and a pull. Until then:

- A card that depends on it cannot start, as for any dependency that is not `done`.
- The card itself cannot run again, with or without `--pr`. `tdn` refuses a card whose task branch it knows on a
  remote. A list stops there too.

A private card has no copy in the pull request. `tdn` writes the address of the pull request into the private receipt
and then marks the card `done`. When another card depends on it, `tdn` asks GitHub: the pull request must be merged,
and the target branch must contain the merge commit. It does not look for the task's own commits, because a squash
merge replaces them.

If a reviewer asks for changes, the user switches to the remote branch, commits and pushes, as with any pull request.
The receipt still names the commit that `tdn` checked, and `tdn` does not judge later ones. If the pull request is
closed without a merge, the user can start again: delete the branch on GitHub, run `git fetch --prune` and, for a
private card, set it back to `open`.

### Resuming a delivery

`tdn resume` needs no option. The saved state gets the place of delivery and, once the checks have passed, the commit
to deliver. State written by an earlier version has neither, so those tasks are delivered directly, as before.

Without a commit to deliver, the task is resumed like any other. With one, the state says what to deliver, and GitHub
says how far it came. `tdn` looks first for a pull request whose last commit is the one to deliver:

| Found on GitHub | What resume does |
|---|---|
| that pull request, open or merged | only cleans up |
| that pull request, closed without a merge | stops with 1; the user reopens it and resumes, or deletes the task branch to give up the work |
| no such pull request; the remote branch is at the commit | opens the pull request |
| no such pull request and no remote branch | pushes the branch and opens the pull request; stops with 1 if Git here still has the remote-tracking branch of an earlier push, because someone deleted the branch there |
| no such pull request; the remote branch is at another commit | stops with 1 and changes nothing |

So a second pull request is never opened. An earlier one from a branch with the same name ends at another commit and
is not mistaken for this one.

A hook or GitHub can refuse a push because of what is in the work. The user must then change it. The message says how
to remove the commit that closed the task; after that, `tdn resume` judges the branch like any interrupted task. A
commit to deliver counts only while it is the last one on the task branch.

Git keeps a remote-tracking branch only if the remote's fetch setting covers it. A clone of a single branch has none for
a task branch, so there `tdn` cannot see that a card is in a pull request, or that a pushed branch was deleted.

### Not included

- Waiting for CI or reviews, merging, or choosing how to merge. After a squash merge, the commits that the receipt
  names are only in the pull request.
- Stacks, review bots and merge queues.
- Pushing to a fork, and hosts other than GitHub.
- Draft pull requests, and the repository's pull request template.
- Changing an unfinished task from direct delivery to a pull request, or back.

## Task groups

`tdn group a b c` carries several open cards to one shared delivery. Each card is still a run of its own, with its own
branch, agent sessions and receipt. The difference from [several tasks](#several-tasks) is where the work goes:

| | `tdn run a b c` | `tdn group a b c` |
|---|---|---|
| a finished task goes to | the target branch, at once | the group branch |
| the target branch gets | one task after another | all tasks together, after a shared acceptance |
| tasks at the same time | one | one, or up to N with `--jobs N` |
| a task that fails holds back | itself and the tasks after it | the whole group |

A group suits work that should be reviewed or released as one piece. Otherwise a list is better, because a failure
costs less.

### Turning groups on

Groups are the first pack. A pack is shipped with TilDone and does nothing until the configuration turns it on, so
there is nothing to install. Without `"groups": true`, `tdn group` exits with 2 and names the key and both
configuration files. The project file may turn groups on too: that starts nothing, because a person still has to give
the command.

The key is needed to start a group, not to resume one.

### Before the first task

`tdn group` needs the ids of two or more cards. It takes the options of a run, and they apply to every card. `--check`
is refused, as for a list. The [conditions for a list](#before-the-first-card) hold, and these as well:

- Nothing is uncommitted, in `.tildone/` too. Each task works in a new checkout, which holds only what is committed.
- Git does not ignore `.tildone/`; see [Not included](#not-included-in-groups).
- There is no branch or directory with a name that the group needs.
- With `--pr`, the [conditions for a pull request](#before-the-work). The branch that is pushed is the group branch.

If one of them fails, `tdn` exits with 2 and has created nothing. Otherwise it prints the order, the `setup` command
and the number of agents that may work at the same time, each of which uses the account. Then it asks nothing more: a
question from one of several running tasks would be hard to answer.

### A working tree for each task

| | Name |
|---|---|
| group branch | `tdn-group/<first id>`, after the first card that the user named |
| task branch | `tdn/<id>`, as in a run |
| working tree of a task | `<repository>.tdn.<id>`, beside the user's working tree |
| working tree for the acceptance | `<repository>.tdn-group.<first id>`, in the same place |

The working trees are Git worktrees. They are not inside the repository, where its own tools would find every file
twice, and not inside the Git directory, which many tools skip or treat in a special way. The user's working tree
stays on the target branch.

A task starts when a place is free and all of its dependencies are on the group branch. It begins at the group branch
as it is then. Where there is a choice, the order is that of a list. Each line of output starts with the id of its
task.

**A new working tree has no ignored files**, so installed dependencies and files such as `.env` are missing. TilDone
does not guess how to get them. The project file may name one command, `setup`:

```json
{"groups": true, "setup": "uv sync --locked"}
```

- Like `checks`, it comes from the project file only and runs with the user's permissions, from the root of the
  working tree. It is printed before the group starts.
- It runs before every run of the checks in these working trees, because a merge or the agent can change what the
  project needs. So it should be quick when there is nothing to do.
- It is judged as a check that comes first: it has the same time limit, must not change tracked files and is in the
  receipt. If it fails before any work, the task cannot start. If it fails later, the agent is told.

`tdn` does not use it in the user's own working tree, so `tdn run` never runs it.

**What a working tree does not separate:** ports, databases, caches and anything else outside it. Tasks that share
these can disturb each other, which is one reason why the default is one task at a time. An active Python environment
that has the project installed in editable mode is another case: it points to the user's working tree, so the checks
would test that code. `setup` then has to create an environment of its own, and the checks have to use it.

### Adding a task to the group branch

A task that passes is added to the group branch, one at a time, and only as a fast-forward. If another task was added
since this one was checked, its checks ran on an older state. `tdn` then merges the group branch into the task branch
and runs the checks again. They always count for the tree that is added, as in a run.

If the merge has conflicts, `tdn` leaves them in the working tree of the task. The agent resolves and commits them,
like any other problem that goes back to it. If the checks fail after a clean merge, that goes back to the agent too.

When the task is on the group branch, `tdn` removes its working tree and its branch. Files that `setup` or the checks
left there go with it. `tdn` never removes the working tree of a task that is not on the group branch.

### Acceptance

When every task is on the group branch, `tdn` checks that branch out in a working tree of its own. There it runs
`setup`, all checks of all cards and the project's checks, each command once, on the final commit. This shows what no
single task shows: that the first card still passes with the last one's work.

If a check fails, the command ends with exit code 1 and the target branch does not change. `tdn` does not start an
agent, because no card describes the repair. The user goes to that working tree and commits a fix, by hand or with
`tdn run "<what to fix>"`, which delivers to the group branch like to any other. `tdn resume` in the original working
tree then runs the acceptance again.

### Delivering the group

- **Directly:** the target branch moves to the accepted commit, only as a fast-forward. It must still be checked out
  in the user's working tree. If it moved, the user merges it into the group branch, in the working tree for the
  acceptance, and resumes. The acceptance then runs on the merged work.
- **With `--pr`:** the group branch is pushed and becomes one [pull request](#pull-requests). The group is finished when
  that is open. A target branch that moved does not stop it, as for one task. The title is that of the first card with
  the number of the others, and the text is the group's receipt without the list of changed files. One review then
  covers the whole group.

Each card says `done` on the group branch as soon as its task is there, so that the cards that depend on it can start.
The target branch shows none of this until the group is delivered. In the end `tdn` removes the working trees and the
local branches that it made.

With `--pr`, the cards are still `open` on the target branch [until the merge](#until-the-merge) and a pull, and none of
them can run again before that. No task branch was pushed, so `tdn` looks at the cards on every group branch that it
knows on a remote, and refuses one that is `done` there. If the pull request is closed without a merge, the user deletes
the group branch on GitHub and runs `git fetch --prune`, as for one task.

Each task has its usual receipt, with the group branch as its target. The group adds one,
`.tildone/receipts/group.<first id>.md`: the cards, the accepted commit, each command with its result and time, and
the changed files. It is committed on the group branch before the delivery. It does not list [approvals](#approval),
because no agent works in the acceptance, and the tasks can have had different ones. They are in the receipt of each
task, which a pull request shows too.

### When a group stops

After the first task that is not finished, `tdn` starts no other. The tasks that are running go on to their end,
because their agents are already paid for, and are added to the group branch if they pass. The group is not delivered.

| What happened | Exit code |
|---|---|
| the group is delivered, or its pull request is open | 0 |
| the work on a task failed, the acceptance failed, or the delivery was refused | 1 |
| a task could not start, for example because `setup` failed | 2 |
| Ctrl-C, or the terminal was closed: every running task is stopped, as in [a run](#when-a-run-is-stopped) | 130 |

If several tasks are not finished, the first one that stopped decides. `tdn` prints which cards are on the group
branch, which are left, and the working tree of each unfinished task.

After Ctrl-C, `tdn` waits until the tasks have ended. A second Ctrl-C ends it at once; the tasks were already told to
stop, and `tdn resume` refuses until they have. While Git adds or removes a working tree, or moves the target, a signal
waits for the end of that command, so that no working tree is left half changed.

If only `tdn` itself is killed, the running tasks go on to their end, but no other is started and nothing is added to
the group branch. `tdn resume` refuses until they have ended.

### Resuming a group

`tdn resume` in the original working tree continues the group, and takes `--jobs` again, which it refuses for anything
else. The id of any card in the group stands for the group. As for one task, only the repository counts: the branches,
the working trees and the cards.

| Situation | What follows |
|---|---|
| a task was interrupted or failed | its work is checked in its working tree; a new agent session starts only if something is missing |
| a task passed but is not on the group branch | it is checked again and added |
| a task is on the group branch, but its working tree is still there | the working tree and the task branch are removed, unless there is a changed tracked file or a commit that the group branch does not have: then `tdn` exits with 2 and names it |
| a task has not begun | it starts as described above; if an unused working tree is left, it is replaced, unless it has uncommitted files or a commit: then `tdn` exits with 2 and names it |
| the user removed the working tree and the branch of a failed task | the task starts again |
| the user removed only the working tree | `tdn` exits with 2: without the saved state it cannot judge the branch; deleting that too starts the task again |
| the group branch is missing | `tdn` exits with 2 and says how to drop the group |
| every task is on the group branch | the acceptance runs, also if it passed before |
| the working tree for the acceptance has uncommitted files, or an unfinished repair | `tdn` exits with 2 and names it; files that the last acceptance left do not count |
| with `--pr`, the acceptance passed and the push or the pull request was interrupted | the delivery goes on as for [one task](#resuming-a-delivery), without a new acceptance |
| the group is delivered | `tdn` only cleans up |

In the working tree of a task, `tdn resume` exits with 2 and names the original working tree.

A group is saved in the same file as a list, with the group branch, the commit where it began and, for a pull request,
the place of delivery and the commit to deliver. So a working tree has at most [one list](#one-list-at-a-time) or group.
`tdn run` and `tdn fix` refuse a card of an unfinished group, because the target branch cannot show that the group
already has it. The state of a task is in the Git directory of its own working tree. It also names the original working
tree and the `setup` command.

To drop a group, the user removes its working trees, its branches and that file. `tdn` prints the commands when the
group branch is missing, and when a new list or group is given while this one is not finished. It does not run them,
because they can delete unfinished work. The tasks on the group branch are verified one by one, so the user can also
merge that branch by hand first.

### Not included in groups

- A private `.tildone/`. The state of a private card exists in one working tree only. Its `done` could not stay on the
  group branch until the delivery: the user's cards would call work done that the target branch does not have. Such
  cards can run as a list.
- Fixing bugs with `tdn fix`. Its question about the failure needs an answer while other tasks run.
- An agent that repairs a failed acceptance.
- Delivering the finished part of a group by itself.
- Going on with other tasks after a failure. The group cannot be delivered without the failed one.
- Choosing the number of tasks, installing dependencies, or giving each task its own ports or databases.
- Several groups in one working tree, groups of groups, and a file that describes a group. The command names the
  cards.
- Working on several machines.

## Rules

A rule can block an action only if it meets all of these:

- it comes from a real failure;
- a machine can judge it without guessing;
- its message says how to fix the problem;
- its false-positive rate is measured and acceptable;
- it is useful outside the project it came from.

| Kind | Example | Treatment |
|---|---|---|
| Clear verdict | a wait loop with no upper bound, a push | block |
| Only a sign | "done" with no recorded check | ask for evidence |
| Needs judgment | "fix the root cause" | documentation |

Rules can also be retired. When one no longer earns its cost, it is removed and the reason is recorded.

The first rule blocks unbounded waits, and the second one [outbound commands](#unapproved-outbound-commands) that the
user did not approve; [rules.md](rules.md) has their measured error rates. Closing without evidence needs no rule,
because `tdn` decides that itself. Destructive commands on the user's own computer were a candidate too, and
[did not qualify](#what-is-not-blocked).

### Unapproved outbound commands

The rule `unapproved-outbound` blocks a command that changes something outside this computer, unless the user approved
exactly that command. A task does not need one: `tdn` delivers the work itself, also as a
[pull request](#pull-requests), and already tells the agent not to push.

#### What is blocked

| Command | Except |
|---|---|
| `git push` in any form, also to force or to delete | with `--dry-run`; to a remote that is given as a path on this computer |
| `gh` when it creates, changes or deletes something on GitHub: pull requests, issues, releases, repositories, workflows and their runs, gists, secrets, variables, labels, caches | with `--dry-run` |
| `gh api` with a method that writes, with fields and no method (which `gh` sends as a `POST`), or with a GraphQL mutation | `gh api markdown`, which only renders text |

The commands are read as for `unbounded-wait`: also inside `$(...)`, `bash -c` and a heredoc for a shell. Text that
cannot be read is allowed.

#### Approval

Only the user can approve, in two places:

- `--allow "<command>"` on `tdn run`, `tdn fix`, `tdn group` and `tdn resume`; repeatable, and only for that one run of
  `tdn`;
- `"allow": ["<command>", ...]` in the user file, for every repository. `--allow` adds to this list.

The agent cannot approve, and neither can a project file: there, `allow` is an error, and so is turning this rule off. A
project file can still turn it on. `tdn` reads the approvals once, when it starts, also for a list or a group, and
prints them before the work. So an agent that edits the user file cannot approve anything for the next card.

**An approval is compared as text.** The whole text of the call must be the approved command, apart from spaces around
it, and the call must start in the root of the working tree in which `tdn` started the agent. For one task or a list,
that is the root of the repository; in a [group](#task-groups), it is the root of the task's own working tree. After
`--allow "git push origin docs"`:

| Call | Result |
|---|---|
| `git push origin docs` | allowed |
| `git push origin docs && git push origin main` | blocked |
| `cd ../other && git push origin docs` | blocked |
| `git push --force origin docs` | blocked |
| `git push origin docs 2>&1 \| tail` | blocked; the message says to run the approved command alone |

There are no patterns. An approval must be one line of printable text without `*`, which Claude Code would read as a
pattern. Anything else is an error before `tdn` creates anything.

An approval covers the command, not what it leads to. The agent may have written the file that `--body-file` names, or
changed the address of a remote.

**A check counts as approved,** compared in the same way. `tdn` runs the checks itself, before and after the work, so
blocking the agent from running one would protect nothing. This also holds for checks from a project file and for the
`setup` command of a [group](#a-working-tree-for-each-task), which `tdn` runs in any case.

**Approvals do not carry over.** `tdn resume` needs `--allow` again, as it does the limits. In a list or a group,
`--allow` applies to every card. The saved state records which approvals a task has had, but only for the receipt. If
only the delivery is left, or the acceptance of a group, no agent starts: `tdn` then ignores approvals, and the receipts
stay as they were closed.

#### Claude Code's own permissions

The rule comes before them and does not replace them. It only blocks. It matters to users whose own settings allow such
commands.

`claude -p` cannot ask, so it refuses a command that no setting allows. Without more, `--allow` would therefore do
nothing for a user with default settings. So `tdn` also adds the approved commands to the allowed commands of that
session, as it does the checks. A `deny` or `ask` entry in the user's own settings still wins.

#### What the agent and the user see

The message names the blocked command and the approved ones, if any. It tells the agent not to try another form, to go
on without the command, and to leave the work committed if that is impossible. As with every built-in rule, the user can
replace the text; `{command}` stands for the blocked command. If there are approvals, the prompt lists them, so that it
does not forbid a push that the user approved.

The agent cannot solve this alone. So when a task ends unfinished, `tdn` prints the commands that the rule blocked, and
the `tdn resume` command that approves them. One that cannot be approved, because it has several lines or a `*`, is only
printed. They are not in the receipt, because they can contain secrets. In a group, each task names its own, and the
command says that it belongs in the original working tree: `tdn resume` refuses to run in that of a task.

The hook writes each blocked command to the file `blocked` beside the saved state; `tdn` does not depend on what Claude
Code reports about refused commands. `tdn` deletes the file when the work on a task stops, for whatever reason, and
before the work begins, because a `tdn` that was killed leaves it behind. Each working tree has its own file, so the
tasks of a group cannot mix them up.

The receipt gets one line for each approval that the task has had: `- Approved: <command> (command line)` or
`(user file)`. It says what was approved, not what was run. Receipts are usually committed, so an approval must not
contain a secret.

#### What the samples show

[rules.md](rules.md#how-often-it-blocks-wrongly) has the numbers: 6,202 of 939,645 different commands were blocked, 5 of
them wrongly. The samples behind the table below are the same.

#### What is not blocked

| Kind | Different commands, by sample | Why not |
|---|---|---|
| `rm -r` outside the repository and the temporary directories | 101 and 37 | Of 30 read, at least 8 would be blocked wrongly: the target was made by the same session, a cache or `/dev/null`. For 7 more this could not be told. In 183 other commands the path was in a variable, so the rule would miss more than it sees. |
| `git reset --hard`, `git clean`, restoring files | 657 and 728 | A task starts without uncommitted files and on its own branch, so this discards the agent's own work. `git clean -x`, which also deletes ignored files, occurred twice. |
| `git branch -D` | 118 and 92 | Agents delete their own temporary branches, and Git prints the commit that restores one. |
| `ssh`, `scp`, `rsync` | 2,665 and 2,030 | The command does not show what happens on the other computer. |
| `curl` that sends data to another computer | 11 and 11 | Only 3 of the 22 clearly changed something; most were queries or tests. |
| Cloud tools such as `aws` | 343 and 240 | Verbs do not tell reading from writing: 204 of 733 uses that looked like a write only queried logs. |
| Publishing a package or an image | 1 and 3 | Clear, but too few to measure. |

`rm -r` inside the repository is ordinary work and was never a candidate. Any of these can become a rule when there are
numbers for it. A user who wants one now can [add it](../README.md#add-a-rule).

#### Not included

- A sandbox. The rule catches a command that the agent writes openly. It does not see a push in a script, in a program
  or over `ssh`, or a call of another tool, and it does not stop an agent that wants to get around it.
- Patterns, or an approval for a kind of command.
- A question to the user while the agent works. The approval is given before, or with `tdn resume`.
- Commands that `tdn` runs itself: the checks and the delivery, a push with `--pr` included.

## Configuration

Two optional JSON files, both with the same keys. Precedence, lowest to highest: defaults, user, project,
command line.

- User: `~/.config/tildone/config.json`, or under `$XDG_CONFIG_HOME`.
- Project: `.tildone/config.json`, written by `tdn init`.

| Key | Meaning |
|---|---|
| `checks` | commands every task in the project must pass, in addition to its own; project file only |
| `attempts`, `agent_timeout`, `check_timeout` | the limits of a run |
| `groups` | `true` turns [task groups](#task-groups) on |
| `setup` | the command that prepares the working trees of a group before the checks; project file only |
| `rules` | by rule name: `false` turns a rule off, `{"message": ...}` replaces its text, `{"command": ...}` adds a rule |
| `allow` | outbound commands that the user [approves](#approval); user file only |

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
| Several tasks are named one by one, and `deps` decides their order | the user sees what will run, and need not work out the order |
| Each task of a list is delivered before the next one starts | the next one builds on verified work, and a failure costs only its own task |
| The first task that is not finished stops the list | its work stays checked out, and later cards may need it |
| A list does not record which cards are done | the cards say so, also when the user finished one in another way |
| A task with `--pr` is finished when the pull request is open | the merge depends on other people and can take days |
| `--pr` is only a command-line option | publishing work is the user's decision each time |
| `tdn` uses `gh` to open the pull request | the user is already logged in there, and `tdn` never handles a token |
| A card in a pull request is `done` on the target only after the merge | the next card must build on work that is there |
| A private card gives a pull request no name, title or text | the user chose to keep it out of the repository |
| A group is a separate command, off by default | most work should be delivered as soon as it is verified |
| Each task of a group has its own working tree beside the repository | tasks cannot touch each other's files, and tools do not find them twice |
| The project names one `setup` command | TilDone cannot know what a new checkout needs, and a guess would fail in confusing ways |
| A task is checked again if the group branch moved | a check counts only for the tree that is delivered |
| A group runs one task at a time unless the user asks for more | parallel agents cost more at once, and tasks may share ports or databases |
| No agent repairs a failed acceptance | no card describes the repair, and `tdn run` can already make one |
| Only the command line and the user file can approve an outbound command | the agent and a cloned repository must not approve their own actions |
| An approval is the exact text of the whole call | a pattern or a part of a call could let another command through |
| An approved command is also allowed in Claude Code | without that, `--allow` does nothing for a user with default settings |
| `rm -r` outside the repository is not blocked | too many of the blocked commands would be harmless, and most paths cannot be read |

## Open questions

1. Where `tdn` completes more than a plain session, if anywhere. Two suites, fourteen tasks in all, found no
   difference; see [evaluation.md](evaluation.md).
