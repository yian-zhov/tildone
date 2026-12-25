"""Select dated records. Dates are ISO strings, so they compare as text."""


def between(records, start, end):
    """Records from start up to, but not including, end."""
    return [record for record in records if start <= record["date"] < end]


def through(records, first, last):
    """Records from first up to and including last."""
    return [record for record in records if first <= record["date"] <= last]
