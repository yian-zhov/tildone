from ledger import through


def report(records, since, until):
    """One line per record in the period, then the total hours."""
    chosen = through(records, since, until)
    lines = [f"{record['date']}  {record['hours']}" for record in chosen]
    return "\n".join([*lines, f"total  {sum(record['hours'] for record in chosen)}"])
