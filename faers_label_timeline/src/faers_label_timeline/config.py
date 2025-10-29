from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

import yaml


@dataclass
class PathsConfig:
    raw_faers: Path
    raw_dailymed: Path
    processed_faers: Path
    processed_labels: Path
    processed_joined: Path
    qc_dir: Path
    provenance_dir: Path


@dataclass
class Config:
    paths: PathsConfig
    faers: Dict[str, Any]
    rxnav: Dict[str, Any]
    dailymed: Dict[str, Any]
    panel: Dict[str, Any]
    join: Dict[str, Any]
    log: Dict[str, Any]
    raw: Dict[str, Any]

    @property
    def config_hash(self) -> str:
        payload = json.dumps(self.raw, sort_keys=True).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


def _dict_to_paths(paths_dict: Dict[str, str]) -> PathsConfig:
    return PathsConfig(**{key: Path(value) for key, value in paths_dict.items()})


def load_config(path: str | Path) -> Config:
    path = Path(path)
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    paths = _dict_to_paths(data["paths"])
    cfg = Config(
        paths=paths,
        faers=data.get("faers", {}),
        rxnav=data.get("rxnav", {}),
        dailymed=data.get("dailymed", {}),
        panel=data.get("panel", {}),
        join=data.get("join", {}),
        log=data.get("log", {}),
        raw=data,
    )
    return cfg


def ensure_paths(cfg: Config) -> None:
    for path in (
        cfg.paths.raw_faers,
        cfg.paths.raw_dailymed,
        cfg.paths.processed_faers,
        cfg.paths.processed_labels,
        cfg.paths.processed_joined,
        cfg.paths.qc_dir,
        cfg.paths.provenance_dir,
    ):
        path.mkdir(parents=True, exist_ok=True)
