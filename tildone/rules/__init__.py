from tildone.rules import unapproved_outbound, unbounded_wait

OUTBOUND = "unapproved-outbound"
RULES = {"unbounded-wait": unbounded_wait.check, OUTBOUND: unapproved_outbound.check}
PLACEHOLDERS = {"unbounded-wait": "{loop}", OUTBOUND: "{command}"}
