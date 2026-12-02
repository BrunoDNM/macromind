"""Read-only local report viewer, useful before a MySQL server is configured."""

import hashlib
import json
from pathlib import Path

import pandas as pd

from src.store import records
from src.verification import verify_report


class ReportArchive:
    def __init__(self, directory=None):
        self.directory = (
            Path(directory)
            if directory
            else Path(__file__).resolve().parent.parent / "reports"
        )
        self.paths = {
            p.parent.name: p.parent for p in self.directory.glob("*/manifest.json")
        }

    def list_snapshots(self, series_id=None):
        return []

    def list_experiments(self):
        return sorted(
            [self.experiment(key) for key in self.paths],
            key=lambda row: row["created_at"],
            reverse=True,
        )

    def experiment(self, key):
        path = self.paths[key]
        manifest = json.loads((path / "manifest.json").read_text())
        return {"id": key, "created_at": manifest["generated_at"], "manifest": manifest}

    def results(self, key, kind="predictions", limit=10000, offset=0):
        path = self.paths[key]
        file = path / f"{kind}.csv"
        scope = path / "archive-scope.json"
        if scope.is_file() and not (path / "predictions.csv").is_file():
            if json.loads(scope.read_text()) != {"scope": "aggregate"}:
                raise ValueError("Unrecognized public archive scope")
            if kind == "predictions":
                return []
            manifest = self.experiment(key)["manifest"]
            expected = manifest["artifact_sha256"][file.name]
            with file.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != expected:
                raise ValueError(f"Artifact checksum mismatch: {file.name}")
        else:
            verify_report(path)
        try:
            frame = pd.read_csv(file, float_precision="round_trip")
        except pd.errors.EmptyDataError:
            return []
        return records(frame.iloc[offset : offset + limit])
