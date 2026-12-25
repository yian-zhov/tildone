class ConnectionOver(Exception):
    """The connection has ended, so nothing can be sent any more."""


class StreamOver(Exception):
    """This side has sent END on the stream, or the stream is closed."""
