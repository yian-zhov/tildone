"""The configuration: defaults, then the user file, the project file and the command line."""
import json
import os
import pathlib
from dataclasses import dataclass
from typing import Optional

from tildone import approval, card
from tildone.rules import OUTBOUND, PLACEHOLDERS, RULES

PROJECT = pathlib.Path(".tildone/config.json")
LIMITS = {"attempts": 3, "agent_timeout": 3600, "check_timeout": 600}


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Options:
    """What the user says in one start of tdn.

    The user file is read only once, so an agent that changes it approves nothing for a later card.
    """
    limits: dict  # by name; None: not given on the command line
    allow: tuple  # commands that the command line approves
    user: bytes  # the user file, or None


@dataclass(frozen=True)
class Config:
    attempts: int
    agent_timeout: int
    check_timeout: int
    checks: tuple  # what every new task in this project must pass
    groups: bool
    setup: Optional[str]
    messages: dict  # built-in rules that are on: name -> the user's text, or None
    commands: dict  # rules the user added: name -> shell command
    turned_off: tuple  # built-in rules that are off
    approved: tuple  # each outbound command that the user approved, with where that was
    project: bytes  # the project file as the agent must leave it, or None


def options(limits, allow):
    """Read the user file, and check the approvals of the command line."""
    for command in allow:
        if approval.problem(command):
            raise ConfigError(f"--allow: {approval.problem(command)}")
    return Options(limits, tuple(command.strip() for command in allow), read(user_path()))


def pack(options):
    user = None if options.user is None else options.user.decode("utf-8")
    return {"limits": options.limits, "allow": options.allow, "user": user}


def unpack(fields):
    user = None if fields["user"] is None else fields["user"].encode("utf-8")
    return Options(fields["limits"], tuple(fields["allow"]), user)


def load(options, project):
    """Merge the user file, the content of a project file or None, and the command line."""
    layers = [(user_path(), options.user), (PROJECT, project)]
    values = {
        **LIMITS, "checks": (), "allow": (), "groups": False, "setup": None, "rules": {name: True for name in RULES},
    }
    for path, data in layers:
        if data is not None:
            try:
                merge(values, parse(data), is_user=path != PROJECT)
            except (ValueError, card.CardError) as error:
                raise ConfigError(f"{path}: {error}") from error
    values.update((name, value) for name, value in options.limits.items() if value is not None)
    rules = values.pop("rules")
    approved = [(command, "user file") for command in values.pop("allow")]
    approved += [(command, "command line") for command in options.allow]
    on = {name: value for name, value in rules.items() if value is not False}
    return Config(
        **values,
        messages={name: value["message"] if value is not True else None
                  for name, value in on.items() if name in RULES},
        commands={name: value["command"] for name, value in on.items() if name not in RULES},
        turned_off=tuple(name for name in RULES if name not in on),
        approved=tuple(dict.fromkeys(approved)),
        project=project,
    )


def user_path():
    home = os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config"
    if not os.path.isabs(home):
        raise ConfigError(f"XDG_CONFIG_HOME: {home!r} is not an absolute path")
    return pathlib.Path(home) / "tildone/config.json"


def read(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def parse(data):
    value = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("the file must hold a JSON object")
    return value


def unique(pairs):
    names = [name for name, _ in pairs]
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"{name}: given twice")
    return dict(pairs)


def merge(values, layer, is_user):
    for name, value in layer.items():
        if name in LIMITS:
            if type(value) is not int or value < 1:  # a bool is an int too
                raise ValueError(f"{name}: must be a positive whole number")
            values[name] = value
        elif name == "checks":
            if is_user:
                raise ValueError("checks: only a project file may list checks")
            values[name] = checks(value)
        elif name == "allow":
            if not is_user:
                raise ValueError("allow: only the user file may approve commands")
            values[name] = allowed(value)
        elif name == "groups":
            if not isinstance(value, bool):
                raise ValueError("groups: must be true or false")
            values[name] = value
        elif name == "setup":
            if is_user:
                raise ValueError("setup: only a project file may name the command")
            if not isinstance(value, str):
                raise ValueError("setup: must be a shell command")
            card.check_line(name, value)
            values[name] = value
        elif name == "rules":
            if not isinstance(value, dict):
                raise ValueError("rules: must be an object with a rule's name for each key")
            for rule, setting in value.items():
                values[name][rule] = merge_rule(values[name], rule, setting, is_user)
        else:
            raise ValueError(f"{name}: unknown key")


def checks(value):
    if not isinstance(value, list) or not all(isinstance(check, str) for check in value):
        raise ValueError("checks: must be a list of commands")
    for check in value:
        card.check_line("checks", check)
    return tuple(value)


def allowed(value):
    if not isinstance(value, list):
        raise ValueError("allow: must be a list of commands")
    for command in value:
        if approval.problem(command):
            raise ValueError(f"allow: {approval.problem(command)}")
    return tuple(command.strip() for command in value)


def merge_rule(rules, name, setting, is_user):
    key = f"rules.{name}"
    if not is_user and name not in RULES:
        raise ValueError(f"{key}: a project file may name only built-in rules ({', '.join(RULES)})")
    if isinstance(setting, dict) and len(setting) == 1:
        (kind, text), = setting.items()
        if kind == "command":
            return added_rule(key, name, text)
        if kind != "message":
            raise ValueError(f"{key}.{kind}: unknown key")
        if name not in RULES:
            raise ValueError(f"{key}: only a built-in rule ({', '.join(RULES)}) can have a message")
        if not isinstance(text, str) or PLACEHOLDERS[name] not in text:
            raise ValueError(f"{key}.message: must be text with {PLACEHOLDERS[name]} for what is blocked")
        return setting
    if not isinstance(setting, bool):
        raise ValueError(f'{key}: must be true, false, {{"message": ...}} or {{"command": ...}}')
    if name not in rules:
        raise ValueError(f"{key}: there is no such rule")
    if name == OUTBOUND and not setting and not is_user:
        raise ValueError(f"{key}: only the user file may turn this rule off")
    if setting and rules[name] is not False:
        return rules[name]  # already on, perhaps with the user's own message or command
    return setting


def added_rule(key, name, command):
    if name in RULES:
        raise ValueError(f"{key}: this is a built-in rule; an added rule needs another name")
    if not card.ID.fullmatch(name):
        raise ValueError(f"{key}: a name may hold only a-z, 0-9 and '-'")
    if not isinstance(command, str) or not command.strip():
        raise ValueError(f"{key}.command: must be a shell command")
    return {"command": command}
