from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional


def _find_interval(intervals: List[dict], month: date) -> Optional[dict]:
    for interval in intervals:
        start = interval.get("interval_start")
        end = interval.get("interval_end")
        if start is None:
            continue
        if start <= month and (end is None or month < end):
            return interval
    return None


def join_panel_with_labels(panel_rows: List[dict], interval_rows: List[dict]) -> List[dict]:
    if not panel_rows:
        return []
    intervals_by_rxcui: Dict[str, List[dict]] = {}
    for interval in interval_rows:
        intervals_by_rxcui.setdefault(interval.get("rxcui"), []).append(interval)
    for interval_list in intervals_by_rxcui.values():
        interval_list.sort(key=lambda i: i.get("interval_start"))

    joined_rows: List[dict] = []
    for row in panel_rows:
        month = row.get("report_month")
        rxcui = row.get("rxcui")
        interval = _find_interval(intervals_by_rxcui.get(rxcui, []), month) if month else None
        new_row = dict(row)
        if interval:
            new_row["bw_present_this_month"] = int(interval.get("bw_present", 0))
            new_row["label_setid_active"] = interval.get("label_setid")
            new_row["label_published_date_active"] = interval.get("label_published_date")
        else:
            new_row["bw_present_this_month"] = 0
            new_row["label_setid_active"] = None
            new_row["label_published_date_active"] = None
        joined_rows.append(new_row)
    return joined_rows
