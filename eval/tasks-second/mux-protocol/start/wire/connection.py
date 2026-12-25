"""One side of a connection, without input and output."""


class Connection:
    """`role` is "client" or "server". The numbers are what this side accepts, see HELLO.

    Methods that send raise ConnectionOver after the end of the connection, and ValueError for a stream that
    neither side has opened.
    """

    def __init__(self, role, max_payload=16384, window=65536):
        raise NotImplementedError

    def receive(self, data):
        """Take bytes from the other side, cut anywhere, and return the events they cause, in order.

        If the other side breaks a rule, the last event is Closed. After the end of the connection, all bytes are
        ignored.
        """
        raise NotImplementedError

    def data_to_send(self):
        """Return the bytes for the other side that were not returned before. Works after the end too."""
        raise NotImplementedError

    def open(self):
        """Return the id of a new stream."""
        raise NotImplementedError

    def send(self, stream, data, end=False):
        """Send data, and END after it if `end` is true. Raises StreamOver if END was sent before or the stream is
        closed."""
        raise NotImplementedError

    def waiting(self, stream):
        """How many bytes wait for credit or for the HELLO of the other side. 0 for a closed stream."""
        raise NotImplementedError

    def consume(self, stream, size):
        """Give credit back for bytes that were reported. ValueError if `size` is not positive, or is more than was
        reported on this stream and not consumed yet. For a closed stream, this does nothing."""
        raise NotImplementedError

    def reset(self, stream, code=0):
        """Give a stream up. For a closed stream, this does nothing."""
        raise NotImplementedError

    def ping(self, payload):
        """Send a ping with 8 bytes. ValueError for another size."""
        raise NotImplementedError

    def close(self, code=0):
        """End the connection with BYE. This reports no event, and does nothing if the connection is over."""
        raise NotImplementedError
