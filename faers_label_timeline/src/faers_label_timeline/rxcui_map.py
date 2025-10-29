from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import urlencode
from urllib.request import urlopen

LookupFunc = Callable[[str], dict]


@dataclass
class RxNavConfig:
    base_url: str
    max_rps: int = 18
    cache_path: Path | None = None
    max_entries: int = 3


class RxNavClient:
    def __init__(self, config: RxNavConfig, http_get: Optional[LookupFunc] = None) -> None:
        self.config = config
        self.http_get = http_get or self._default_http_get
        self._last_call = 0.0
        if self.config.cache_path:
            self._conn = sqlite3.connect(self.config.cache_path)
            self._init_cache()
        else:
            self._conn = None

    def _init_cache(self) -> None:
        if self._conn is None:
            return
        cur = self._conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS rxnav_cache (
                drug_name TEXT PRIMARY KEY,
                response TEXT,
                fetched_at REAL
            )
            """
        )
        self._conn.commit()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()

    def _default_http_get(self, url: str) -> dict:
        with urlopen(url) as resp:
            data = resp.read()
        return json.loads(data.decode("utf-8"))

    def _rate_limit(self) -> None:
        if not self.config.max_rps:
            return
        min_interval = 1.0 / self.config.max_rps
        now = time.monotonic()
        elapsed = now - self._last_call
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        self._last_call = time.monotonic()

    def _cache_get(self, drug_name: str) -> Optional[dict]:
        if self._conn is None:
            return None
        cur = self._conn.cursor()
        cur.execute("SELECT response FROM rxnav_cache WHERE drug_name = ?", (drug_name,))
        row = cur.fetchone()
        if row is None:
            return None
        return json.loads(row[0])

    def _cache_set(self, drug_name: str, response: dict) -> None:
        if self._conn is None:
            return
        cur = self._conn.cursor()
        cur.execute(
            "REPLACE INTO rxnav_cache (drug_name, response, fetched_at) VALUES (?, ?, ?)",
            (drug_name, json.dumps(response), time.time()),
        )
        self._conn.commit()

    def approximate_term(self, drug_name: str) -> dict:
        drug_name = drug_name.strip().lower()
        cached = self._cache_get(drug_name)
        if cached is not None:
            return cached
        params = urlencode({"term": drug_name, "maxEntries": str(self.config.max_entries)})
        url = f"{self.config.base_url}/approximateTerm.json?{params}"
        self._rate_limit()
        response = self.http_get(url)
        self._cache_set(drug_name, response)
        return response


def _pick_best_candidate(response: dict) -> Tuple[str | None, float | None]:
    if not response:
        return None, None
    approx = response.get("approximateGroup") or {}
    candidates = approx.get("candidate") or []
    if not isinstance(candidates, list) or not candidates:
        return None, None
    best = candidates[0]
    rxcui = best.get("rxcui")
    score = best.get("score")
    try:
        score_val = float(score) if score is not None else None
    except (TypeError, ValueError):
        score_val = None
    return (str(rxcui) if rxcui is not None else None, score_val)


def build_mapping_table(rows: List[dict], client: RxNavClient, timestamp: Optional[datetime] = None) -> List[dict]:
    timestamp = timestamp or datetime.now(timezone.utc)
    timestamp_iso = timestamp.astimezone(timezone.utc).isoformat()
    mapping_rows: List[dict] = []

    openfda_map: Dict[str, str] = {}
    for row in rows:
        name = row.get("drug_name_raw")
        rxcui = row.get("openfda_rxcui")
        if name and rxcui and name not in openfda_map:
            openfda_map[name] = str(rxcui)
            mapping_rows.append(
                {
                    "drug_name_raw": name,
                    "rxcui": str(rxcui),
                    "method": "openfda",
                    "score": None,
                    "mapped_at_utc": timestamp_iso,
                }
            )

    seen_names = set(openfda_map)
    unique_names = sorted({row.get("drug_name_raw") for row in rows if row.get("drug_name_raw")})
    for name in unique_names:
        if name in seen_names:
            continue
        response = client.approximate_term(name)
        rxcui, score = _pick_best_candidate(response)
        method = "rxnav" if rxcui else "unmapped"
        mapping_rows.append(
            {
                "drug_name_raw": name,
                "rxcui": rxcui,
                "method": method,
                "score": score,
                "mapped_at_utc": timestamp_iso,
            }
        )
        seen_names.add(name)

    return mapping_rows


def apply_mapping(rows: List[dict], mapping_rows: List[dict]) -> List[dict]:
    name_to_rxcui: Dict[str, Optional[str]] = {}
    for entry in mapping_rows:
        name = entry.get("drug_name_raw")
        if name not in name_to_rxcui and entry.get("rxcui"):
            name_to_rxcui[name] = entry["rxcui"]
        elif name not in name_to_rxcui:
            name_to_rxcui[name] = entry.get("rxcui")

    mapped_rows: List[dict] = []
    for row in rows:
        new_row = dict(row)
        if row.get("openfda_rxcui"):
            new_row["rxcui"] = str(row["openfda_rxcui"])
        else:
            new_row["rxcui"] = name_to_rxcui.get(row.get("drug_name_raw"))
        mapped_rows.append(new_row)
    return mapped_rows


def compute_coverage(rows: List[dict], mapping_rows: List[dict]) -> Dict[str, float]:
    unique_names = {row.get("drug_name_raw") for row in rows if row.get("drug_name_raw")}
    total = len(unique_names)
    if total == 0:
        return {"mapped": 0.0, "openfda": 0.0, "rxnav": 0.0}

    openfda = {entry["drug_name_raw"] for entry in mapping_rows if entry.get("method") == "openfda"}
    rxnav = {entry["drug_name_raw"] for entry in mapping_rows if entry.get("method") == "rxnav"}
    mapped = {entry["drug_name_raw"] for entry in mapping_rows if entry.get("rxcui")}

    return {
        "mapped": len(mapped) / total,
        "openfda": len(openfda) / total,
        "rxnav": len(rxnav) / total,
    }


def map_reports_to_rxcui(rows: List[dict], client: RxNavClient, timestamp: Optional[datetime] = None) -> Tuple[List[dict], List[dict], Dict[str, float]]:
    mapping_rows = build_mapping_table(rows, client, timestamp=timestamp)
    mapped_rows = apply_mapping(rows, mapping_rows)
    coverage = compute_coverage(rows, mapping_rows)
    return mapped_rows, mapping_rows, coverage
