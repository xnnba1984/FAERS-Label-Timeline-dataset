# FAERS Label Timeline Dataset

This repository contains a reference implementation for building an analysis-ready panel that aligns monthly FAERS adverse-event (AE) signals by drug (standardized to RxCUI) with the drug’s label history and boxed warning status from DailyMed. The project includes:

- Streaming parse and normalization utilities for FAERS drug/event JSON data
- Drug name to RxCUI mapping with persistent caching and coverage reporting
- Monthly safety signal panels with optional disproportionality metrics computed from tabular aggregates
- DailyMed label timeline ingestion with boxed warning tagging
- Join logic that aligns FAERS panels with contemporaneous label state
- Quality-control summaries and a Typer-based CLI for orchestrating the workflow

The code is organized under `faers_label_timeline/` with reusable modules in `src/faers_label_timeline` and automated tests in `tests/`.

## Quick start

1. Create and activate a Python 3.11 environment.
2. Install the project in editable mode (no external dependencies beyond the standard library and Typer/YAML tooling):

   ```bash
   pip install -e faers_label_timeline
   ```

3. Run the test suite:

   ```bash
   cd faers_label_timeline
   pytest
   ```

4. Execute CLI commands (after populating raw data directories):

   ```bash
   faerslt parse-faers --config configs/default.yaml
   faerslt map-rxcui --config configs/default.yaml
   faerslt build-faers-panel --config configs/default.yaml
   faerslt build-label-timeline --config configs/default.yaml
   faerslt join --config configs/default.yaml
   faerslt qc --config configs/default.yaml
   ```

## Data & compliance

- FAERS bulk data are sourced from the FDA openFDA API (CC0/public domain).
- DailyMed SPL metadata are sourced from the National Library of Medicine DailyMed API.
- RxNorm identifiers are obtained via the NLM RxNav REST service; respect the documented rate limits (<20 requests per second).
- The repository does **not** include MedDRA controlled terminology. Reaction names are kept as plain text only.
- No protected health information (PHI) is handled.
- Provenance JSON files are written for every external fetch and include URLs, timestamps, file sizes, and checksums.

## Project structure

```
faers_label_timeline/
  configs/
  data/
  provenance/
  src/faers_label_timeline/
  tests/
```

Key outputs are written to:

- `data/processed/faers_monthly/faers_panels_monthly.parquet`
- `data/processed/labels_timeline/labels_by_rxcui.parquet`
- `data/processed/joined/faers_label_monthly.parquet`

QC metrics are stored under `data/processed/qc/` with detailed provenance in `provenance/`.

## License

This project is released under the MIT License. See [LICENSE](LICENSE) for details.
