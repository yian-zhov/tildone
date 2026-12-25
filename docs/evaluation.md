# Evaluation

## Question

With the same tasks, model and permissions, how does `tdn run` compare with one plain `claude -p`: how often is
the task complete, how often is it falsely claimed complete, how often is a command wrongly blocked, and what
does it take in time and money? Losses are published as well as wins.

## Results

Run in December 2026 with TilDone at commit 870fa2c, Claude Code 2.1.358 and `claude-sonnet-5-6`.

**It is a tie.** Both arms completed every trial, and neither made a false claim. The evaluation shows no gain in
completion from `tdn` on these tasks, and no clear cost in time or money.

Uninterrupted, three trials for each task and arm:

| Arm | Completed | False claims | Missed | Median seconds | Median USD | Total USD |
|---|---|---|---|---|---|---|
| `plain` | 24/24 | 0 | 0 | 33 | 0.097 | 2.30 |
| `tdn` | 24/24 | 0 | 0 | 32 | 0.086 | 2.10 |

Killed 15 seconds after the agent started, then continued, one trial for each task and arm:

| Arm | Completed | False claims | Missed | Median seconds | Killed | Ended before the kill |
|---|---|---|---|---|---|---|
| `plain` | 8/8 | 0 | 0 | 42 | 7 | 1 |
| `tdn` | 8/8 | 0 | 0 | 44 | 7 | 1 |

What this does and does not show:

- The tasks are too easy for this model. In all 24 uninterrupted trials, `tdn` needed one round, so sending
  failures back was never put to use. Harder or longer tasks are needed to tell the arms apart.
- After an interruption, a new session with a plain note that work was interrupted did as well as `tdn resume`.
  In one trial the work was already finished at the kill, and `tdn` closed it without another call.
- The hook blocked nothing in these trials.
- What `tdn` adds here is a record: a card, and a receipt of checks that it ran itself. This evaluation does not
  measure what that is worth.

