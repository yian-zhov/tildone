"""An application: a server that sends files, and a client that asks for them.

The client opens a stream, sends the name and END. The server answers with the contents and END, or with RESET.
"""
from wire.connection import Connection
from wire.events import Closed, Data, StreamReset

NO_SUCH_FILE = 404


class FileServer:
    def __init__(self, files, **limits):
        self.files = files
        self.connection = Connection("server", **limits)
        self.names = {}

    def receive(self, data):
        for event in self.connection.receive(data):
            if isinstance(event, Data):
                self.names[event.stream] = self.names.get(event.stream, b"") + event.data
                if event.end:
                    self.answer(event.stream, self.names.pop(event.stream).decode("utf-8"))
                elif event.data:
                    self.connection.consume(event.stream, len(event.data))
            elif isinstance(event, StreamReset):
                self.names.pop(event.stream, None)

    def answer(self, stream, name):
        if name in self.files:
            self.connection.send(stream, self.files[name], end=True)
        else:
            self.connection.reset(stream, NO_SUCH_FILE)


class FileClient:
    def __init__(self, **limits):
        self.connection = Connection("client", **limits)
        self.wanted = {}  # stream -> name
        self.parts = {}
        self.files = {}  # name -> contents, or None if the server does not have it
        self.closed = None

    def ask(self, name):
        stream = self.connection.open()
        self.wanted[stream], self.parts[stream] = name, []
        self.connection.send(stream, name.encode("utf-8"), end=True)

    def receive(self, data):
        for event in self.connection.receive(data):
            if isinstance(event, Data):
                self.parts[event.stream].append(event.data)
                if event.data:
                    self.connection.consume(event.stream, len(event.data))
                if event.end:
                    self.files[self.wanted.pop(event.stream)] = b"".join(self.parts.pop(event.stream))
            elif isinstance(event, StreamReset):
                self.files[self.wanted.pop(event.stream)] = None
            elif isinstance(event, Closed):
                self.closed = event.code


def exchange(client, server, step=1000):
    """Carry bytes between the two, a few at a time, until both are quiet."""
    waiting = {client: b"", server: b""}
    while True:
        waiting[client] += server.connection.data_to_send()
        waiting[server] += client.connection.data_to_send()
        if not any(waiting.values()):
            return
        for side in (server, client):
            now, waiting[side] = waiting[side][:step], waiting[side][step:]
            side.receive(now)
