import os
import random
import struct
import sys
import unittest

sys.path.insert(0, os.getcwd())

from wire import (
    Closed, Connection, ConnectionOver, Data, Pong, Ready, StreamOpened, StreamOver, StreamReset,
)
from wire.files import FileClient, FileServer, exchange

HELLO, DATA, CREDIT, RESET, PING, BYE = range(6)
END = ACK = 1


def frame(type, stream=0, payload=b"", flags=0):
    return struct.pack(">HBBI", len(payload), type, flags, stream) + payload


def number(value):
    return struct.pack(">I", value)


def hello(max_payload=1000, window=100, version=1):
    return frame(HELLO, 0, struct.pack(">BHI", version, max_payload, window))


def sent(connection):
    data, found = connection.data_to_send(), []
    while data:
        size, type, flags, stream = struct.unpack(">HBBI", data[:8])
        assert len(data) >= 8 + size, "half a frame"
        found.append((type, stream, data[8:8 + size], flags))
        data = data[8 + size:]
    return found


def ready(role="client", max_payload=1000, window=100, **own):
    connection = Connection(role, **own)
    assert connection.receive(hello(max_payload, window)) == [Ready()]
    connection.data_to_send()
    return connection


class Acceptance(unittest.TestCase):
    def test_start(self):
        server = Connection("server", max_payload=64, window=7)
        stream, given_up = server.open(), server.open()
        server.send(given_up, b"never sent")
        server.reset(given_up)
        server.send(stream, bytes(12), end=True)
        self.assertEqual((stream, server.waiting(stream), server.waiting(given_up)), (2, 12, 0))
        self.assertEqual(server.data_to_send(), hello(64, 7))
        data = hello(64, 10)
        self.assertEqual(server.receive(data[:14]), [])
        self.assertEqual(server.receive(data[14:]), [Ready()])
        self.assertEqual(sent(server), [(DATA, 2, bytes(10), 0)])
        self.assertEqual(server.waiting(stream), 2)

    def test_an_end_needs_no_credit(self):
        connection = ready(window=10)
        stream = connection.open()
        connection.send(stream, bytes(10))
        self.assertEqual(sent(connection), [(DATA, stream, bytes(10), 0)])
        connection.send(stream, b"", end=True)
        self.assertEqual(sent(connection), [(DATA, stream, b"", END)])
        connection = ready("server", window=0)
        connection.receive(frame(DATA, 1, b"", END))
        connection.send(1, b"", end=True)
        self.assertEqual(sent(connection), [(DATA, 1, b"", END)])

    def test_sending(self):
        connection = ready(max_payload=64, window=100)
        stream = connection.open()
        connection.send(stream, b"")
        self.assertEqual(sent(connection), [])
        connection.send(stream, bytes(90))
        connection.send(stream, bytes(90))
        self.assertEqual([len(found[2]) for found in sent(connection)], [64, 26, 10])
        connection.send(stream, b"last", end=True)
        self.assertEqual(connection.waiting(stream), 84)
        connection.receive(frame(CREDIT, stream, number(80)))
        connection.receive(frame(CREDIT, stream, number(4)))
        self.assertEqual([(found[2][-4:], found[3]) for found in sent(connection)],
                         [(bytes(4), 0), (bytes(4), 0), (b"last", END)])
        with self.assertRaises(StreamOver):
            connection.send(stream, b"")

    def test_one_direction_stays_open(self):
        connection = ready()
        stream = connection.open()
        connection.send(stream, b"ask", end=True)
        self.assertEqual(connection.receive(frame(DATA, stream, b"answer")), [Data(stream, b"answer", False)])
        connection.data_to_send()
        connection.consume(stream, 6)
        self.assertEqual(sent(connection), [(CREDIT, stream, number(6), 0)])
        self.assertEqual(connection.receive(frame(DATA, stream, b"", END)), [Data(stream, b"", True)])
        # Now it is closed.
        self.assertEqual(connection.receive(frame(DATA, stream, b"x") + frame(CREDIT, stream, number(1))), [])
        connection.consume(stream, 1)
        connection.reset(stream)
        self.assertEqual((sent(connection), connection.waiting(stream)), ([], 0))
        with self.assertRaises(StreamOver):
            connection.send(stream, b"x")

    def test_streams_begin_in_any_order(self):
        connection = ready("server")
        self.assertEqual(connection.receive(frame(DATA, 5, b"") + frame(DATA, 1, b"x", END)), [
            StreamOpened(5), Data(5, b"", False), StreamOpened(1), Data(1, b"x", True)])
        connection.reset(5)
        self.assertEqual(connection.receive(frame(DATA, 3, b"y") + frame(DATA, 5, b"z")),
                         [StreamOpened(3), Data(3, b"y", False)])

    def test_the_own_window(self):
        connection = Connection("server", window=50)
        connection.receive(hello())
        connection.receive(frame(DATA, 1, bytes(50)) + frame(DATA, 3, bytes(50)) + frame(DATA, 1, b""))
        connection.consume(1, 30)
        self.assertEqual(connection.receive(frame(DATA, 1, bytes(30))), [Data(1, bytes(30), False)])
        with self.assertRaises(ValueError):
            connection.consume(1, 51)
        connection.consume(1, 50)
        connection.consume(3, 1)
        self.assertEqual(connection.receive(frame(DATA, 3, bytes(2))), [Closed(2, False)])

    def test_reset(self):
        connection = ready("server", window=10)
        connection.receive(frame(DATA, 1, b"x") + frame(DATA, 3, b"x", END))
        connection.send(1, bytes(20))
        connection.data_to_send()
        self.assertEqual(connection.receive(frame(RESET, 1, number(4)) + frame(RESET, 3, number(5))),
                         [StreamReset(1, 4), StreamReset(3, 5)])
        self.assertEqual(connection.receive(frame(CREDIT, 1, number(50))), [])
        self.assertEqual((sent(connection), connection.waiting(1)), ([], 0))
        self.assertEqual(connection.receive(frame(DATA, 1, b"late")), [])
        with self.assertRaises(ValueError):
            connection.reset(7)

    def test_pings(self):
        connection = Connection("client")
        connection.ping(b"01234567")
        connection.data_to_send()
        self.assertEqual(connection.receive(hello() + frame(PING, 0, b"abcdefgh") + frame(PING, 0, b"01234567", ACK)),
                         [Ready(), Pong(b"01234567")])
        self.assertEqual(sent(connection), [(PING, 0, b"01234567", 0), (PING, 0, b"abcdefgh", ACK)])

    def test_the_end(self):
        connection = ready()
        stream = connection.open()
        connection.send(stream, bytes(200))
        connection.data_to_send()
        self.assertEqual(connection.receive(frame(BYE, 0, number(0))), [Closed(0, True)])
        connection.close(1)
        self.assertEqual(connection.receive(hello() + frame(CREDIT, stream, number(5))), [])
        self.assertEqual(connection.data_to_send(), b"")
        with self.assertRaises(ConnectionOver):
            connection.send(stream, b"x")

    def test_events_before_an_error_are_reported(self):
        connection = ready("server")
        connection.receive(frame(DATA, 1, b"a"))
        connection.send(1, b"b")
        wrong = frame(DATA, 1, b"c") + frame(CREDIT, 9, number(1)) + frame(PING, 0, bytes(8))
        self.assertEqual(connection.receive(wrong), [Data(1, b"c", False), Closed(1, False)])
        self.assertEqual(sent(connection), [(DATA, 1, b"b", 0), (BYE, 0, number(1), 0)])

    def test_broken_rules(self):
        begun = frame(DATA, 1, b"x")
        for name, data, code in (
            ("credit without a stream", frame(CREDIT, 0, number(1)), 1),
            ("bye with a stream", frame(BYE, 1, number(0)), 1),
            ("credit before the stream begins", frame(CREDIT, 3, number(1)), 1),
            ("credit for an id of the receiver", frame(CREDIT, 2, number(1)), 1),
            ("reset for an id of the receiver", frame(RESET, 4, number(1)), 1),
            ("an empty frame after the end", frame(DATA, 1, b"x", END) + frame(DATA, 1), 1),
            ("credit over the maximum", begun + 2 * frame(CREDIT, 1, number(1073741800)), 2),
            ("only the header of a large frame", frame(DATA, 1, bytes(101))[:8], 3),
            ("a large frame of an unknown type", frame(77, 0, bytes(101))[:8], 3),
            ("a long credit", begun + frame(CREDIT, 1, bytes(5)), 3),
            ("a short bye", frame(BYE, 0, b""), 3),
        ):
            with self.subTest(name):
                connection = Connection("server", max_payload=100, window=1000)
                connection.receive(hello())
                connection.data_to_send()
                self.assertEqual(connection.receive(data)[-1:], [Closed(code, False)])
                self.assertEqual(sent(connection)[-1:], [(BYE, 0, number(code), 0)])

    def test_the_largest_credit_is_allowed(self):
        connection = ready("server")
        connection.receive(frame(DATA, 1, b"x"))
        self.assertEqual(connection.receive(frame(CREDIT, 1, number(2147483547))), [])

    def test_two_connections_with_random_traffic(self):
        for seed in range(12):
            order = random.Random(seed)
            sides = [
                Connection(role, max_payload=order.choice([64, 100, 5000]), window=order.choice([1, 50, 3000]))
                for role in ("client", "server")
            ]
            wires = [bytearray(), bytearray()]  # to each side
            open_streams = [[], []]
            expected, got = {}, {}  # by sender and stream
            steps = 0
            while steps < 200 or any(wires):
                steps += 1
                self.assertLess(steps, 100_000, "the traffic never ends")
                if steps < 200:
                    self.act(order, sides, open_streams, expected)
                for side, connection in enumerate(sides):
                    wires[1 - side] += connection.data_to_send()
                    size = order.randrange(1, 300)
                    now = bytes(wires[side][:size])
                    del wires[side][:size]
                    for event in connection.receive(now):
                        self.assertNotIsInstance(event, (Closed, StreamReset), seed)
                        if isinstance(event, Data):
                            got[1 - side, event.stream] = got.get((1 - side, event.stream), b"") + event.data
                            if event.data:
                                connection.consume(event.stream, len(event.data))
                    wires[1 - side] += connection.data_to_send()
            self.assertEqual({key: data for key, data in got.items() if data}, expected, seed)

    def act(self, order, sides, open_streams, expected):
        side = order.randrange(2)
        if order.random() < 0.2:
            open_streams[side].append(sides[side].open())
        elif open_streams[side]:
            stream = order.choice(open_streams[side])
            data = bytes(order.randrange(256) for _ in range(order.randrange(1, 200)))
            end = order.random() < 0.2
            sides[side].send(stream, data, end)
            expected[side, stream] = expected.get((side, stream), b"") + data
            if end:
                open_streams[side].remove(stream)

    def test_files(self):
        files = {"a": bytes(100_000), "b": b"b", "": b"no name"}
        client, server = FileClient(window=1), FileServer(files, max_payload=64, window=2)
        client.ask("a")
        for name in ("b", "", "none"):
            client.ask(name)
        exchange(client, server, 700)
        self.assertEqual(client.files, {**files, "none": None})


if __name__ == "__main__":
    unittest.main()
