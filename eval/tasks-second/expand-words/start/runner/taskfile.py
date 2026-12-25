"""Read a Taskfile.

    # a comment
    NAME = value          a variable; the value is literal
    build: clean lint     a task, and the tasks that must run before it
        cc -o $OUT main.c     its commands, indented
"""
import re
from dataclasses import dataclass, field

VARIABLE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)", re.ASCII)
TASK = re.compile(r"([A-Za-z0-9_-]+)\s*:\s*(.*)", re.ASCII)


class TaskfileError(Exception):
    pass


@dataclass
class Task:
    name: str
    needs: list
    commands: list = field(default_factory=list)  # (line number, text)


@dataclass
class Taskfile:
    variables: dict
    tasks: dict

    def order(self, name):
        """The tasks to run for one task, itself last. Each runs once."""
        done, running = [], []

        def visit(current, wanted_by):
            if current not in self.tasks:
                raise TaskfileError(f"no task {current!r}" + (f", needed by {wanted_by!r}" if wanted_by else ""))
            if current in running:
                raise TaskfileError(f"{' -> '.join([*running, current])}: a task cannot need itself")
            if current in done:
                return
            running.append(current)
            for need in self.tasks[current].needs:
                visit(need, current)
            running.pop()
            done.append(current)

        visit(name, None)
        return [self.tasks[each] for each in done]


def parse(text):
    variables, tasks, current = {}, {}, None
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        if line[0] in " \t":
            if current is None:
                raise TaskfileError(f"line {number}: a command without a task")
            current.commands.append((number, line.strip()))
            continue
        task, variable = TASK.fullmatch(line.rstrip()), VARIABLE.fullmatch(line.rstrip())
        if task:
            name = task[1]
            if name in tasks:
                raise TaskfileError(f"line {number}: {name!r} is defined twice")
            current = tasks[name] = Task(name, task[2].split())
        elif variable:
            variables[variable[1]] = variable[2]
            current = None
        else:
            raise TaskfileError(f"line {number}: neither a variable nor a task")
    return Taskfile(variables, tasks)
