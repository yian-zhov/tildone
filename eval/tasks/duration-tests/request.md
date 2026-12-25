Test parse_duration properly

`duration.py` is correct, but `tests/test_duration.py` covers almost nothing. Extend the tests so that they
fail if any of these stops being true:

- `h`, `m` and `s` mean hours, minutes and seconds, alone and together, as in `1h30m5s`;
- spaces around the text are ignored;
- `ValueError` is raised for an empty text, for a number without a unit, for a negative number, and for units
  in the wrong order, as in `30m1h`.

Do not change `duration.py`.
