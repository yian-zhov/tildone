"""Numbers from docs/protocol.md."""

VERSION = 1
HEADER = 8
MAX_CREDIT = 2147483647
SMALLEST_MAX_PAYLOAD = 64

# Types of frames
HELLO, DATA, CREDIT, RESET, PING, BYE = range(6)

# Flags
END = ACK = 1

# Codes
OK, PROTOCOL, FLOW, SIZE, WRONG_VERSION = range(5)
