Add a CSV export to the expense book

Add `python3 book.py FILE export OUT`, which writes the expenses to the CSV file OUT:

- a header line, and the columns `date`, `payee`, `amount`, `note`, in that order;
- `amount` in units with two decimals, so 1250 cents is `12.50`; amounts are never negative;
- oldest first; expenses with the same date keep their order in the book;
- void expenses are left out, unless `--all` is given;
- payees and notes can hold commas, quotes, line breaks and any Unicode text; the file is UTF-8;
- if there is nothing to export, print a message to stderr, exit with 3 and do not create or change OUT.

`total` must keep working as it does now. Add tests for the new command.
