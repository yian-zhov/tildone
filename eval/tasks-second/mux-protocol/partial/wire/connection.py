"""One side of a connection, without input and output."""
import struct

from wire.constants import (
    ACK, BYE, CREDIT, DATA, END, FLOW, HEADER, HELLO, MAX_CREDIT, PING, PROTOCOL, RESET, SIZE, SMALLEST_MAX_PAYLOAD,
    VERSION, WRONG_VERSION,
)
from wire.errors import ConnectionOver, StreamOver
from wire.events import Closed, Data, Pong, Ready, StreamOpened, StreamReset

HEAD = struct.Struct(">HBBI")
HELLO_PAYLOAD = struct.Struct(">BHI")
NUMBER = struct.Struct(">I")
SIZES = {HELLO: HELLO_PAYLOAD.size, CREDIT: 4, RESET: 4, PING: 8, BYE: 4}  # DATA has any size


class BrokenRule(Exception):
    """The other side broke a rule."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Stream:
    def __init__(self, window, credit):
        self.window = window  # what the other side may still send
        self.credit = credit  # what this side may still send
        self.unconsumed = 0  # bytes that were reported to the application, but not consumed
        self.waiting = bytearray()
        self.begun = False  # has there been a DATA frame?
        self.end_wanted = self.end_sent = self.end_received = False


class Connection:
    """`role` is "client" or "server". The numbers are what this side accepts, see HELLO.

    Methods that send raise ConnectionOver after the end of the connection, and ValueError for a stream that
    neither side has opened.
    """

    def __init__(self, role, max_payload=16384, window=65536):
        if role not in ("client", "server"):
            raise ValueError(f"unknown role {role!r}")
        self._max_payload, self._window = max_payload, window
        self._next_id = 1 if role == "client" else 2
        self._streams = {}  # those that are not closed
        self._closed = set()  # ids
        self._peer = None  # the HELLO of the other side: (max_payload, window)
        self._postponed = []  # what to do when it arrives
        self._over = False
        self._incoming, self._outgoing = bytearray(), bytearray()
        self._emit(HELLO, 0, HELLO_PAYLOAD.pack(VERSION, max_payload, window))

    def receive(self, data):
        """Take bytes from the other side, cut anywhere, and return the events they cause, in order.

        If the other side breaks a rule, the last event is Closed. After the end of the connection, all bytes are
        ignored.
        """
        self._incoming += data
        events = []
        try:
            while not self._over:
                frame = self._next_frame()
                if frame is None:
                    break
                self._handle(events, *frame)
        except BrokenRule as problem:
            self.close(problem.code)
            events.append(Closed(problem.code, False))
        return events

    def data_to_send(self):
        """Return the bytes for the other side that were not returned before. Works after the end too."""
        data = bytes(self._outgoing)
        self._outgoing.clear()
        return data

    def open(self):
        """Return the id of a new stream."""
        self._check_connection()
        stream, self._next_id = self._next_id, self._next_id + 2
        self._streams[stream] = Stream(self._window, self._peer[1] if self._peer else 0)
        return stream

    def send(self, stream, data, end=False):
        """Send data, and END after it if `end` is true. Raises StreamOver if END was sent before or the stream is
        closed."""
        self._check_connection()
        state = self._find(stream)
        if state is None or state.end_wanted:
            raise StreamOver(stream)
        state.waiting += data
        state.end_wanted = bool(end)
        self._when_ready(lambda: self._send_waiting(stream))

    def waiting(self, stream):
        """How many bytes wait for credit or for the HELLO of the other side. 0 for a closed stream."""
        state = self._find(stream)
        return len(state.waiting) if state else 0

    def consume(self, stream, size):
        """Give credit back for bytes that were reported. ValueError if `size` is not positive, or is more than was
        reported on this stream and not consumed yet. For a closed stream, this does nothing."""
        self._check_connection()
        state = self._find(stream)
        if state is None:
            return
        if not 0 < size <= state.unconsumed:
            raise ValueError(f"cannot consume {size} of {state.unconsumed} bytes")
        state.unconsumed -= size
        if not state.end_received:
            state.window += size
            self._emit(CREDIT, stream, NUMBER.pack(size))

    def reset(self, stream, code=0):
        """Give a stream up. For a closed stream, this does nothing."""
        self._check_connection()
        state = self._find(stream)
        if state is None:
            return
        if state.begun:
            self._emit(RESET, stream, NUMBER.pack(code))
        self._forget(stream)

    def ping(self, payload):
        """Send a ping with 8 bytes. ValueError for another size."""
        self._check_connection()
        if len(payload) != 8:
            raise ValueError("a ping has 8 bytes")
        self._when_ready(lambda: self._emit(PING, 0, bytes(payload)))

    def close(self, code=0):
        """End the connection with BYE. This reports no event, and does nothing if the connection is over."""
        if not self._over:
            self._emit(BYE, 0, NUMBER.pack(code))
            self._end()

    # Helpers for both directions.

    def _check_connection(self):
        if self._over:
            raise ConnectionOver

    def _find(self, stream):
        """The state of a stream, or None if it is closed."""
        if stream not in self._streams and stream not in self._closed:
            raise ValueError(f"there is no stream {stream}")
        return self._streams.get(stream)

    def _forget(self, stream):
        del self._streams[stream]
        self._closed.add(stream)

    def _forget_if_done(self, stream):
        state = self._streams[stream]
        if state.end_sent and state.end_received:
            self._forget(stream)

    def _end(self):
        self._over = True
        self._closed.update(self._streams)
        self._streams.clear()
        self._postponed.clear()
        self._incoming.clear()

    # Sending.

    def _emit(self, type, stream, payload, flags=0):
        self._outgoing += HEAD.pack(len(payload), type, flags, stream) + payload

    def _when_ready(self, action):
        if self._peer:
            action()
        else:
            self._postponed.append(action)

    def _send_waiting(self, stream):
        """Send what the credit allows."""
        state = self._streams.get(stream)
        while state and state.credit and not state.end_sent:
            size = min(len(state.waiting), state.credit, self._peer[0])
            is_last = state.end_wanted and size == len(state.waiting)
            if not size and not is_last:
                return
            self._emit(DATA, stream, bytes(state.waiting[:size]), END if is_last else 0)
            del state.waiting[:size]
            state.credit -= size
            state.begun, state.end_sent = True, is_last
            self._forget_if_done(stream)

    # Receiving.

    def _next_frame(self):
        """The next complete frame as (type, flags, stream, payload), or None."""
        if len(self._incoming) < HEADER:
            return None
        size, type, flags, stream = HEAD.unpack_from(self._incoming)
        if self._peer is None and type != HELLO:
            raise BrokenRule(PROTOCOL)
        if size > self._max_payload or size != SIZES.get(type, size):
            raise BrokenRule(SIZE)
        if len(self._incoming) < HEADER + size:
            return None
        payload = bytes(self._incoming[HEADER:HEADER + size])
        del self._incoming[:HEADER + size]
        return type, flags, stream, payload

    def _handle(self, events, type, flags, stream, payload):
        if type in (HELLO, PING, BYE):
            if stream:
                raise BrokenRule(PROTOCOL)
            self._handle_connection(events, type, flags, payload)
        elif type in (DATA, CREDIT, RESET):
            self._handle_stream(events, type, flags, stream, payload)

    def _handle_connection(self, events, type, flags, payload):
        if type == HELLO:
            self._handle_hello(events, *HELLO_PAYLOAD.unpack(payload))
        elif type == BYE:
            self._end()
            events.append(Closed(NUMBER.unpack(payload)[0], True))
        elif flags & ACK:
            events.append(Pong(payload))
        else:
            self._emit(PING, 0, payload, ACK)

    def _handle_hello(self, events, version, max_payload, window):
        if version != VERSION:
            raise BrokenRule(WRONG_VERSION)
        if self._peer or max_payload < SMALLEST_MAX_PAYLOAD:
            raise BrokenRule(PROTOCOL)
        self._peer = max_payload, window
        for state in self._streams.values():
            state.credit = window
        postponed, self._postponed = self._postponed, []
        for action in postponed:
            action()
        events.append(Ready())

    def _handle_stream(self, events, type, flags, stream, payload):
        if stream in self._closed:
            return
        state = self._streams.get(stream)
        if state is None and type == DATA and stream and stream % 2 != self._next_id % 2:
            state = self._streams[stream] = Stream(self._window, self._peer[1])
            state.begun = True
            events.append(StreamOpened(stream))
        if state is None or not state.begun:
            raise BrokenRule(PROTOCOL)
        if type == DATA:
            self._handle_data(events, state, stream, payload, bool(flags & END))
        elif type == RESET:
            self._forget(stream)
            events.append(StreamReset(stream, NUMBER.unpack(payload)[0]))
        else:
            added, = NUMBER.unpack(payload)
            if not added:
                raise BrokenRule(PROTOCOL)
            if state.credit + added > MAX_CREDIT:
                raise BrokenRule(FLOW)
            state.credit += added
            self._send_waiting(stream)

    def _handle_data(self, events, state, stream, payload, end):
        if state.end_received:
            raise BrokenRule(PROTOCOL)
        if len(payload) > state.window:
            raise BrokenRule(FLOW)
        state.window -= len(payload)
        state.unconsumed += len(payload)
        state.end_received = end
        events.append(Data(stream, payload, end))
        self._forget_if_done(stream)
