Replace the setting retries with max_attempts

`retries` counts the tries after the first one, which confuses people. Replace it with `max_attempts`, which
counts every try, the first one included. What the program does by default must stay the same.

- The new names are `max_attempts` in the file, `FETCH_MAX_ATTEMPTS` in the environment and `--max-attempts`
  on the command line. `load` returns the value under `max_attempts`.
- Existing files that still say `retries` must keep working and mean what they meant. If a file has both,
  `max_attempts` wins. The old environment variable and option can go.
- Update everything that describes or shows the setting. The example file must still ask for the same number
  of tries.
