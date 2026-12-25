"""Many streams over one connection. docs/protocol.md specifies the protocol."""
from wire.connection import Connection
from wire.errors import ConnectionOver, StreamOver
from wire.events import Closed, Data, Pong, Ready, StreamOpened, StreamReset

__all__ = [
    "Closed", "Connection", "ConnectionOver", "Data", "Pong", "Ready", "StreamOpened", "StreamOver", "StreamReset",
]
