"""What Connection.receive reports to the application."""
from typing import NamedTuple


class Ready(NamedTuple):
    """The HELLO of the other side arrived."""


class StreamOpened(NamedTuple):
    """The other side began a stream. The event for its first data follows."""
    stream: int


class Data(NamedTuple):
    """A DATA frame arrived. One without payload and END is reported too."""
    stream: int
    data: bytes
    end: bool


class StreamReset(NamedTuple):
    """The other side gave a stream up."""
    stream: int
    code: int


class Pong(NamedTuple):
    """The answer to a ping."""
    payload: bytes


class Closed(NamedTuple):
    """The connection is over: the other side sent BYE, or it broke a rule and got one."""
    code: int
    by_other_side: bool
