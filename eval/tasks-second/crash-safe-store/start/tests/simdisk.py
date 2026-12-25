"""A disk in memory that can crash after any step, as docs/durability.md describes.

    disk = SimDisk()
    disk.crash_at = 3                     # the third step from now raises Crash and does nothing
    for after in disk.after_crash(): ...  # every disk that the crash could leave behind
"""


class Crash(BaseException):
    """The machine stopped. Not an Exception, so that the store cannot handle it by accident."""


class File:
    def __init__(self, data=b"", synced=0):
        self.data, self.synced = data, synced


class SimDisk:
    def __init__(self, files=None):
        self.files = {name: File(data, len(data)) for name, data in (files or {}).items()}
        self.durable_names = dict(self.files)  # the directory after the last sync_dir
        self.pending = []  # the directory after each change since then
        self.steps = 0
        self.crash_at = None
        self.refuse_at = None

    # What Disk does.

    def exists(self, name):
        return name in self.files

    def names(self):
        return sorted(self.files)

    def read(self, name):
        return self._file(name).data

    def append(self, name, data):
        self._step(lambda: self._append(name, data[:len(data) // 2]))
        self._append(name, data)

    def write(self, name, data):
        self._step(lambda: self._write(name, data[:len(data) // 2]))
        self._write(name, data)

    def truncate(self, name, size):
        self._step()
        file = self._file(name)
        file.data = file.data[:size]
        file.synced = len(file.data)

    def sync(self, name):
        self._step()
        file = self._file(name)
        file.synced = len(file.data)

    def sync_dir(self):
        self._step()
        self.durable_names, self.pending = dict(self.files), []

    def rename(self, old, new):
        self._step()
        file = self._file(old)
        self.files = {**{name: kept for name, kept in self.files.items() if name != old}, new: file}
        self._directory_changed()

    def remove(self, name):
        self._step()
        self._file(name)
        self.files = {kept: file for kept, file in self.files.items() if kept != name}
        self._directory_changed()

    # What a test does.

    def after_crash(self):
        """Every way in which directory changes and unsynced bytes can survive."""
        for names in [self.durable_names, *self.pending]:
            for part in (0.0, 0.5, 0.9, 1.0):
                yield SimDisk({name: self._survivor(file, part) for name, file in names.items()})

    def contents(self):
        return {name: file.data for name, file in self.files.items()}

    # Details.

    @staticmethod
    def _survivor(file, part):
        return file.data[:file.synced + int((len(file.data) - file.synced) * part)]

    def _step(self, half=None):
        """A write that crashes or is refused has written half of its data."""
        self.steps += 1
        if self.steps == self.crash_at or self.steps == self.refuse_at:
            if half:
                half()
            raise Crash() if self.steps == self.crash_at else OSError(28, "No space left on device")

    def _file(self, name):
        if name not in self.files:
            raise FileNotFoundError(name)
        return self.files[name]

    def _create(self, name):
        if name not in self.files:
            self.files = {**self.files, name: File()}
            self._directory_changed()

    def _append(self, name, data):
        self._create(name)
        self.files[name].data += data

    def _write(self, name, data):
        self._create(name)
        self.files[name].data = data
        self.files[name].synced = 0

    def _directory_changed(self):
        self.pending.append(dict(self.files))
