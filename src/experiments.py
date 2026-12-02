"""One execution path shared by CLI, API and dashboard."""

from __future__ import annotations

import hashlib
import json
import platform
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import distributions
from pathlib import Path

import pandas as pd

from src.inference import heterogeneity, paired_comparisons, summarize
from src.research import ResearchConfig, experiment_fingerprint, rolling_origin

ROOT = Path(__file__).resolve().parent.parent


def source_hash():
    digest = hashlib.sha256()
    files = sorted((ROOT / "src").glob("*.py")) + sorted(
        (ROOT / "migrations").rglob("*.py")
    )
    for path in files:
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def execute_experiment(
    store, snapshot_id: str, config: ResearchConfig, output_dir=None
):
    frame, snapshot_manifest = store.snapshot(snapshot_id)
    if snapshot_manifest["key"] != "ipca":
        raise ValueError("Target snapshot must be monthly IPCA")
    if set(frame.data_kind) != {config.data_kind}:
        raise ValueError("data_kind must match snapshot")
    truth = pd.Series(
        frame.value.to_numpy(dtype=float),
        index=pd.DatetimeIndex(frame.reference_month),
        name="ipca",
    )
    code_hash = source_hash()
    versions = {d.metadata["Name"]: d.version for d in distributions()}
    numerical_environment = {
        name: versions[name]
        for name in (
            "numpy",
            "pandas",
            "scikit-learn",
            "statsmodels",
            "scipy",
            "threadpoolctl",
        )
    }
    numerical_environment["python"] = platform.python_version()
    environment_hash = hashlib.sha256(
        json.dumps(numerical_environment, sort_keys=True).encode()
    ).hexdigest()
    experiment_id, dataset_hash = experiment_fingerprint(
        truth, config, code_hash, snapshot_id, environment_hash
    )
    vintages = (
        store.vintage_panel("ipca") if config.information_mode == "strict" else None
    )
    # Include the entire vintage ledger in strict run identity.
    vintage_hash = None
    if vintages is not None:
        from src.indicators import validate_vintages

        canonical = (
            validate_vintages(vintages)
            .drop(columns=["snapshot_id"], errors="ignore")
            .to_csv(index=False)
            .encode()
        )
        vintage_hash = hashlib.sha256(canonical).hexdigest()
        experiment_id = hashlib.sha256(
            f"{experiment_id}|{vintage_hash}".encode()
        ).hexdigest()
    predictions = rolling_origin(truth, config, vintages=vintages)
    tables = {
        "metrics": summarize(predictions, seed=config.seed),
        "comparisons": paired_comparisons(predictions, seed=config.seed),
        "heterogeneity": heterogeneity(predictions),
    }
    manifest = {
        "experiment_id": experiment_id,
        "snapshot_id": snapshot_id,
        "snapshot_manifest": snapshot_manifest,
        "dataset_sha256": dataset_hash,
        "code_sha256": code_hash,
        "vintages_sha256": vintage_hash,
        "config": asdict(config),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "versions": versions,
        "environment_sha256": environment_hash,
        "generated_at": datetime.now(UTC).isoformat(),
        "target": "Monthly IPCA percent at calendar origin + h; NOT cumulative inflation",
        "limitations": [
            "Historical latest-vintage experiments do not establish real-time forecast accuracy.",
            "Conditional Gaussian SARIMA intervals exclude parameter/model uncertainty.",
            "Bootstrap and DM are exploratory; short/regime-specific samples are fragile.",
            "External indicators not used in this univariate controlled comparison.",
        ],
    }
    store.save_experiment(manifest, predictions, tables)
    if output_dir is not None:
        from src.reporting import write_report

        write_report(Path(output_dir) / experiment_id, manifest, predictions, tables)
    return manifest, predictions, tables
