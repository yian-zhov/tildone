# The wire protocol

Two sides, a client and a server, exchange streams of bytes over one reliable connection. Either side can open
streams. Each stream carries data in both directions. All numbers are unsigned and big-endian.

## Frames

A frame has a header of 8 bytes and a payload:

| Bytes | Meaning |
|---|---|
| 2 | length of the payload |
| 1 | type |
| 1 | flags |
| 4 | stream, or 0 if the frame is about the connection |

| Type | Name | Stream | Payload | Flag 1 |
|---|---|---|---|---|
| 0 | HELLO | 0 | version (1 byte), max_payload (2 bytes), window (4 bytes) | |
| 1 | DATA | yes | up to max_payload bytes | END |
| 2 | CREDIT | yes | number of bytes (4 bytes), at least 1 | |
| 3 | RESET | yes | code (4 bytes) | |
| 4 | PING | 0 | any 8 bytes | ACK |
| 5 | BYE | 0 | code (4 bytes) | |

Flags without a meaning are ignored. So are frames of an unknown type, apart from the limit on their size.

## Start

Each side sends HELLO as its first frame, without waiting for the other. Apart from BYE, it sends nothing else until
the HELLO of the other side has arrived; until then, everything that the application wants to send waits, and is
then sent in the same order. HELLO tells the other side what the sender accepts: the largest payload of a frame, at least 64, and
the window with which each stream starts. The version is 1.

## Streams

- The client uses the ids 1, 3, 5, ..., the server 2, 4, 6, .... `open` hands them out in this order but sends
  nothing. A stream begins with its first DATA frame. Streams can begin in another order than their ids.
- END on a DATA frame says that its sender sends no more data on this stream. The other direction stays open.
- A stream is closed when both sides have sent END, or when one side has sent RESET. Frames for a closed stream are
  ignored, because they can have been on their way.
- RESET gives a stream up at once, in both directions. Data that still waits to be sent is dropped. For a stream
  that has not begun, no RESET is sent.

## Flow control

- For each stream and direction, the sender may send as many bytes of payload as the window of the receiver's HELLO
  says. Each DATA frame uses up credit for its payload, and each CREDIT frame adds to it. The credit can never
  become larger than 2147483647.
- `consume` tells the connection that the application is done with some of the bytes it got. That sends a CREDIT
  frame for the same number at once, unless the other side has already sent END or the stream is closed.
- Data beyond the credit waits and is sent as soon as credit arrives.
- Data is sent as early as possible, in frames that are as large as the data at hand, the credit and the
  max_payload of the other side allow. END is a flag of the frame with the last byte. If that has already been
  sent, or there is none, END goes out in an empty frame. No other empty frames are sent, but a side has to accept
  them.
- Only the payload of DATA counts. An empty frame needs no credit.

## Pings

A side answers a PING without ACK at once with the same payload and ACK. A PING with ACK is reported.

## End and errors

BYE ends the connection at once. Its sender sends nothing after it, and its receiver sends nothing in reply.

If the other side breaks a rule, the connection is over: send BYE with one of these codes.

| Code | Name | Reason |
|---|---|---|
| 0 | OK | no error |
| 1 | PROTOCOL | any other broken rule |
| 2 | FLOW | more data than the credit allows, or a CREDIT that makes the credit too large |
| 3 | SIZE | a payload over the receiver's own max_payload, or of the wrong size for its type |
| 4 | VERSION | HELLO with another version |

These break a rule, among others:

- a first frame that is not HELLO, or a second HELLO;
- a frame about the connection with a stream, or the other way round;
- DATA after END, on a stream that is not closed yet;
- a frame for a stream with an id of the receiver that the receiver has not handed out;
- CREDIT or RESET for a stream of the sender that has not begun;
- a CREDIT of 0, or a max_payload below 64 in HELLO.

A payload that is too large is an error as soon as the header has arrived.
