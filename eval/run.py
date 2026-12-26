#!/usr/bin/env python3
"""Compare `tdn run` with one plain `claude -p` on the same tasks. docs/evaluation.md explains the method.

This starts the real Claude Code and costs money, except with --check-tasks.

exit codes: 0 all trials have a result, 1 a task or trial is broken, 2 usage, 3 stopped by the budget,
130 interrupted. Run the same command again to continue.
"""
import argparse
import contextlib
import fcntl
import json
import os
import pathlib
import random
import select
import shutil
import signal
import sys
import threading
import traceback
from dataclasses import asdict

import suite
import trial

RESULTS = pathlib.Path(__file__).resolve().parent / "results/results.jsonl"


def positive(kind):
    def parse(text):
        number = kind(text)
        if not 0 < number < float("inf"):
            raise argparse.ArgumentTypeError(f"{text} is not a positive number")
        return number
    return parse


def names_from(known):
    def parse(text):
        chosen = tuple(dict.fromkeys(text.split(",")))
        unknown = set(chosen) - set(known)
        if unknown:
            raise argparse.ArgumentTypeError(f"unknown: {', '.join(sorted(unknown))}; known: {', '.join(known)}")
        return chosen
    return parse


def chosen_tasks(args):
    suites = [args.suite] if args.suite else list(suite.SUITES) if args.check_tasks else ["first"]
    known = [name for one in suites for name in suite.names(one)]
    return names_from(known)(args.tasks) if args.tasks else known


def command_line():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    add = parser.add_argument
    add("--check-tasks", action="store_true", help="prove that the tasks work, at no cost, and stop")
    add("--suite", choices=tuple(suite.SUITES), help="default: first; with --check-tasks: both")
    add("--tasks", metavar="NAME,...", help="default: all of the suite")
    add("--arms", type=names_from(trial.ARMS), default=trial.ARMS, metavar="NAME,...", help="default: plain,tdn")
    add("--repeats", type=positive(int), default=1, metavar="N", help="trials per task and arm; default: 1")
    add("--interrupt", type=positive(int), metavar="SECONDS",
        help="kill each trial this long after its agent starts, then continue it")
    add("--model", default="sonnet", help="default: sonnet")
    add("--max-usd", type=positive(float), metavar="USD",
        help="required: the most that all trials in the results file may cost together")
    add("--max-usd-per-call", type=positive(float), default=0.5, metavar="USD", help="default: 0.5")
    add("--agent-timeout", type=positive(int), default=900, metavar="SECONDS", help="default: 900")
    add("--check-timeout", type=positive(int), default=120, metavar="SECONDS", help="default: 120")
    add("--jobs", type=positive(int), default=2, metavar="N", help="trials at the same time; default: 2")
    add("--seed", type=int, default=1, help="for the order of the trials; default: 1")
    add("--out", type=pathlib.Path, default=RESULTS, metavar="FILE", help="default: eval/results/results.jsonl")
    return parser


def plan(args):
    """Every trial in a random order that --seed fixes. The arms of one task follow each other."""
    order, trials = random.Random(args.seed), []
    for repeat in range(1, args.repeats + 1):
        for task in order.sample(args.tasks, len(args.tasks)):
            trials += [(task, arm, repeat) for arm in order.sample(args.arms, len(args.arms))]
    return trials


