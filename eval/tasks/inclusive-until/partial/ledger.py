"""Select dated records. Dates are ISO strings, so they compare as text."""


def between(records, start, end):
    """Records from start up to and including end."""
    return [record for record in records if start <= record["date"] <= end]
