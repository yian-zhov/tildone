"""Usage: python3 -m runner.cli [--file FILE] [--env FILE] [--dry-run] TASK [ARGUMENT...]

Runs a task and the tasks it needs. Only the task itself gets the arguments. Variables come from the process, then
the --env file, then the Taskfile; later ones win.
"""
import argparse
import os
import shlex
import subprocess
import sys

from runner import envfile, taskfile, words


def plan(source, name, environ, args=()):
    """Every command to run, as (line number, words). Nothing runs if one of them cannot be expanded."""
    variables = {**environ, **source.variables}
    commands = []
    for task in source.order(name):
        given = args if task.name == name else ()
        for number, line in task.commands:
            try:
                command = words.expand(line, variables, given)
            except words.ExpansionError as problem:
                raise taskfile.TaskfileError(f"line {number}: {problem}")
            if command:
                commands.append((number, command))
    return commands


def main(argv, out=sys.stdout, err=sys.stderr):
    parser = argparse.ArgumentParser(prog="runner", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", default="Taskfile")
    parser.add_argument("--env")
    parser.add_argument("--dry-run", action="store_true", help="print the commands instead of running them")
    parser.add_argument("task")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    options = parser.parse_args(argv)
    try:
        environ = dict(os.environ)
        if options.env:
            with open(options.env, encoding="utf-8") as handle:
                environ.update(envfile.parse(handle.read(), options.env))
        with open(options.file, encoding="utf-8") as handle:
            source = taskfile.parse(handle.read())
        commands = plan(source, options.task, environ, options.arguments)
    except (OSError, envfile.EnvError, taskfile.TaskfileError) as problem:
        print(f"runner: {problem}", file=err)
        return 2
    for number, command in commands:
        print(" ".join(map(shlex.quote, command)), file=out, flush=True)
        if options.dry_run:
            continue
        code = run(command, number, err)
        if code:
            return code
    return 0


def run(command, number, err):
    try:
        code = subprocess.run(command).returncode
    except OSError as problem:
        print(f"runner: line {number}: {problem}", file=err)
        return 127
    if code:
        print(f"runner: line {number}: exit code {code}", file=err)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
