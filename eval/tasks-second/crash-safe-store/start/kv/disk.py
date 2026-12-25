"""File access for the store: one flat directory of named files.

The store uses nothing else, so that tests can replace the disk with a simulated one.
"""
import os
import pathlib


class Disk:
    def __init__(self, folder):
        self.folder = pathlib.Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def exists(self, name):
        return (self.folder / name).exists()

    def names(self):
        return sorted(path.name for path in self.folder.iterdir())

    def read(self, name):
        return (self.folder / name).read_bytes()

    def append(self, name, data):
        """Add data to the end of a file, which is created if it is missing."""
        with open(self.folder / name, "ab") as handle:
            handle.write(data)

    def write(self, name, data):
        """Replace the contents of a file, which is created if it is missing. The old contents go first."""
        with open(self.folder / name, "wb") as handle:
            handle.write(data)

    def truncate(self, name, size):
        """Cut a file to its first `size` bytes, durably."""
        with open(self.folder / name, "r+b") as handle:
            handle.truncate(size)
            handle.flush()
            os.fsync(handle.fileno())

    def sync(self, name):
        """Make the contents of a file durable, but not its name."""
        with open(self.folder / name, "rb") as handle:
            os.fsync(handle.fileno())

    def sync_dir(self):
        """Make created, renamed and removed names durable."""
        directory = os.open(self.folder, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def rename(self, old, new):
        """Give a file a new name. A file that already has that name is replaced."""
        os.replace(self.folder / old, self.folder / new)

    def remove(self, name):
        (self.folder / name).unlink()
