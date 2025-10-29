from __future__ import annotations

from pathlib import Path

from faers_label_timeline.faers_parse import dedupe_and_clean, iter_faers_reports
from faers_label_timeline.rxcui_map import RxNavClient, RxNavConfig, map_reports_to_rxcui
from faers_label_timeline.faers_panel import PanelConfig, build_monthly_panel
from faers_label_timeline.labels_timeline import build_state_intervals
from faers_label_timeline.join_panels import join_panel_with_labels
from faers_label_timeline.qc import generate_qc_report


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "faers_sample.ndjson"


def _load_fixture_rows() -> list[dict]:
    reports = iter_faers_reports(FIXTURE_PATH)
    rows = dedupe_and_clean(reports)
    return rows


def test_dedupe_latest_version():
    rows = _load_fixture_rows()
    reports = {row["safetyreportid"] for row in rows}
    assert len(reports) == 3
    versions = {row["safetyreportid"]: row["safetyreportversion"] for row in rows if row["safetyreportid"] == "1001"}
    assert set(versions.values()) == {2}
    seriousness = [row for row in rows if row["safetyreportid"] == "1001"][0]["seriousnessdeath"]
    assert seriousness == 1


def test_report_month():
    rows = _load_fixture_rows()
    jan_row = next(row for row in rows if row["safetyreportid"] == "1001")
    assert jan_row["report_month"].isoformat() == "2020-01-01"


def test_rxnav_mapping_cache(tmp_path):
    rows = _load_fixture_rows()
    cache_path = tmp_path / "cache.sqlite"
    call_count = {"count": 0}

    def fake_http_get(url: str):
        call_count["count"] += 1
        return {
            "approximateGroup": {
                "candidate": [
                    {"rxcui": "222", "score": "95.1"},
                ]
            }
        }

    client = RxNavClient(
        RxNavConfig(base_url="https://example.com", cache_path=cache_path),
        http_get=fake_http_get,
    )
    mapped_rows, mapping_rows, coverage = map_reports_to_rxcui(rows, client)
    assert call_count["count"] == 2

    # Repeat mapping to trigger cache
    map_reports_to_rxcui(rows, client)
    assert call_count["count"] == 2
    assert coverage["mapped"] > 0


def test_panel_counts():
    rows = _load_fixture_rows()
    for row in rows:
        mapping = {"DrugA": "111", "DrugB": "222", "DrugC": "333"}
        row["rxcui"] = mapping.get(row["drug_name_raw"])
    totals, reactions, _ = build_monthly_panel(rows, PanelConfig(compute_prr=False, top_k_reactions=10))

    lookup = {(item["rxcui"], item["report_month"]): item for item in totals}
    assert lookup[("111", rows[0]["report_month"])]["n_reports"] == 1
    feb_month = next(item["report_month"] for item in totals if item["rxcui"] == "222" and item["report_month"].month == 2)
    assert lookup[("222", feb_month)]["n_reports"] == 1
    reaction_names = {item["reaction_pt_text"] for item in reactions}
    assert {"Headache", "Nausea", "Rash"}.issubset(reaction_names)


def test_labels_interval_join():
    base_month = _load_fixture_rows()[0]["report_month"]
    panel = [
        {
            "rxcui": "222",
            "report_month": rows_month,
            "n_reports": 1,
            "n_serious": 0,
            "n_death": 0,
            "n_hospitalization": 0,
        }
        for rows_month in [
            base_month.replace(month=2, day=1),
            base_month.replace(month=4, day=1),
        ]
    ]
    labels_rows = [
        {
            "rxcui": "222",
            "setid": "set1",
            "spl_version": 1,
            "published_date": base_month.replace(month=1, day=1),
            "title": "A",
            "bw_present": 0,
        },
        {
            "rxcui": "222",
            "setid": "set2",
            "spl_version": 2,
            "published_date": base_month.replace(month=3, day=1),
            "title": "B",
            "bw_present": 1,
        },
    ]
    intervals = build_state_intervals(labels_rows)
    joined = join_panel_with_labels(panel, intervals)
    feb = next(row for row in joined if row["report_month"].month == 2)
    april = next(row for row in joined if row["report_month"].month == 4)
    assert feb["bw_present_this_month"] == 0
    assert april["bw_present_this_month"] == 1


def test_qc_outputs_exist(tmp_path):
    base_rows = _load_fixture_rows()
    base_month = base_rows[0]["report_month"]
    panel_rows = [
        {
            "rxcui": "111",
            "report_month": base_month,
            "n_reports": 2,
            "n_serious": 1,
            "n_death": 0,
            "n_hospitalization": 0,
        }
    ]
    labels_rows = [
        {
            "rxcui": "111",
            "setid": "set1",
            "spl_version": 1,
            "published_date": base_month,
            "title": "label",
            "bw_present": 1,
        }
    ]
    output_path = tmp_path / "qc.json"
    report = generate_qc_report(output_path, {"mapped": 1.0}, panel_rows, labels_rows)
    assert output_path.exists()
    assert set(report) == {"mapping_coverage", "faers_counts", "label_checks"}
