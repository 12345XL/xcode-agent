from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path


@dataclass(frozen=True)
class FileSnapshot:
    path: str
    size: int
    mtime_ns: int
    content_hash: str
    partial: bool = False

    @classmethod
    def from_path(cls, path: Path, partial: bool = False) -> FileSnapshot:
        data = path.read_bytes()
        stat = path.stat()
        return cls(
            path=str(path),
            size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
            content_hash=sha256(data).hexdigest(),
            partial=partial,
        )
