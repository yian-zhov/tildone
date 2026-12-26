def problem(command):
    if not isinstance(command, str) or not command.strip() or not command.strip().isprintable():
        return "an approved command must be one line of printable text"
    if "*" in command:
        return f"{command!r} has a '*', which Claude Code would read as a pattern; approve the exact command"
    return None


def show(approved):
    if approved:
        print("Approved commands:")
        for command, source in approved:
            print(f"  {command} ({source})")
