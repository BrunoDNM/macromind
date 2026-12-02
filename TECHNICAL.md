# Forecasting methods and reproduction

E1 uses the Banco Central do Brasil/SGS monthly IPCA series (433), with source coverage from January 2000 to September 2026 in the original snapshot. Its target is the monthly inflation rate at the target month. Forecast horizons are one, three and six months from each origin. Five predictors (last observation, seasonal naïve, SARIMA, Ridge and histogram gradient boosting) are evaluated at 96 rolling origins over expanding, 60-month and 120-month training windows. The main error measures are MAE and RMSE in percentage points. [Methodology](METHODOLOGY.md) · [Official data catalog](DATA_SOURCES.md) · [Experiment definitions](EXPERIMENTS.md)

The HGB versus SARIMA comparison with the only entirely negative paired 95% MAE interval was the 120-month, one-month-ahead setting (−0.0307 pp, interval [−0.0570, −0.0032]). Its Holm-adjusted Diebold–Mariano p-value for squared losses was 0.1593. These statistics summarize different loss functions. Errors varied by period and regime. The conclusions are retrospective and describe the assumed one-month availability lag with latest-vintage observations. The `strict` path requires verified historical vintages. External indicators in the collector did not enter E1. [Detailed report](RESULTS.md) · [Engineering validation](VALIDATION.md)

## Acquire and reproduce

Start with the README's Python 3.12 environment. Set up a disposable MySQL database or configure the bundled Compose service. Fill the three credential fields in your local `.env`. The app uses `DATABASE_URL`. Percent-encode reserved characters in the URL password. The bundled MySQL service binds to localhost. The application and Alembic read exported variables, so explicitly load the configuration.

```sh
cp .env.example .env
# Fill MYSQL_PASSWORD, MYSQL_ROOT_PASSWORD and DATABASE_URL.
set -a
. ./.env
set +a
docker compose --env-file .env up -d --wait
alembic upgrade head

python -m src.cli catalog
python -m src.cli collect ipca --start 2000-01-01 --end 2026-11-05
python -m src.cli ingest "$MANIFEST_PATH"
```

Set `MANIFEST_PATH` to the manifest printed by collection before running the ingest command. Set `IPCA_SNAPSHOT_ID` to the snapshot ID printed by ingestion. The checked acquisition command sources the official BCB series. A later pull can differ from the original snapshot. See [data sources](DATA_SOURCES.md) for the optional Selic, FX, IBC-Br, Focus and Brent collectors and provider links.

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1 \
python -m src.cli run --snapshot-id "$IPCA_SNAPSHOT_ID" \
  --origins 96 --windows expanding 60 120 --horizons 1 3 6 \
  --information-mode experimental_latest_vintage
python -m src.cli verify "$REPORT_DIRECTORY"
python -m pytest -q
```

For verification, set `REPORT_DIRECTORY` to the run output directory printed by the CLI.

The archived E1 [manifest](reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350/manifest.json), [metrics](reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350/metrics.csv), [paired comparisons](reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350/comparisons.csv) and [heterogeneity](reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350/heterogeneity.csv) can be inspected offline. Source snapshots and outputs that repeat the full observed series are excluded pending source-specific redistribution review. The public dashboard checks hashes of its aggregate CSVs. Local complete runs still support per-origin plots and independent metric recomputation. `TEST_MYSQL_URL` enables optional database integration tests against a disposable empty schema.

Launch the local API with `uvicorn src.api:app --host 127.0.0.1` using the configured database. The server exposes generated API docs at `/docs`. The [legacy MVP notes](docs/README_MVP_original.md) and [migration record](MIGRATION_REPORT.md) are historical. The project code is available under the [MIT License](LICENSE).
