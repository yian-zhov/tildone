class CannotStart(Exception):
    """Nothing was started; the message says what to change first."""


class NotDone(Exception):
    """The task is not finished; the message says what is missing."""


class CannotContinue(NotDone):
    """No later run can finish this task either."""