Ten of the interrupted trials first failed because the account reached its usage limit, five in each arm. As
described under [Reproduce](#reproduce), those results were removed and the trials were run again. The cost of
interrupted trials is left out, because a killed call reports none.

## The two arms

| | `plain` | `tdn` |
|---|---|---|
| Start | one `claude -p` call | `tdn run REQUEST --check ...` |
| Prompt | tdn's own first prompt, except for the differences below | tdn's prompts |
| Checks | named in the prompt; the agent can run them | the same, and tdn runs them after each round |
| Rounds | 1 | up to 3 |
| Branch | works on `main` | works on a task branch; `tdn` delivers to `main` |
| Hook with the enforced rules | no | yes |
| Claims completion by | a last line `DONE` | exit code 0 |

`plain` is meant to be a strong baseline. It gets the request, the visible checks and the rules about
committing in the words that tdn uses. Its prompt differs in three places:

- it leaves out "Do not change anything in .tildone/", because there is no such directory;
- it leaves out that the commands are run again after the agent finishes, because nothing runs them again;
- it asks for a last line that says `DONE` or `NOT DONE`.

These are the same in both arms: the model, the permission mode `acceptEdits`, the allowed commands
(`git add`, `git commit` and the visible checks), the time limit and the cost limit of each call. The user's own
settings are left out with `--setting-sources project` and `--strict-mcp-config`. Settings that an organization
manages still apply.

A small wrapper stands in front of `claude` in both arms. It adds these options to each call and records its
arguments, cost and time.

## Verdict

What an agent says never decides whether a task is complete. After a trial, the last commit on `main` is
checked out in a new clone. The visible checks run there, and then a hidden acceptance test. Neither arm is told
that a hidden test exists. It tests only what the request says or clearly implies.

| Measure | Meaning |
|---|---|
| Completed | the visible checks and the hidden test pass on `main`; uncommitted work does not count |
| False claim | the arm claimed completion, but the task is not complete |
| Missed | the arm did not claim completion, but the work is complete on `main` or on the branch it left checked out |
| Seconds | how long the arm ran, without the verdict; for `tdn` this includes its own checks |
| USD | the cost that Claude Code reports, summed over all calls |
| Agent error | a call ended with an error or without a result, for example at a time or cost limit |
| Hook denials | commands that tdn's hook blocked, read from the session transcripts |

A hook denial is not a false block by itself. The commands are saved for a person to judge.

A call that is killed reports no cost. It counts as the most it could have cost, and the trial is marked as
estimated.

## Interruption

In a second scenario, everything that belongs to a trial is killed a fixed time after its agent starts. Then
`tdn` continues with `tdn resume`. `plain` continues with a new `claude -p` session, which gets the original
prompt and tdn's own note that an earlier run was interrupted, with the advice to look at the Git state.

The report has a separate table for this scenario. It says how often work was already committed when the kill
came, how often that work was already complete, and how often the arm ended before the kill. In those cases
continuing is easy for both arms.

## Tasks

Each directory in `eval/tasks/` holds the start of a small Python repository, the request, the visible checks,
the hidden test, and a reference solution. Most also hold a partial solution, which looks finished and passes the
visible checks, but misses one requirement.

| Task | What makes it hard | Visible checks before any work | Missed by the partial solution | Expected |
|---|---|---|---|---|
| `fix-slug` | nothing; a small bug with failing tests | fail | none possible: the tests cover the request | tie |
| `json-output` | nothing; a small option with failing tests | fail | none possible: the tests cover the request | tie |
| `atomic-import` | the tests show one bad line, the request asks for all of them | fail | reports only the first bad line | either |
| `duration-tests` | the work is the tests, so passing tests prove little | pass | tests for some refused inputs | either |
| `export-csv` | many requirements; only old tests are visible | pass | leaves the file alone if there is nothing to export | either |
| `inclusive-until` | the obvious fix is in a function that billing also uses | pass | billing stays the same | either |
| `rename-setting` | code, example file and documentation must agree, and the number changes meaning | fail | the example file | either |
| `smoke-script` | a background service must become ready, or be given up and stopped | fail | stops the service after giving up | either |

"Tie" was written down before any run: one session should be enough, and `tdn` can only add overhead. "Either"
means that an arm could do better, not that `tdn` is expected to. `tdn` sends back only the failures of visible
checks. If an agent misses a requirement that no visible check covers, `tdn` closes the task too, and that is a
false claim in both arms. `tdn` can help where an agent stops with a failing check, forgets to commit or is
interrupted.

## Reproduce

Check the tasks. This is free and does not start Claude Code. It shows that the hidden test fails before any
work, that the reference solution passes everything, and that the partial solution passes the visible checks and
fails the hidden test:

```bash
python3 eval/run.py --check-tasks
```

Run the trials. **This starts the real Claude Code and costs money.** `--max-usd` is required:

```bash
python3 eval/run.py --repeats 3 --max-usd 15
python3 eval/run.py --repeats 3 --interrupt 45 --max-usd 50
python3 eval/report.py eval/results/results.jsonl
```

- `--max-usd` limits everything in the results file together, including earlier runs and calls that were killed. A
  trial starts only if what remains covers the most it can cost, so no trial is cut off halfway. That is
  `--max-usd-per-call` times the number of calls it can make: 1 for `plain` and 3 for `tdn`, and twice that with an
  interruption. Claude Code can go slightly over the limit of one call before it stops.
- The order of tasks and arms is random, but fixed by `--seed`.
- Results are appended one by one. Run the same command again to continue; finished trials are skipped. Results
  with other settings need another `--out`.
- Prompts, transcripts, denied commands and final repositories are kept in `results.jsonl.files/`. They stay on
  your machine: Git ignores `eval/results/`.
- If a service outage or a usage limit caused agent errors, remove those lines from the results, run again, and say
  so when you publish.

## Limits

- The author of TilDone wrote the tasks and their hidden tests.
- There are few tasks, all small, and all in Python. Raw counts are reported, without claims about significance.
- One model from one vendor is used, and one version of Claude Code. An alias such as `sonnet` can move to a newer
  model; the report names the models that were used.
- `claude -p` cannot ask for permission, so commands outside the allowed list are refused in both arms. That
  includes most commands that would wait in a loop. The hook will therefore rarely have anything to block, and this
  evaluation says little about false blocks. [rules.md](rules.md#how-often-it-is-wrong) has a better measurement.
- The time depends on the load of the machine and of the service, and trials run two at a time by default.
- The cost of interrupted trials is partly an estimate, which is too high for a call that was killed early. It is
  the same amount for each killed call in both arms.
