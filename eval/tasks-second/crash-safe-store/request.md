Make the store survive a crash at any moment

`kv` loses data when the process or the machine dies at the wrong time. Make it keep the promises in
`docs/durability.md`, which also says what a crash can do to files. Today it keeps few of them.

- Stores written by the current version must still open.
- Keep the public methods of `Store` and `Disk`, and do all file access of the store through its `Disk`: the
  tests replace it with a simulated one, `tests/simdisk.py`, that crashes after every possible step.
