"""Restricted storage for the original HTTP bodies received from the broker."""

import os
import stat
from contextlib import contextmanager
from pathlib import Path

from availability.services.experiment_runner import ExperimentBlocked, manifest_digest
from availability.services.issue97_stage_d_policy import sha256


@contextmanager
def open_custody(directory):
    path = Path(directory).absolute()
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ExperimentBlocked("Broker originals require an operator-owned mode 0700 directory")
        # A Git checkout is never a suitable repository for original responses.
        if any((parent / ".git").exists() for parent in (path.resolve(), *path.resolve().parents)):
            raise ExperimentBlocked("Broker custody directory must be outside any Git checkout")
        yield Custody(fd, manifest_digest({"path": str(path.resolve()), "device": info.st_dev, "inode": info.st_ino}))
    finally:
        os.close(fd)


class Custody:
    def __init__(self, fd, identity):
        self.fd = fd
        self.identity = identity

    @staticmethod
    def _name(call):
        return f"{call.attempt.experiment_id}-{call.attempt.ordinal}-{call.ordinal}.json"

    def seal(self, call, content):
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(self._name(call), flags, 0o600, dir_fd=self.fd), "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(self.fd)
        return sha256(content)

    def read(self, call):
        with os.fdopen(os.open(self._name(call), os.O_RDONLY | os.O_NOFOLLOW, dir_fd=self.fd), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
                raise ExperimentBlocked("Broker original has unexpected ownership or mode")
            content = stream.read()
        if sha256(content) != call.body_sha256:
            raise ExperimentBlocked("Sealed broker original differs from the durable call digest")
        return content
