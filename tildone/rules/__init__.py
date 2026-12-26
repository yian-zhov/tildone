"""The enforced rules. Each check takes a shell command and the user's own message or None.

It returns why the command is blocked, or None.
"""
from tildone.rules import unapproved_outbound, unbounded_wait

OUTBOUND = "unapproved-outbound"
RULES = {"unbounded-wait": unbounded_wait.check, OUTBOUND: unapproved_outbound.check}
# Where a message of the user's own names what is blocked.
PLACEHOLDERS = {"unbounded-wait": "{loop}", OUTBOUND: "{command}"}
