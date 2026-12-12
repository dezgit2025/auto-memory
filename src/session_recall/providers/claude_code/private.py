"""Keep the index private: it holds whole conversations in full-text mode."""
from __future__ import annotations

import os
import pathlib

_SUFFIXES = ("", "-wal", "-shm")


def precreate_private(path: pathlib.Path) -> None:
    """Create a missing index file already at mode 600 (no 644 window)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))


def secure_index_files(path: pathlib.Path) -> None:
    """Set the index and its -wal / -shm files (when present) to mode 600."""
    for suffix in _SUFFIXES:
        try:
            os.chmod(path.parent / (path.name + suffix), 0o600)
        except FileNotFoundError:
            pass
