"""The enforced rules. Each check takes a Bash call's input and the user's own message or None.

It returns why the call is blocked, or None.
"""
from tildone.rules import unbounded_wait

RULES = {"unbounded-wait": unbounded_wait.check}
