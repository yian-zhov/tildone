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

The tests run the hook exactly as it is passed to the agent. It has been tried once with the real Claude Code,
version 2.1.358: the built-in rule and one added rule each blocked the command they were meant to block.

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
