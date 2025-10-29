from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional
from urllib.parse import urlencode
from urllib.request import urlopen

from .provenance import record_provenance


HttpGet = Callable[[str], dict]


@dataclass
class DailyMedConfig:
    base_url: str
    pagesize: int = 100
    max_pages: int = 1000
    provenance_dir: Path | None = None
    config_hash: str = ""
    tool_version: str = "dev"


class DailyMedClient:
    def __init__(self, config: DailyMedConfig, http_get: Optional[HttpGet] = None) -> None:
        self.config = config
        self.http_get = http_get or self._default_http_get

    def _default_http_get(self, url: str) -> dict:
        with urlopen(url) as resp:
            data = resp.read()
        return json.loads(data.decode("utf-8"))

    def _record(self, url: str, payload: dict) -> None:
        if not self.config.provenance_dir:
            return
        hashed = hashlib.sha256(url.encode("utf-8")).hexdigest()
        path = Path(self.config.provenance_dir) / f"dailymed_{hashed}.json"
        payload_bytes = json.dumps(payload).encode("utf-8")
        meta = {
            "url": url,
            "fetched_at_utc": datetime.now(timezone.utc),
            "bytes": len(payload_bytes),
            "sha256": hashlib.sha256(payload_bytes).hexdigest(),
            "config_hash": self.config.config_hash,
            "tool_version": self.config.tool_version,
        }
        record_provenance(path, meta)

    def _request(self, path: str, params: Dict[str, str]) -> dict:
        query = urlencode(params)
        url = f"{self.config.base_url}/{path}?{query}"
        payload = self.http_get(url)
        self._record(url, payload)
        return payload

    def list_spls_for_rxcui(self, rxcui: str) -> List[dict]:
        results: List[dict] = []
        for page in range(1, self.config.max_pages + 1):
            payload = self._request(
                "spls.json",
                {
                    "rxcui": rxcui,
                    "pagesize": str(self.config.pagesize),
                    "page": str(page),
                },
            )
            items = payload.get("data") or []
            if not items:
                break
            results.extend(items)
        return results

    def list_spls_boxed_warning(self, rxcui: str, flag: bool) -> List[dict]:
        payload = self._request(
            "spls.json",
            {
                "rxcui": rxcui,
                "boxed_warning": "true" if flag else "false",
                "pagesize": str(self.config.pagesize),
            },
        )
        return payload.get("data") or []

    def history_for_setid(self, setid: str) -> List[dict]:
        payload = self._request(f"spls/{setid}/history.json", {})
        return payload.get("data") or []
