Add a --json option to count.py

`python3 count.py FILE` prints the number of lines, words and characters as text. With `--json` it must print
one JSON object with the integer keys `lines`, `words` and `characters` instead. The output without `--json`
must not change. The tests in `tests/` show both.
