from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import json

from .utils_io import atomic_write_bytes, ensure_dir


REQUIRED_KEYS = {"url", "fetched_at_utc", "bytes", "sha256", "config_hash", "tool_version"}


def _validate_meta(meta: Dict[str, Any]) -> None:
    missing = REQUIRED_KEYS - set(meta)
    if missing:
        raise ValueError(f"Missing provenance metadata keys: {', '.join(sorted(missing))}")


def record_provenance(path_json: str | Path, meta: Dict[str, Any]) -> None:
    _validate_meta(meta)
    if isinstance(meta.get("fetched_at_utc"), datetime):
        meta = dict(meta)
        meta["fetched_at_utc"] = meta["fetched_at_utc"].astimezone(timezone.utc).isoformat()
    path = Path(path_json)
    ensure_dir(path.parent)
    atomic_write_bytes(path, json.dumps(meta, indent=2).encode("utf-8"))
