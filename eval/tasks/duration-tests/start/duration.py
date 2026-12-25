"""Read durations such as 1h30m."""
import re

PATTERN = re.compile(r"(?:([0-9]+)h)?(?:([0-9]+)m)?(?:([0-9]+)s)?")


def parse_duration(text):
    """Return the number of seconds, or raise ValueError."""
    match = PATTERN.fullmatch(text.strip())
    if not match or not match.group():
        raise ValueError(f"not a duration: {text!r}")
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds
