from __future__ import annotations

import json
from pathlib import Path
from typing import List

import typer

from .config import Config, ensure_paths, load_config
from .dailymed_api import DailyMedClient, DailyMedConfig
from .faers_panel import PanelConfig, build_monthly_panel
from .faers_parse import parse_files
from .labels_timeline import build_labels_table, build_state_intervals
from .qc import generate_qc_report
from .rxcui_map import RxNavClient, RxNavConfig, map_reports_to_rxcui
from .utils_io import atomic_write_bytes

app = typer.Typer(name="faerslt")


def _load_cfg(path: str) -> Config:
    cfg = load_config(path)
    ensure_paths(cfg)
    return cfg


def _write_rows(path: Path, rows: List[dict]) -> None:
    atomic_write_bytes(path, json.dumps(rows, indent=2, default=str).encode("utf-8"))


def _read_rows(path: Path) -> List[dict]:
    if not path.exists():
        raise FileNotFoundError(f"Expected file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


@app.command()
def ingest_faers(config: str = typer.Option(..., "--config", help="Path to config YAML")) -> None:
    _load_cfg(config)
    typer.echo("ingest-faers is a placeholder in this reference implementation.")


@app.command()
def parse_faers(config: str = typer.Option(..., "--config", help="Path to config YAML")) -> None:
    cfg = _load_cfg(config)
    input_files = sorted(
        list(cfg.paths.raw_faers.glob("*.ndjson")) + list(cfg.paths.raw_faers.glob("*.json"))
    )
    if not input_files:
        raise typer.Exit(code=1)
    rows = parse_files(input_files)
    output_path = cfg.paths.processed_faers / "faers_reports_clean.parquet"
    _write_rows(output_path, rows)
    typer.echo(f"Wrote cleaned FAERS reports to {output_path}")


@app.command()
def map_rxcui(config: str = typer.Option(..., "--config", help="Path to config YAML")) -> None:
    cfg = _load_cfg(config)
    input_path = cfg.paths.processed_faers / "faers_reports_clean.parquet"
    rows = _read_rows(input_path)

    cache_path = cfg.rxnav.get("cache_path")
    cache_path = Path(cache_path) if cache_path else None
    if cache_path is not None and not cache_path.is_absolute():
        cache_path = (cfg.paths.processed_faers / cache_path).resolve()
        cache_path.parent.mkdir(parents=True, exist_ok=True)

    client = RxNavClient(
        RxNavConfig(
            base_url=cfg.rxnav.get("base_url", "https://rxnav.nlm.nih.gov/REST"),
            max_rps=int(cfg.rxnav.get("max_rps", 18)),
            cache_path=cache_path,
            max_entries=int(cfg.rxnav.get("max_entries", 3)),
        )
    )
    mapped_rows, mapping_rows, coverage = map_reports_to_rxcui(rows, client)
    mapping_path = cfg.paths.processed_faers / "drug_name_to_rxcui.parquet"
    mapped_path = cfg.paths.processed_faers / "faers_reports_mapped.parquet"
    _write_rows(mapping_path, mapping_rows)
    _write_rows(mapped_path, mapped_rows)

    coverage_path = cfg.paths.qc_dir / "rxcui_mapping_coverage.json"
    coverage_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(coverage_path, json.dumps(coverage, indent=2).encode("utf-8"))
    typer.echo(f"Saved mapping table to {mapping_path}")


@app.command()
def build_faers_panel(config: str = typer.Option(..., "--config", help="Path to config YAML")) -> None:
    cfg = _load_cfg(config)
    input_path = cfg.paths.processed_faers / "faers_reports_mapped.parquet"
    rows = _read_rows(input_path)

    panel_cfg = PanelConfig(
        compute_prr=bool(cfg.panel.get("compute_prr", False)),
        top_k_reactions=int(cfg.panel.get("top_k_reactions", 200)),
        min_reports_per_month=int(cfg.panel.get("min_reports_per_month", 1)),
    )
    totals, reactions, prr = build_monthly_panel(rows, config=panel_cfg)

    totals_path = cfg.paths.processed_faers / "faers_panels_monthly.parquet"
    _write_rows(totals_path, totals)
    if reactions is not None:
        reactions_path = cfg.paths.processed_faers / "faers_reactions_monthly.parquet"
        _write_rows(reactions_path, reactions)
    if prr is not None:
        prr_path = cfg.paths.processed_faers / "faers_prr_monthly.parquet"
        _write_rows(prr_path, prr)
    typer.echo(f"Saved FAERS panel to {totals_path}")


@app.command()
def fetch_dailymed(config: str = typer.Option(..., "--config", help="Path to config YAML")) -> None:
    _load_cfg(config)
    typer.echo("fetch-dailymed is a placeholder; network calls require appropriate configuration.")


@app.command()
def build_label_timeline(config: str = typer.Option(..., "--config", help="Path to config YAML")) -> None:
    cfg = _load_cfg(config)
    panel_path = cfg.paths.processed_faers / "faers_panels_monthly.parquet"
    panel_rows = _read_rows(panel_path)
    rxcuis = sorted({row.get("rxcui") for row in panel_rows if row.get("rxcui")})

    client = DailyMedClient(
        DailyMedConfig(
            base_url=cfg.dailymed.get("base_url", "https://dailymed.nlm.nih.gov/dailymed/services/v2"),
            pagesize=int(cfg.dailymed.get("pagesize", 100)),
            max_pages=int(cfg.dailymed.get("max_pages", 1000)),
            provenance_dir=cfg.paths.provenance_dir,
            config_hash=cfg.config_hash,
            tool_version="0.1.0",
        )
    )
    labels_rows = build_labels_table(rxcuis, client)
    intervals_rows = build_state_intervals(labels_rows)

    labels_path = cfg.paths.processed_labels / "labels_by_rxcui.parquet"
    intervals_path = cfg.paths.processed_labels / "labels_state_intervals.parquet"
    _write_rows(labels_path, labels_rows)
    _write_rows(intervals_path, intervals_rows)
    typer.echo(f"Saved label timelines to {labels_path}")


@app.command()
def join(config: str = typer.Option(..., "--config", help="Path to config YAML")) -> None:
    cfg = _load_cfg(config)
    panel_path = cfg.paths.processed_faers / "faers_panels_monthly.parquet"
    intervals_path = cfg.paths.processed_labels / "labels_state_intervals.parquet"
    panel_rows = _read_rows(panel_path)
    intervals_rows = _read_rows(intervals_path)

    from .join_panels import join_panel_with_labels

    joined = join_panel_with_labels(panel_rows, intervals_rows)
    output_path = cfg.paths.processed_joined / "faers_label_monthly.parquet"
    _write_rows(output_path, joined)
    typer.echo(f"Saved joined panel to {output_path}")


@app.command()
def qc(config: str = typer.Option(..., "--config", help="Path to config YAML")) -> None:
    cfg = _load_cfg(config)
    panel_path = cfg.paths.processed_joined / "faers_label_monthly.parquet"
    labels_path = cfg.paths.processed_labels / "labels_by_rxcui.parquet"
    coverage_path = cfg.paths.qc_dir / "rxcui_mapping_coverage.json"

    panel_rows = _read_rows(panel_path)
    labels_rows = _read_rows(labels_path)
    coverage = {}
    if coverage_path.exists():
        coverage = json.loads(coverage_path.read_text(encoding="utf-8"))

    qc_path = cfg.paths.qc_dir / "qc_report.json"
    generate_qc_report(qc_path, coverage, panel_rows, labels_rows)
    typer.echo(f"Saved QC report to {qc_path}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
