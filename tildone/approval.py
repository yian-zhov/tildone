"""What the user may approve: one outbound command, compared as text with the whole call."""


def problem(command):
    """Return why the text cannot be an approval, or None."""
    if not isinstance(command, str) or not command.strip() or not command.strip().isprintable():
        return "an approved command must be one line of printable text"
    if "*" in command:
        return f"{command!r} has a '*', which Claude Code would read as a pattern; approve the exact command"
    return None


def show(approved):
    """Print what is approved, before the work."""
    if approved:
        print("Approved commands:")
        for command, source in approved:
            print(f"  {command} ({source})")
