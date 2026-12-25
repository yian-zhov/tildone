"""The enforced rules. Each check takes a shell command and the user's own message or None.

It returns why the command is blocked, or None.
"""
from tildone.rules import unbounded_wait

RULES = {"unbounded-wait": unbounded_wait.check}
