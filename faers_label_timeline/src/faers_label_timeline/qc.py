from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

from .utils_io import atomic_write_bytes, ensure_dir


def generate_qc_report(
    output_path: str | Path,
    mapping_coverage: Dict[str, float],
    panel_rows: List[dict],
    labels_rows: List[dict],
) -> Dict[str, object]:
    ensure_dir(Path(output_path).parent)

    total_reports = sum(int(row.get("n_reports", 0)) for row in panel_rows)
    total_serious = sum(int(row.get("n_serious", 0)) for row in panel_rows)
    pct_serious = (total_serious / total_reports) if total_reports else 0.0

    label_rxcui = len({row.get("rxcui") for row in labels_rows if row.get("rxcui")})

    report = {
        "mapping_coverage": mapping_coverage,
        "faers_counts": {
            "total_reports": total_reports,
            "total_serious": total_serious,
            "pct_serious": pct_serious,
        },
        "label_checks": {
            "rxcui_with_labels": label_rxcui,
            "total_label_rows": len(labels_rows),
        },
    }
    atomic_write_bytes(output_path, json.dumps(report, indent=2, default=str).encode("utf-8"))
    return report