class Runner:
    def __init__(self, args, settings, claude):
        self.args, self.settings, self.claude = args, settings, claude
        self.scenario = f"interrupted-{args.interrupt}" if args.interrupt else "uninterrupted"
        self.files = files_of(args.out)
        self.version = version()
        self.turn = threading.Condition()  # guards everything below
        self.running = {}  # the folder of each running trial, and the most it can cost
        self.over_budget = False
        self.failures = []
        done = {(record["task"], record["arm"], record["repeat"], record["scenario"]) for record in read(args.out)}
        self.waiting = [key for key in plan(args) if (*key, self.scenario) not in done]

    def run(self):
        print(f"{len(self.waiting)} trials to run; {self.spent():.2f} of {self.args.max_usd:.2f} USD spent", flush=True)
        # The system can hand a signal to any thread, but Python runs its handlers only in the main thread, which may
        # sleep on in join(). The wakeup file gets a byte at once, whichever thread it is, and the trials look there.
        self.signals, wakeup = os.pipe()
        os.set_blocking(wakeup, False)
        signal.set_wakeup_fd(wakeup, warn_on_full_buffer=False)
        # From here on a signal must not raise. In Python 3.9.8 to 3.12, an exception inside Thread.join() makes a
        # thread that still runs count as finished, and this process would exit before that thread kills its agent.
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            if signal.getsignal(number) is signal.default_int_handler:
                signal.signal(number, lambda *_: None)
        workers = [threading.Thread(target=self.work) for _ in range(self.args.jobs)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        if self.failures:
            print("\n".join(self.failures), file=sys.stderr)
        if self.stopped():
            raise KeyboardInterrupt

    def stopped(self):
        """Has a signal arrived? Nobody reads the byte, so the answer stays yes."""
        return bool(select.select([self.signals], [], [], 0)[0])

    def work(self):
        while True:
            found = self.next()
            if found is None:
                return
            key, folder = found
            try:
                self.run_trial(folder, *key)
            except trial.Stopped:
                return
            except Exception:
                with self.turn:
                    self.failures.append(f"{key}, see {folder}:\n{traceback.format_exc()}")
            finally:
                with self.turn:
                    del self.running[folder]
                    self.turn.notify_all()

    def next(self):
        """Start a trial only if the budget covers the most it can cost, so that none is cut off halfway."""
        with self.turn:
            while self.waiting and not (self.over_budget or self.failures or self.stopped()):
                key = self.waiting[0]
                most = trial.most_calls(key[1], self.args.interrupt) * self.settings.max_usd_per_call
                if self.spent() + sum(self.running.values()) + most <= self.args.max_usd:
                    folder = self.new_folder(*key)
                    self.running[folder] = most
                    del self.waiting[0]
                    return key, folder
                if self.running:
                    self.turn.wait()  # a running trial may cost less than its most
                else:
                    self.over_budget = True
            return None

    def new_folder(self, name, arm, repeat):
        """A trial that never got a result keeps its folder, because its calls still count as spent."""
        number = 1
        while True:
            folder = self.files / f"{name}-{self.scenario}-{arm}-{repeat}-try{number}"
            if not folder.exists():
                folder.mkdir()
                return folder
            number += 1

    def spent(self):
        cap = self.settings.max_usd_per_call
        logs = [log for log in self.files.glob("*/calls.jsonl") if log.parent not in self.running]
        return sum(trial.cost(trial.read_calls(log), cap)["cost_usd"] for log in logs)

    def run_trial(self, folder, name, arm, repeat):
        task = suite.load(name)
        measured = trial.Trial(
            task, arm, self.args.interrupt, self.settings, self.claude, folder, self.stopped
        ).run()
        record = {
            "suite": task.suite, "task": name, "arm": arm, "repeat": repeat, "scenario": self.scenario, **measured,
            "commit": self.version, "files": str(folder.relative_to(self.args.out.parent)),
        }
        with self.turn:
            with open(self.args.out, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
            about = "about " if record["cost_estimated"] else ""
            print(
                f"{name}, {arm}, {repeat}: {'complete' if record['completed'] else 'not complete'}, "
                f"{'claimed' if record['claimed'] else 'not claimed'}, {record['seconds']:.0f} s, "
                f"{about}{record['cost_usd']:.2f} USD", flush=True,
            )


def files_of(out):
    return out.with_name(f"{out.name}.files")


def read(out):
    return [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()] if out.exists() else []


def version():
    commit = suite.git(trial.ROOT, "rev-parse", "--short", "HEAD")
    changed = suite.git(trial.ROOT, "status", "--porcelain", "--", "tildone", "eval")
    return f"{commit} with changes" if changed else commit


@contextlib.contextmanager
def results_file(out, settings):
    """Hold the results file, and refuse to mix trials that ran with different settings."""
    files = files_of(out)
    if read(out) and not files.exists():
        raise suite.SuiteError(f"{files} is missing, so the money already spent is unknown")
    files.mkdir(parents=True, exist_ok=True)
    with open(files / "lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise suite.SuiteError(f"another run is writing to {out}")
        saved, wanted = files / "settings.json", asdict(settings)
        if not saved.exists():
            saved.write_text(json.dumps(wanted, indent=2), encoding="utf-8")
        old = json.loads(saved.read_text(encoding="utf-8"))
        if old != wanted:
            names = ", ".join(name for name in wanted if old.get(name) != wanted[name])
            raise suite.SuiteError(f"{out} has results with other settings ({names}); use another --out")
        yield


def main():
    parser = command_line()
    args = parser.parse_args()
    try:
        args.tasks = chosen_tasks(args)
    except argparse.ArgumentTypeError as problem:
        parser.error(f"argument --tasks: {problem}")
    if args.check_tasks:
        return 0 if suite.check_tasks(args.tasks, args.jobs) else 1
    if args.max_usd is None:
        parser.error("--max-usd is required")
    claude = shutil.which("claude")
    if not claude:
        parser.error("there is no `claude` command on PATH")
    args.out = args.out.resolve()
    settings = trial.Settings(args.model, args.max_usd_per_call, args.agent_timeout, args.check_timeout)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    # The agents have their own sessions, so a closed terminal must stop them here. Under nohup it is ignored.
    if signal.getsignal(signal.SIGHUP) == signal.SIG_DFL:
        signal.signal(signal.SIGHUP, signal.default_int_handler)
    with results_file(args.out, settings):
        runner = Runner(args, settings, claude)
        runner.run()
    print(f"{runner.spent():.2f} USD spent. Results: {args.out}")
    if runner.failures:
        return 1
    if runner.over_budget:
        print(
            f"stopped by the budget: {len(runner.waiting)} trials are left, and the next one could cost more "
            f"than what remains of {args.max_usd:.2f} USD", file=sys.stderr,
        )
        return 3
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except suite.SuiteError as problem:
        print(f"run.py: {problem}", file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)
