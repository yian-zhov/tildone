import unittest

from wire.files import FileClient, FileServer, exchange

FILES = {"small": b"hello", "empty": b"", "large": bytes(range(256)) * 400}


class FilesTest(unittest.TestCase):
    def test_many_files_at_the_same_time(self):
        for step in (7, 1000):
            client, server = FileClient(max_payload=100, window=300), FileServer(FILES, window=3)
            names = ["large", "small", "missing", "empty", "a name that is longer than the window"]
            for name in names:
                client.ask(name)
            exchange(client, server, step)
            self.assertEqual(client.files, {name: FILES.get(name) for name in names})
            self.assertIsNone(client.closed)
