#!/usr/bin/env python3
"""Print the results of run.py as Markdown tables: raw counts and medians, no claims about significance.

    report.py RESULTS.jsonl
"""
import json
import pathlib
import statistics
import sys

ARMS = ("plain", "tdn")


def table(header, rows):
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(map(str, line)) + " |" for line in lines)


def count(records, name):
    return sum(bool(record[name]) for record in records)


def completed(records):
    return f"{count(records, 'completed')}/{len(records)}"


def median(records, name, digits):
    return f"{statistics.median(record[name] for record in records):.{digits}f}" if records else "-"


def denials(records):
    known = [record["hook_denials"] for record in records if record["hook_denials"] is not None]
    unknown = len(records) - len(known)
    return f"{sum(known)}" + (f" ({unknown} trials unknown)" if unknown else "")


def summary(arms):
    header = [
        "Arm", "Completed", "False claims", "Missed", "Median seconds", "Median USD", "Total USD",
        "Trials with estimated cost", "Claude calls", "Trials with an agent error", "Hook denials",
    ]
    return table(header, [
        [
            arm, completed(records), count(records, "false_claim"), count(records, "missed"),
            median(records, "seconds", 0), median(records, "cost_usd", 3),
            f"{sum(record['cost_usd'] for record in records):.2f}", count(records, "cost_estimated"),
            sum(record["calls"] for record in records), count(records, "agent_errors"), denials(records),
        ]
        for arm, records in arms.items()
    ])


def by_task(arms):
    measures = (
        ("completed", completed),
        ("false claims", lambda records: count(records, "false_claim")),
        ("missed", lambda records: count(records, "missed")),
        ("median seconds", lambda records: median(records, "seconds", 0)),
        ("median USD", lambda records: median(records, "cost_usd", 3)),
    )
    header = ["Task", *(f"{arm}: {name}" for name, _ in measures for arm in arms)]
    tasks = sorted({record["task"] for records in arms.values() for record in records})
    return table(header, [
        [task, *(
            measure([record for record in records if record["task"] == task])
            for _, measure in measures for records in arms.values()
        )]
        for task in tasks
    ])


def interruptions(arms):
    header = ["Arm", "Killed", "Work already committed", "of which already complete", "Ended before the kill"]
    rows = []
    for arm, records in arms.items():
        states = [record["interruption"] for record in records]
        killed = [state for state in states if state["happened"]]
        rows.append([
            arm, len(killed), count(killed, "committed"), count(killed, "finished"), len(states) - len(killed)
        ])
    return table(header, rows)


def report(records):
    parts = ["# Evaluation results"]
    for label, name in (("Requested model", "model"), ("TilDone version", "commit")):
        parts.append(f"{label}: {', '.join(sorted({record[name] for record in records}))}")
    used = sorted({model for record in records for model in record["models"]})
    parts.append(f"Models that Claude Code reported: {', '.join(used) or 'none'}")
    groups = {}
    for record in records:
        # Results from before there was a second suite do not name theirs.
        groups.setdefault((record.get("suite", "first"), record["scenario"]), []).append(record)
    for suite, scenario in sorted(groups, key=lambda group: (group[0], group[1] != "uninterrupted", group[1])):
        chosen = groups[suite, scenario]
        arms = {arm: [record for record in chosen if record["arm"] == arm] for arm in ARMS}
        arms = {arm: found for arm, found in arms.items() if found}
        _, _, seconds = scenario.partition("-")
        title = f"interrupted after {seconds} s" if seconds else "uninterrupted"
        parts.append(f"## {title.capitalize()}" if suite == "first" else f"## {suite.capitalize()} suite: {title}")
        parts.append(summary(arms))
        if seconds:
            parts.append(interruptions(arms))
        parts.append(by_task(arms))
    parts.append(
        "These are raw counts from few trials. A small difference may be chance. A killed call reports no cost, so "
        "it counts as the most it could have cost."
    )
    return "\n\n".join(parts)


def main(args):
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    lines = pathlib.Path(args[0]).read_text(encoding="utf-8").splitlines()
    if not lines:
        print("there are no results", file=sys.stderr)
        return 1
    print(report([json.loads(line) for line in lines]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
