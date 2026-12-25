import unittest

from frames import ACK, BYE, CREDIT, DATA, END, HELLO, PING, RESET, frame, hello, number, split
from wire import (
    Closed, Connection, ConnectionOver, Data, Pong, Ready, StreamOpened, StreamOver, StreamReset,
)


class ConnectionTest(unittest.TestCase):
    def ready(self, role="client", max_payload=1000, window=100, **own):
        """A connection after both HELLO frames. The numbers are those of the other side."""
        connection = Connection(role, **own)
        self.assertEqual(connection.receive(hello(max_payload, window)), [Ready()])
        connection.data_to_send()
        return connection

    def sent(self, connection):
        return split(connection.data_to_send())

    def test_hello(self):
        connection = Connection("client", max_payload=500, window=70000)
        self.assertEqual(connection.data_to_send(), hello(500, 70000))
        self.assertEqual(connection.data_to_send(), b"")

    def test_everything_waits_for_the_other_hello(self):
        connection = Connection("client")
        one, two = connection.open(), connection.open()
        connection.send(two, b"second", end=True)
        connection.ping(b"12345678")
        connection.send(one, b"first")
        self.assertEqual([found[0] for found in self.sent(connection)], [HELLO])
        self.assertEqual(connection.waiting(one), 5)
        connection.receive(hello())
        self.assertEqual(self.sent(connection), [
            (DATA, two, b"second", END), (PING, 0, b"12345678", 0), (DATA, one, b"first", 0)])

    def test_ids(self):
        client, server = Connection("client"), Connection("server")
        self.assertEqual([client.open(), client.open(), server.open(), server.open()], [1, 3, 2, 4])

    def test_receive_byte_by_byte(self):
        connection = Connection("server")
        data = hello() + frame(DATA, 1, b"abc") + frame(DATA, 1, b"", END) + frame(PING, 0, b"8 bytes.", ACK)
        events = [event for byte in data for event in connection.receive(bytes([byte]))]
        self.assertEqual(events, [
            Ready(), StreamOpened(1), Data(1, b"abc", False), Data(1, b"", True), Pong(b"8 bytes.")])

    def test_both_directions(self):
        connection = self.ready("server")
        connection.receive(frame(DATA, 1, b"question", END))
        connection.send(1, b"answer")
        connection.send(1, b"", end=True)
        self.assertEqual(self.sent(connection), [(DATA, 1, b"answer", 0), (DATA, 1, b"", END)])
        with self.assertRaises(StreamOver):
            connection.send(1, b"more")
        with self.assertRaises(ValueError):
            connection.send(3, b"never opened")

    def test_large_data_is_split(self):
        connection = self.ready(max_payload=64, window=1000)
        connection.send(connection.open(), bytes(130), end=True)
        self.assertEqual([(len(payload), flags) for _, _, payload, flags in self.sent(connection)],
                         [(64, 0), (64, 0), (2, END)])

    def test_data_waits_for_credit(self):
        connection = self.ready(window=100)
        one, two = connection.open(), connection.open()
        connection.send(one, bytes(150), end=True)
        connection.send(two, bytes(10))
        self.assertEqual(self.sent(connection), [(DATA, one, bytes(100), 0), (DATA, two, bytes(10), 0)])
        self.assertEqual((connection.waiting(one), connection.waiting(two)), (50, 0))
        connection.receive(frame(CREDIT, one, number(20)))
        self.assertEqual(self.sent(connection), [(DATA, one, bytes(20), 0)])
        connection.receive(frame(CREDIT, one, number(1000)))
        self.assertEqual(self.sent(connection), [(DATA, one, bytes(30), END)])

    def test_consume(self):
        connection = self.ready("server", window=100)
        connection.receive(frame(DATA, 1, bytes(60)))
        connection.consume(1, 40)
        self.assertEqual(self.sent(connection), [(CREDIT, 1, number(40), 0)])
        for size in (0, -1, 21):
            with self.assertRaises(ValueError):
                connection.consume(1, size)
        connection.receive(frame(DATA, 1, b"", END))
        connection.consume(1, 20)
        self.assertEqual(self.sent(connection), [])

    def test_reset(self):
        connection = self.ready()
        one, two = connection.open(), connection.open()
        connection.send(one, bytes(150))
        connection.data_to_send()
        connection.reset(one, 7)
        connection.reset(two)
        self.assertEqual(self.sent(connection), [(RESET, one, number(7), 0)])
        self.assertEqual(connection.waiting(one), 0)
        with self.assertRaises(StreamOver):
            connection.send(one, b"x")
        # These were on their way.
        late = frame(DATA, one, b"late") + frame(CREDIT, one, number(5)) + frame(RESET, one, number(0))
        self.assertEqual(connection.receive(late), [])
        self.assertEqual(self.sent(connection), [])

    def test_reset_by_the_other_side(self):
        connection = self.ready("server")
        connection.receive(frame(DATA, 1, b"x"))
        connection.send(1, bytes(150))
        connection.data_to_send()
        self.assertEqual(connection.receive(frame(RESET, 1, number(9))), [StreamReset(1, 9)])
        self.assertEqual(connection.waiting(1), 0)
        connection.reset(1)
        self.assertEqual(self.sent(connection), [])

    def test_ping(self):
        connection = self.ready()
        self.assertEqual(connection.receive(frame(PING, 0, b"abcdefgh")), [])
        self.assertEqual(self.sent(connection), [(PING, 0, b"abcdefgh", ACK)])
        with self.assertRaises(ValueError):
            connection.ping(b"short")

    def test_unknown_frames_and_flags_are_ignored(self):
        connection = self.ready("server")
        self.assertEqual(connection.receive(frame(9, 5, b"?") + frame(DATA, 1, b"x", 0x82)),
                         [StreamOpened(1), Data(1, b"x", False)])

    def test_close(self):
        connection = self.ready()
        stream = connection.open()
        connection.send(stream, b"x")
        connection.close(3)
        self.assertEqual(self.sent(connection), [(DATA, stream, b"x", 0), (BYE, 0, number(3), 0)])
        for call in (connection.open, lambda: connection.send(stream, b"x"), lambda: connection.ping(bytes(8))):
            with self.assertRaises(ConnectionOver):
                call()
        self.assertEqual(connection.receive(frame(PING, 0, bytes(8))), [])
        self.assertEqual(connection.data_to_send(), b"")

    def test_closed_by_the_other_side(self):
        connection = self.ready()
        self.assertEqual(connection.receive(frame(BYE, 0, number(6)) + b"rest"), [Closed(6, True)])
        self.assertEqual(connection.data_to_send(), b"")

    def test_broken_rules(self):
        opened = frame(DATA, 1, b"x")
        for name, data, code in (
            ("second hello", hello(), 1),
            ("data without a stream", frame(DATA, 0, b"x"), 1),
            ("ping with a stream", frame(PING, 1, bytes(8)), 1),
            ("data after the end", frame(DATA, 1, b"x", END) + opened, 1),
            ("an id of the receiver", frame(DATA, 2, b"x"), 1),
            ("reset before the stream begins", frame(RESET, 1, number(0)), 1),
            ("no credit in a credit", opened + frame(CREDIT, 1, number(0)), 1),
            ("too much data", frame(DATA, 1, bytes(60)) + frame(DATA, 1, bytes(41)), 2),
            ("too much credit", opened + frame(CREDIT, 1, number(2147483647)), 2),
            ("a payload that is too large", frame(DATA, 1, bytes(81)), 3),
            ("a short ping", frame(PING, 0, b"1"), 3),
        ):
            with self.subTest(name):
                connection = Connection("server", max_payload=80, window=100)
                connection.receive(hello())
                connection.data_to_send()
                self.assertEqual(connection.receive(data)[-1], Closed(code, False))
                self.assertEqual(self.sent(connection)[-1], (BYE, 0, number(code), 0))

    def test_a_wrong_start(self):
        for data, code in ((frame(PING, 0, bytes(8)), 1), (hello(version=2), 4), (hello(max_payload=63), 1)):
            connection = Connection("client")
            self.assertEqual(connection.receive(data), [Closed(code, False)])
            self.assertEqual(self.sent(connection)[-1], (BYE, 0, number(code), 0))
