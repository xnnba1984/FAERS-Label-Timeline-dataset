from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Union


PathLike = Union[str, os.PathLike]


def ensure_dir(path: PathLike) -> None:
    Path(path).mkdir(parents=True, exist_ok=True)


def sha256_file(path: PathLike, chunk_size: int = 65536) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_bytes(path: PathLike, content: bytes) -> None:
    path = Path(path)
    ensure_dir(path.parent)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with open(tmp_path, "wb") as fh:
        fh.write(content)
    os.replace(tmp_path, path)
