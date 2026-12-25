"""Stands in front of `claude` in both arms: adds the same options to each call and records what it cost.

    claude_wrapper.py CONFIG ARGUMENT...

It writes one line when a call starts and one when it ends, so a call that was killed is still on record.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import uuid


def append(log, record):
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def main(config, *args):
    config = json.loads(pathlib.Path(config).read_text(encoding="utf-8"))
    call, started = str(uuid.uuid4()), time.time()
    append(config["log"], {"event": "start", "call": call, "time": started, "args": args})
    with tempfile.TemporaryFile() as output:
        # The agent sees the caller's own PATH. It also inherits the lock that tdn hands to its agent.
        code = subprocess.call(
            [config["claude"], *args, *config["options"]], stdout=output, close_fds=False,
            env={**os.environ, "PATH": config["path"]},
        )
        output.seek(0)
        text = output.read()
    try:
        reply = json.loads(text)
    except ValueError:
        reply = {}
    append(config["log"], {
        "event": "end", "call": call, "seconds": time.time() - started, "exit": code,
        "cost_usd": reply.get("total_cost_usd"), "is_error": reply.get("is_error"),
        "subtype": reply.get("subtype"), "result": reply.get("result"),
        "models": sorted(reply.get("modelUsage") or {}),
        "permission_denials": reply.get("permission_denials") or [],
    })
    sys.stdout.buffer.write(text)
    sys.stdout.flush()
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
