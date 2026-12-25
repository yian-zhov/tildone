Import all of a stock file or nothing

`python3 stock.py STORE import FILE` saves line by line, so a bad line stops it halfway with a traceback and
leaves STORE half updated. Change it:

- If any line is bad, do not change or create STORE, and exit with 1.
- Print each bad line to stderr as `line N: reason`, so that people can fix the file in one go. The header is
  line 1, and no quantity contains a line break.
- A line is bad if the item is empty, if the quantity is not a whole number of at least 0, or if the item
  already appeared earlier in the file.
- A good file updates the items it names and keeps the others, as now.
