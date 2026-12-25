"""Run a text file of commands, one per line:

    buy ID PRICE QUANTITY [KIND]      sell ID PRICE QUANTITY [KIND]
    amend ID PRICE QUANTITY           cancel ID
    ahead ID                          depth SIDE PRICE
    show COUNT                        # a comment
"""
from exchange.book import Book, UnknownOrder


def run(lines):
    """Yield the output, line by line. A wrong command gives a line that starts with "error", and changes nothing."""
    book = Book()
    for number, line in enumerate(lines, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            yield from execute(book, *words)
        except UnknownOrder as problem:
            yield f"error in line {number}: no open order {problem}"
        except (ValueError, TypeError) as problem:
            yield f"error in line {number}: {problem}"


def execute(book, command, *words):
    if command in ("buy", "sell"):
        id, price, quantity, *kind = words
        return show(book.submit(id, command, int(price), int(quantity), *kind))
    if command == "amend":
        id, price, quantity = words
        return show(book.amend(id, int(price), int(quantity)))
    if command == "cancel":
        id, = words
        return [f"cancelled {id}: {book.cancel(id)}"]
    if command == "ahead":
        id, = words
        return [f"ahead of {id}: {book.ahead(id)}"]
    if command == "depth":
        side, price = words
        return [f"depth {side} {price}: {book.depth(side, int(price))}"]
    if command == "show":
        count, = words
        sells = [f"  sell {price}: {quantity}" for price, quantity in reversed(book.levels("sell", int(count)))]
        buys = [f"  buy {price}: {quantity}" for price, quantity in book.levels("buy", int(count))]
        return ["book", *sells, *buys]
    raise ValueError(f"unknown command {command}")


def show(trades):
    return [f"trade {trade.maker} {trade.taker}: {trade.quantity} at {trade.price}" for trade in trades]
