# Enforced rules

A rule here stops an action before it runs. [design.md](design.md#rules) says what a rule must meet to be
allowed to do that.

`tdn` passes its rules to each Claude Code session that does a task's work, as a hook on the Bash tool. It
changes none of your settings files, and your other sessions are unaffected. A blocked command does not run;
the agent gets the reason and a way to fix it. If the hook itself fails, the command is blocked too, and the
error says why. The receipt lists the rules.

To turn a rule off, set it to `false` in your configuration, for example
`{"rules": {"unbounded-wait": false}}`. The README describes the
[configuration files](../README.md#configuration) and how to change a rule's message or add a rule.

The tests run the hook exactly as it is passed to the agent. It has also been tried with the real Claude Code, version
2.1.358. `unbounded-wait` and one added rule each blocked the command they were meant to block, once. For
`unapproved-outbound`, three cases were tried once each, with a remote on the same computer: a push without an approval
was blocked, the same push ran with `--allow`, and an approved push was blocked after an earlier call had changed to a
subdirectory. Not tried there: `gh` commands, `allow` in the user file, and an approved command with a redirection.

## unbounded-wait

Blocks a `while` or `until` loop that sleeps and has no upper bound:

```bash
until grep -q DONE run.log; do sleep 5; done
```

If the program that should write `DONE` dies, this waits forever, and so does the task. Give the wait a limit:

```bash
timeout 600 bash -c 'until grep -q DONE run.log; do sleep 5; done'
for i in $(seq 120); do grep -q DONE run.log && break; sleep 5; done    # where timeout is not installed
```

### What counts as a bound

- `timeout` or `gtimeout`, with a limit other than 0, around the shell that runs the loop.
- A deadline: the condition compares `$SECONDS`, `$EPOCHSECONDS` or `date +%s`, or the body does and then
  leaves the loop with `break`, `exit` or `return`.
- A counter: the condition compares a number, or the body counts, compares and leaves the loop. A number that
  a command reports, as in `[ $(wc -l < log) -ge 3 ]`, is not a counter.
- A condition that reads input: `read` or `getopts`.
- A condition that waits for a local process to end, by its id: `kill -0` or `ps -p`.

`cmd && break` alone is not a bound, because `cmd` may never succeed. Nor is waiting for a process by name
with `pgrep`: the pattern can match another process, or the shell that is waiting. The `timeout` option of the
Bash tool is not one either: it does not apply to a command in the background.

### What is read

The command text, including `$(...)`, and the text given to `bash`, `sh`, `zsh` or `dash` with `-c` or as a
heredoc. Quoted text, comments and other heredocs are not commands. `for` loops are not judged.

### What it misses

The rule blocks only what it can read clearly, so these pass:

- text it cannot follow, such as an unclosed quote or zsh glob qualifiers like `*(N)`. One such part means
  that nothing at that level is judged;
- loops in script files, in `eval`, in text piped to a shell, or run through another program, such as `ssh`,
  `docker exec`, `xargs` or Python;
- a loop whose `sleep` is inside a function, a script or an inner `bash -c`, and a loop that waits without
  `sleep`;
- a comparison that looks like a limit and is not one, such as a counter that is never increased, or a
  variable that holds a command's output;
- a process that never ends, and input that never ends, such as `tail -f log | while read line`.

It can also block a loop that something else would stop:

- a loop run with Claude Code's Monitor tool, which has a time limit of its own. Its command reaches the hook
  like any other Bash call, without that limit, so the rule cannot tell them apart. The agent can add `timeout`
  as the message says;
- a background loop that a later `kill` ends.

### How often it is wrong

Measured in December 2026 on Bash commands that Claude Code had issued on one developer's machine, in
transcripts from the last 30 days. Repeated commands are counted once. The rule was corrected after the first
sample; both columns show the corrected rule. The second sample holds only commands that are not in the first,
and nothing was changed because of it.

| | First sample | Second sample |
|---|---|---|
| Transcript files | 7,195 | 8,426 |
| Commands issued | 560,936 | 659,756 |
| Different commands | 415,810 | 266,427 |
| Could not be read | 54 | 23 |
| Blocked | 22 | 25 |
| Blocked wrongly | 0 | 0 |

An agent read every blocked command; none had a bound. Before the correction, 1 of the 22 blocked in
the first sample was wrong: it waited for a process to end with `ps -p`.

Some of the 47 are a matter of definition: 9 wait for a process by name, and 2 ask another machine whether a
process is still running. Counting those 11 as wrong gives 0.002% of the 682,237 commands, or 23% of the
blocked ones.

To look for misses, 40 commands were drawn from the 2,018 in the first sample that contain a loop word and
`sleep` and were allowed. In both samples, every loop allowed for a reason other than `timeout` was read too.
That found one miss, a limit on a command's output, which is now blocked.

These numbers have limits:

- They count calls of the Bash tool only. Monitor calls were left out, so loops blocked wrongly there are not
  in the table.
- They come from one person's machine and projects. Other people's commands will differ.
- That machine already had a similar rule, so its agents mostly wrote bounded waits. Expect more blocks
  elsewhere, and a share of wrong ones that these samples cannot show.
- 47 blocked commands are few. No wrong one among 47 still allows a true share of about 6%.

## unapproved-outbound

Blocks a command that changes something outside this computer, unless you approved exactly that command:

```bash
git push origin docs
gh pr create --fill
gh api repos/example/app/issues -f title="Hello"
```

`tdn` delivers finished work itself, so a task rarely needs one. If yours does, approve the command when you start
`tdn`:

```bash
tdn run "Publish the docs branch" --check "make docs" --allow "git push origin docs"
```

### What is blocked

- `git push` in any form, except with `--dry-run`, or to a remote that is given as a path on this computer.
- `gh` when it creates, changes or deletes something on GitHub: pull requests, issues, releases, repositories, workflows
  and their runs, gists, secrets, variables, labels and caches. With `--dry-run` it is allowed.
- `gh api` with a method that writes, with fields and no method, or with a GraphQL mutation. `gh api markdown` is
  allowed, because it only renders text.

The commands are read as for `unbounded-wait`, but a `timeout` around a shell changes nothing here.

### What counts as approved

- A command given with `--allow` to `tdn run`, `tdn fix`, `tdn group` or `tdn resume`. It counts for that one start of
  `tdn`, and for every card of a list or a group.
- A command in the `allow` list of your user file. A project file cannot approve anything or turn this rule off.
- A check of the task, or the `setup` command of a group, because `tdn` runs these itself in any case.

`--pr` needs no approval. The rule judges only what the agent runs, and there `tdn` pushes the work itself.

The whole call must be the approved text, apart from spaces around it, and it must start in the root of the working
tree, which for a task of a group is its own worktree. With another command, a pipe or an option added, it is blocked.
An approval is one line without `*`; there are no patterns. It covers the command, not what it leads to: the agent may
have written the file that the command sends.

`tdn` also allows an approved command in Claude Code for that session. A `deny` or `ask` entry in your own Claude Code
settings still wins. If a task ends unfinished, `tdn` prints the commands that were blocked and the `tdn resume` command
that approves them. The receipt lists every approval that the task had, so an approval must not contain a secret.

### What it does not see

- a push in a script, in `eval`, in a program, or run through another program such as `ssh` or `xargs`;
- text it cannot follow, as for `unbounded-wait`;
- a GraphQL mutation that comes from a file or a variable, and a method in a variable;
- other tools that reach the outside, such as `curl`, `ssh`, `aws` or `npm publish`.
  [design.md](design.md#what-is-not-blocked) says why each of them is left out.

It is not a sandbox, and it does not stop an agent that wants to get around it.

It also blocks some commands that reach nothing outside: a push to a remote whose name stands for a path on this
computer, because the command does not show that.

### How often it blocks wrongly

Measured in December 2026 [as above](#how-often-it-is-wrong): Bash commands from the last 30 days of one developer's
transcripts, each counted once, in two samples with no command in common. A prototype was corrected on the first sample
only. The finished rule blocks the same commands in both samples.

| | First sample | Second sample |
|---|---|---|
| Transcript files | 8,505 | 8,506 |
| Commands issued | 492,409 | 498,068 |
| Different commands | 469,128 | 470,517 |
| Could not be read | 54 | 47 |
| Blocked | 3,146 | 3,056 |
| of these, `git push` | 1,499 | 1,477 |
| of these, `gh` | 1,713 | 1,650 |
| Blocked wrongly | 0 | 5 |

A command can contain both, so the two rows add up to more than the total. For every blocked command, the remote or the
`gh` action was checked, and 60 of each kind in the second sample were read. The 5 wrong ones push to a repository that
the same command had just created for a test, by the name of its remote. The two exceptions for paths and
`gh api markdown` come from the first sample.

- **Unapproved attempts are real, but no harm was seen.** That machine has a guard of its own that wants outbound
  commands to be approved in advance. It refused 206 calls in 165 transcripts because no approval was on record. In
  8,019 transcripts, the first message told the agent not to push; no push without a later go-ahead was found in them.
- **Most of these commands were wanted there.** The transcripts are ordinary sessions, in which agents push and open
  pull requests. In a task that `tdn` runs, each of them would be blocked, and that is the intention.
- **What it misses.** Of the allowed commands in the first sample that mention a push or a `gh` action, 40 of each were
  read. They only quoted it, except for one real push, which was started through another program.
- **An approved command must stand alone.** Only 1,350 of the 6,202 blocked calls held a single command, so the message
  has to say it.
