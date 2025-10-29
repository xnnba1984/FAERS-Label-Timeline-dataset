from __future__ import annotations

from datetime import date
from typing import Dict, Iterable, List

from .dailymed_api import DailyMedClient


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def build_labels_table(rxcuis: Iterable[str], client: DailyMedClient) -> List[dict]:
    rows: List[dict] = []
    for rxcui in rxcuis:
        spls = client.list_spls_for_rxcui(rxcui)
        bw_true = client.list_spls_boxed_warning(rxcui, True)
        bw_false = client.list_spls_boxed_warning(rxcui, False)

        bw_lookup: Dict[tuple, int] = {}
        for item in bw_true:
            key = (item.get("setid"), item.get("published_date"))
            bw_lookup[key] = 1
        for item in bw_false:
            key = (item.get("setid"), item.get("published_date"))
            bw_lookup.setdefault(key, 0)

        for item in spls:
            setid = item.get("setid")
            published = _parse_date(item.get("published_date"))
            if setid is None or published is None:
                continue
            bw_value = bw_lookup.get((setid, item.get("published_date")), 0)
            rows.append(
                {
                    "rxcui": str(rxcui),
                    "setid": str(setid),
                    "spl_version": int(item.get("spl_version", 0)),
                    "published_date": published,
                    "title": item.get("title", ""),
                    "bw_present": int(bw_value),
                }
            )
    return rows


def build_state_intervals(labels_rows: List[dict]) -> List[dict]:
    if not labels_rows:
        return []
    intervals: List[dict] = []
    labels_by_rxcui: Dict[str, List[dict]] = {}
    for row in labels_rows:
        labels_by_rxcui.setdefault(row["rxcui"], []).append(row)

    for rxcui, rows in labels_by_rxcui.items():
        sorted_rows = sorted(rows, key=lambda r: r["published_date"])
        for idx, row in enumerate(sorted_rows):
            next_date = sorted_rows[idx + 1]["published_date"] if idx + 1 < len(sorted_rows) else None
            intervals.append(
                {
                    "rxcui": rxcui,
                    "interval_start": row["published_date"],
                    "interval_end": next_date,
                    "bw_present": row["bw_present"],
                    "label_setid": row["setid"],
                    "label_published_date": row["published_date"],
                }
            )
    return intervals
