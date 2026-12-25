Fix slugify for repeated separators

`slugify` in `textkit.py` returns several hyphens in a row, and hyphens at the ends, when the text has
repeated spaces or punctuation. A run of characters that are not letters or digits must become one hyphen,
and the result must not start or end with a hyphen. The tests in `tests/` show the expected results.
