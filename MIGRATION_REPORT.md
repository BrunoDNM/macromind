# Rust → OCaml migration report — 2026-11-07

## Outcome and scope

The audit found **no first-party Rust component**. No language migration was
needed. Python econometrics, ML, transformations, backtests, API, Streamlit,
MySQL/SQLite persistence and migrations remain unchanged. No OCaml dependency or
communication boundary was introduced. Native code inside third-party Python
wheels was not replaced.

Added `MIGRATION_PLAN.md`, this report, an audit inventory, original-file hashes,
verification evidence and `scripts/verify_migration.py`; updated the README with
the audit outcome. There were no application, model, requirement, schema or CI
changes. Consequently there are no removed Rust components, new OCaml interfaces,
cross-language differential tests or Rust/OCaml performance claims.

## Executed verification

- Baseline: **54 passed, 2 skipped**, from 56 existing tests. The two MySQL
  integration cases were initially skipped because no test database was set.
- Final: **56 passed**, including MySQL/SQLAlchemy persistence, API round trips,
  artifact validation, models, leakage/alignment and dashboard tests. Used an
  independently initialized, disposable MySQL 26.10.0 instance on a Unix socket,
  with networking disabled. It did not use the application's research database.
- `scripts/verify_migration.py`: **62 original code/data/artifact files verified
  byte-for-byte unchanged**, including original Python modules/tests, SQL
  migrations, historical data/snapshots and tabular research outputs.
- Existing offline CLI verification checked the delivered experiment
  `efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350`:
  **4,320 forecasts, 45 metric rows, maximum metric difference 0.0; artifact
  hashes verified**. It did not retrain or overwrite the historical experiment.

Evidence is in `reports/migration/`: `baseline-tests.txt`, `post-mysql-tests.txt`,
`integrity.json`, `offline-report-verification.txt`, `audit-inventory.txt` and
`original-sha256.json`.

## Equivalence, performance and limitations

Application and numerical behavior is preserved by unchanged source/data and the
executed regression/integration checks. All existing numerical tolerances,
seeds, forecasting targets, information policies and evaluation methodology
remain authoritative. No computational replacement exists to benchmark; elapsed
test times are not an application performance comparison.

This audit does not claim a new real-time forecasting validation, reconstruct
missing historical vintages, or rerun the full expensive model-fitting study.
Existing scientific limitations still apply. Validation ran on macOS arm64 with
CPython 3.12.14; existing Linux/MySQL CI was retained, not remotely executed.
The initial sandboxed MySQL initialization crashed; the same disposable setup
initialized successfully outside that sandbox, allowing all database tests to
run. No unresolved migration defect was observed in this Python-only project.

Recheck from the project root:

```sh
.venv/bin/python scripts/verify_migration.py
.venv/bin/python -m pytest
# Set TEST_MYSQL_URL to a dedicated disposable database for both MySQL cases.
```
