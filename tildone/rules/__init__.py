"""The enforced rules. Each check takes a Bash call's input and returns why it is blocked, or None."""
from tildone.rules import unbounded_wait

RULES = {"unbounded-wait": unbounded_wait.check}
