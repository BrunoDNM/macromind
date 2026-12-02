"""Independent recomputation of exported metrics, with snapshot/artifact hashes."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.inference import GROUPS
from src.research import validate_panel


def verify_report(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text())
    for name, expected in manifest["artifact_sha256"].items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Artifact checksum mismatch: {name}")
    predictions = pd.read_csv(
        directory / "predictions.csv", float_precision="round_trip"
    )
    for column in ("date", "train_start", "train_end"):
        predictions[column] = pd.to_datetime(predictions[column])
    predictions["origin"] = pd.to_datetime(predictions.origin, utc=True)
    validate_panel(predictions, manifest["config"]["models"])
    metrics = pd.read_csv(directory / "metrics.csv", float_precision="round_trip")
    maximum_error = 0.0
    for row in metrics.to_dict(orient="records"):
        mask = np.ones(len(predictions), dtype=bool)
        for key in GROUPS + ["model"]:
            mask &= predictions[key].eq(row[key]).to_numpy()
        subset = predictions.loc[mask]
        error = subset.forecast.to_numpy() - subset.actual.to_numpy()
        if len(error) != row["n"]:
            raise ValueError("Metric sample size mismatch")
        calculated = [np.abs(error).mean(), np.sqrt((error**2).mean())]
        difference = np.max(np.abs(np.asarray(calculated) - [row["mae"], row["rmse"]]))
        maximum_error = max(maximum_error, float(difference))
        if difference > 1e-12:
            raise ValueError("Recomputed MAE/RMSE differ from report")
    return {
        "experiment_id": manifest["experiment_id"],
        "forecast_rows": len(predictions),
        "metric_rows": len(metrics),
        "maximum_metric_difference": maximum_error,
        "hashes_verified": True,
    }
