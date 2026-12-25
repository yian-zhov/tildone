"""Write and read frames in the tests, independently of wire/."""
import struct

HELLO, DATA, CREDIT, RESET, PING, BYE = range(6)
END = ACK = 1


def frame(type, stream=0, payload=b"", flags=0):
    return struct.pack(">HBBI", len(payload), type, flags, stream) + payload


def number(value):
    return struct.pack(">I", value)


def hello(max_payload=1000, window=100, version=1):
    return frame(HELLO, 0, struct.pack(">BHI", version, max_payload, window))


def split(data):
    """The frames in some bytes, as (type, stream, payload, flags)."""
    found = []
    while data:
        size, type, flags, stream = struct.unpack(">HBBI", data[:8])
        assert len(data) >= 8 + size, "half a frame"
        found.append((type, stream, data[8:8 + size], flags))
        data = data[8 + size:]
    return found
