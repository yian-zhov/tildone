# Durability

## What a crash can do

The store sees files only through `Disk`. After a crash:

- **Contents.** Bytes that were appended or written but not followed by `sync(name)` may be lost. What is left is
  the synced part and any prefix of the rest: nothing, all of it, or a cut in the middle of a record.
- **Names.** Creating, renaming and removing a file changes the directory. Such a change may be undone unless
  `sync_dir()` followed it. Changes to the directory survive in the order in which they were made, so if one of
  them survives, all earlier ones do too.
- The two are independent. A rename can survive although the contents of the renamed file were lost.
- `truncate` takes effect at once and needs no sync.

## What the store promises

1. When `put`, `delete`, `batch` or `compact` returns, its effect survives any crash.
2. A change that was running at the crash is there completely or not at all. This includes a `batch`: never only
   some of its changes.
3. `compact` changes no value, whenever a crash comes. It leaves one file, `store.log`, with one record for each
   key.
4. After a crash, opening the store works without help and removes what the crash left behind, such as half a
   record or a temporary file. The store can then be used as before. A crash while opening is also just a crash.
5. Damage that a crash cannot cause is not repaired silently. If a complete line does not match its checksum or
   cannot be read, opening raises `CorruptStore` and changes no file. Only the end of the log, after the last
   newline, can be half a record.
6. If the disk refuses an operation with an `OSError`, for example because it is full, the running change raises
   that error and has no effect. The store stays usable, and promises 1 to 5 hold for everything that follows.

## Format of the log

One line per record: the CRC-32 of the text in 8 hexadecimal digits, a space, and the text, which is JSON on one
line. `{"put": key, "value": value}` and `{"delete": key}` are records; add more kinds if you need them.
