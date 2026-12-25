Implement the connection of the wire protocol

`docs/protocol.md` specifies a protocol that carries many streams over one connection. `wire/connection.py` has the
interface of `Connection`, but no code behind it. Implement it completely.

- `Connection` does no input or output of its own: bytes go in through `receive` and come out of `data_to_send`.
- `wire/files.py` is an application that uses it. It should work as it is, like the constants and events.
- The tests cover the main parts of the specification. What they leave out counts too.
