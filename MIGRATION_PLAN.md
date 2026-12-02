# Rust → OCaml audit and migration plan

Audit completed 2026-11-07 before application changes. This folder has no Git
metadata. `reports/migration/audit-inventory.txt` inventories application,
configuration, tests, historical snapshots and research artifacts; generated
virtual environments and caches are excluded. Original source/data hashes are
in `reports/migration/original-sha256.json`.

## Existing components and contracts

There are **no first-party Rust sources, Cargo manifests, native executables,
PyO3/maturin bindings or Rust build dependencies**. Python dependencies may ship
native code; their implementation languages are outside this migration's scope.
`src/features.py`, `data.py` and `indicators.py` validate monthly observations and
manage official-source snapshots. `models.py`, `research_models.py`, `research.py`
and `backtesting.py` own sklearn/statsmodels forecasts, temporal selection and
rolling-origin evaluation. These numerical/model workloads are critical Python
components, not Rust replacements.

`src/store.py` and Alembic revisions preserve MySQL/SQLAlchemy tables for
snapshots, observations, experiments, forecasts and metrics. `database.py`
preserves the legacy SQLite cache. `src/api.py` exposes FastAPI/OpenAPI;
`src/cli.py` and Streamlit `app.py` share the research runner. CSV/raw/JSON snapshot
manifests, SHA-256 identities, forecasts and PNG reports are integration contracts.
No PHP or Java source or direct language binding exists.

## Replacement decision and compatibility risks

No OCaml component is proposed: introducing one would replace functioning Python
or add an unnecessary IPC boundary. Preserve all model code, dependencies,
random seeds, vintages, tolerances, schemas, datasets and artifacts unchanged.
Only migration documentation/evidence and a repeatable verification command are
needed. No Rust dependency can legitimately be removed from this project.

## Baseline, equivalence and performance

The existing 56-case suite ran before changes: **54 passed, 2 MySQL cases skipped**
(no isolated test database configured). It covers numerical metrics, models,
leakage, alignment, snapshots, SQLite persistence, API and dashboard integration.
Log: `reports/migration/baseline-tests.txt`. Re-run the same suite and verify
original source/data hashes after documentation updates. Existing numerical
tolerances remain authoritative. No Rust/OCaml differential or comparative
benchmark is applicable; do not invent one. Verify the delivered historical
forecast report offline with the existing CLI. CI already provisions MySQL;
Compose/deployment, Python requirements and installation stay unchanged.
