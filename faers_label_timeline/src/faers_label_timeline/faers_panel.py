from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .faers_parse import SERIOUSNESS_FIELDS


@dataclass
class PanelConfig:
    compute_prr: bool = False
    top_k_reactions: int = 200
    min_reports_per_month: int = 1


def _aggregate_report_level(rows: List[dict]) -> List[dict]:
    grouped: Dict[Tuple[str, object, str], Dict[str, int]] = {}
    for row in rows:
        rxcui = row.get("rxcui")
        report_month = row.get("report_month")
        safetyreportid = row.get("safetyreportid")
        if not rxcui or report_month is None or safetyreportid is None:
            continue
        key = (rxcui, report_month, safetyreportid)
        entry = grouped.setdefault(
            key,
            {
                "rxcui": rxcui,
                "report_month": report_month,
                "safetyreportid": safetyreportid,
            },
        )
        for field in SERIOUSNESS_FIELDS:
            value = row.get(field, 0)
            value_int = 1 if str(value) in {"1", "True", "true"} or value == 1 else 0
            existing = entry.get(field, 0)
            entry[field] = max(existing, value_int)
    report_rows = []
    for entry in grouped.values():
        entry = dict(entry)
        entry["is_serious"] = max(entry.get(field, 0) for field in SERIOUSNESS_FIELDS)
        report_rows.append(entry)
    return report_rows


def build_monthly_panel(rows: List[dict], config: PanelConfig | None = None) -> Tuple[List[dict], Optional[List[dict]], Optional[List[dict]]]:
    config = config or PanelConfig()
    if not rows:
        return [], None, None

    report_level = _aggregate_report_level(rows)

    totals_map: Dict[Tuple[str, object], Dict[str, int]] = {}
    for entry in report_level:
        key = (entry["rxcui"], entry["report_month"])
        agg = totals_map.setdefault(
            key,
            {
                "rxcui": entry["rxcui"],
                "report_month": entry["report_month"],
                "n_reports": 0,
                "n_serious": 0,
                "n_death": 0,
                "n_hospitalization": 0,
            },
        )
        agg["n_reports"] += 1
        agg["n_serious"] += int(entry.get("is_serious", 0))
        agg["n_death"] += int(entry.get("seriousnessdeath", 0))
        agg["n_hospitalization"] += int(entry.get("seriousnesshospitalization", 0))

    totals = [value for value in totals_map.values() if value["n_reports"] >= config.min_reports_per_month]

    reaction_counts_map: Dict[Tuple[str, str, object], set] = {}
    for row in rows:
        rxcui = row.get("rxcui")
        reaction = row.get("reaction_pt_text")
        report_month = row.get("report_month")
        report_id = row.get("safetyreportid")
        if not rxcui or not reaction or report_month is None or report_id is None:
            continue
        key = (rxcui, reaction, report_month)
        reaction_counts_map.setdefault(key, set()).add(report_id)

    reaction_counts: List[dict] = []
    for (rxcui, reaction, month), report_ids in reaction_counts_map.items():
        reaction_counts.append(
            {
                "rxcui": rxcui,
                "reaction_pt_text": reaction,
                "report_month": month,
                "n_reports": len(report_ids),
            }
        )

    # Filter to top-K reactions overall
    reaction_totals: Dict[str, int] = {}
    for item in reaction_counts:
        reaction_totals[item["reaction_pt_text"]] = reaction_totals.get(item["reaction_pt_text"], 0) + item["n_reports"]
    top_reactions = {reaction for reaction, _ in sorted(reaction_totals.items(), key=lambda x: x[1], reverse=True)[: config.top_k_reactions]}
    reaction_counts = [item for item in reaction_counts if item["reaction_pt_text"] in top_reactions]

    disproportionality = None
    if config.compute_prr and reaction_counts:
        disproportionality = _compute_prr(reaction_counts, totals)

    return totals, reaction_counts, disproportionality


def _compute_prr(reaction_counts: List[dict], totals: List[dict]) -> List[dict]:
    epsilon = 0.5
    totals_lookup = {(item["rxcui"], item["report_month"]): item["n_reports"] for item in totals}
    monthly_totals: Dict[object, int] = {}
    for item in totals:
        month = item["report_month"]
        monthly_totals[month] = monthly_totals.get(month, 0) + item["n_reports"]

    event_totals: Dict[Tuple[object, str], int] = {}
    for item in reaction_counts:
        key = (item["report_month"], item["reaction_pt_text"])
        event_totals[key] = event_totals.get(key, 0) + item["n_reports"]

    prr_values: List[dict] = []
    for item in reaction_counts:
        A = item["n_reports"]
        total_for_drug = totals_lookup.get((item["rxcui"], item["report_month"]), 0)
        B = total_for_drug - A
        C = event_totals.get((item["report_month"], item["reaction_pt_text"]), 0) - A
        D = monthly_totals.get(item["report_month"], 0) - A - B - C

        A_ = A + epsilon
        B_ = B + epsilon
        C_ = C + epsilon
        D_ = D + epsilon

        prr = (A_ / (A_ + B_)) / (C_ / (C_ + D_))
        ror = (A_ / B_) / (C_ / D_)

        prr_values.append(
            {
                "rxcui": item["rxcui"],
                "reaction_pt_text": item["reaction_pt_text"],
                "report_month": item["report_month"],
                "prr": prr,
                "ror": ror,
            }
        )

    return prr_values
