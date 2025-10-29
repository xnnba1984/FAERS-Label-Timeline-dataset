from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Iterator, List, Sequence

SERIOUSNESS_FIELDS = [
    "seriousnessdeath",
    "seriousnesshospitalization",
    "seriousnessdisabling",
    "seriousnesslifethreatening",
    "seriousnesscongenitalanomali",
    "seriousnessother",
]


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    value_str = str(value)
    try:
        if len(value_str) == 8 and value_str.isdigit():
            return datetime.strptime(value_str, "%Y%m%d").date()
        return datetime.fromisoformat(value_str[:10]).date()
    except ValueError:
        return None


def _report_month(receipt: date | None) -> date | None:
    if receipt is None:
        return None
    return date(receipt.year, receipt.month, 1)


def iter_faers_reports(json_path: str | Path) -> Iterator[dict]:
    path = Path(json_path)
    with path.open("r", encoding="utf-8") as fh:
        first_char = fh.read(1)
        if not first_char:
            return
        fh.seek(0)
        if first_char == "[":
            data = json.load(fh)
            for obj in data:
                if obj:
                    yield obj
        else:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                yield json.loads(line)


def dedupe_and_clean(reports: Iterable[dict]) -> List[dict]:
    latest_by_id: dict[str, dict] = {}
    for report in reports:
        safetyreportid = str(report.get("safetyreportid")) if report.get("safetyreportid") is not None else None
        if not safetyreportid:
            continue
        version_raw = report.get("safetyreportversion", 0)
        try:
            version = int(version_raw)
        except (TypeError, ValueError):
            version = 0
        existing = latest_by_id.get(safetyreportid)
        if existing is None or int(existing.get("safetyreportversion", 0)) <= version:
            latest_by_id[safetyreportid] = report

    rows: List[dict] = []
    for report in latest_by_id.values():
        receipt = _parse_date(report.get("receiptdate"))
        report_month = _report_month(receipt)
        if receipt is None or report_month is None:
            continue

        patient = report.get("patient") or {}
        drugs = patient.get("drug") or []
        reactions = patient.get("reaction") or []
        if not drugs or not reactions:
            continue

        seriousness = {field: int(str(report.get(field, 0)) in {"1", "True", "true"} or report.get(field) == 1) for field in SERIOUSNESS_FIELDS}

        for drug in drugs:
            drug_name = (drug or {}).get("medicinalproduct")
            if not drug_name:
                continue
            openfda = (drug or {}).get("openfda") or {}
            rxcui = None
            if isinstance(openfda, dict):
                rxcui_values = openfda.get("rxcui")
                if isinstance(rxcui_values, (list, tuple)) and rxcui_values:
                    rxcui = str(rxcui_values[0])
                elif isinstance(rxcui_values, str):
                    rxcui = rxcui_values

            for reaction in reactions:
                pt = (reaction or {}).get("reactionmeddrapt")
                if not pt:
                    continue
                row = {
                    "safetyreportid": str(report.get("safetyreportid")),
                    "safetyreportversion": int(report.get("safetyreportversion", 0) or 0),
                    "receiptdate": receipt,
                    "report_month": report_month,
                    "drug_name_raw": drug_name,
                    "openfda_rxcui": rxcui,
                    "reaction_pt_text": pt,
                }
                row.update(seriousness)
                rows.append(row)

    return rows


def parse_files(json_paths: Sequence[str | Path]) -> List[dict]:
    rows: List[dict] = []
    for path in json_paths:
        frame_rows = dedupe_and_clean(iter_faers_reports(path))
        rows.extend(frame_rows)
    return rows
