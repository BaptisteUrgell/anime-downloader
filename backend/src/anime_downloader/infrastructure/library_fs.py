from __future__ import annotations

import shutil
from pathlib import Path


def unlink_if_exists(path: Path) -> None:
    path.unlink(missing_ok=True)


def rmtree_if_exists(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)


def remove_empty_parents(path: Path, stop_at: Path) -> None:
    stop = stop_at.resolve()
    current = path.parent.resolve() if path.suffix else path.resolve()
    if current != stop and not current.is_relative_to(stop):
        return
    while current != stop:
        if not current.is_dir():
            break
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent.resolve()