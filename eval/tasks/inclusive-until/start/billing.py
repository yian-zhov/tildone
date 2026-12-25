from ledger import between


def invoice(records, start, next_start):
    """Bill one period. The next period begins on next_start, so that day is not billed here."""
    return sum(record["hours"] * record["rate"] for record in between(records, start, next_start))
