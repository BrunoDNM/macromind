"""Migrated SQL persistence and HTTP API; optional real MySQL integration."""

import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.api import create_app
from src.experiments import execute_experiment
from src.research import ResearchConfig
from src.store import ResearchStore, make_engine


@pytest.fixture(params=["sqlite", "mysql"])
def research_store(request, tmp_path, monkeypatch):
    url = (
        os.getenv("TEST_MYSQL_URL")
        if request.param == "mysql"
        else f"sqlite:///{tmp_path / 'research.db'}"
    )
    if url is None:
        pytest.skip("Set TEST_MYSQL_URL to an isolated empty MySQL database")
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    engine = make_engine(url)
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            == "0002"
        )
    store = ResearchStore(engine)
    yield store
    engine.dispose()


def seed_snapshot(store):
    dates = pd.date_range("2000-01-01", periods=180, freq="MS")
    frame = pd.DataFrame(
        {
            "series_id": "ipca",
            "reference_month": dates,
            "value": 0.4 + 0.1 * np.sin(np.arange(180)),
            "release_at": None,
            "available_at": "2026-11-05T12:01:02.123456",
            "retrieved_at": "2026-11-05T12:01:02.123456",
            "availability_basis": "retrieval",
            "data_kind": "simulated",
            "evidence_url": "https://example.test/fixture",
        }
    )
    key = hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest()
    manifest = {
        "key": "ipca",
        "csv_sha256": key,
        "retrieved_at": "2026-11-05",
        "data_kind": "simulated",
    }
    return store.put_snapshot(frame, manifest)


def test_snapshot_experiment_and_api_round_trip(research_store, tmp_path):
    store = research_store
    key = seed_snapshot(store)
    assert seed_snapshot(store) == key
    frame, _manifest = store.snapshot(key)
    assert len(frame) == 180
    assert frame.value.iloc[1] == 0.4 + 0.1 * np.sin(1)
    assert pd.Timestamp(frame.available_at.iloc[0]).microsecond == 123456
    cfg = ResearchConfig(
        test_origins=3,
        windows=(60,),
        models=("naive", "seasonal_naive"),
        information_mode="experimental_latest_vintage",
        data_kind="simulated",
    )
    info, predictions, tables = execute_experiment(store, key, cfg)
    assert len(store.results(info["experiment_id"])) == len(predictions)
    assert len(store.results(info["experiment_id"], "metrics")) == len(
        tables["metrics"]
    )
    second, repeated, _ = execute_experiment(store, key, cfg)
    assert second["experiment_id"] == info["experiment_id"]
    pd.testing.assert_frame_equal(predictions, repeated)
    client = TestClient(create_app(store.engine))
    assert client.get("/health").status_code == 200
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").json()["info"]["title"] == "MacroMind Research"
    assert len(client.get("/catalog").json()) == 6
    assert (
        client.get(f"/snapshots/{key}?limit=2&offset=1")
        .json()["observations"][0]["reference_month"]
        .startswith("2000-02")
    )
    assert (
        client.get(f"/experiments/{info['experiment_id']}/metrics").status_code == 200
    )
    assert client.get("/experiments/missing").status_code == 404
    assert (
        client.get(f"/experiments/{info['experiment_id']}/predictions?limit=2")
        .json()
        .__len__()
        == 2
    )
    # Strict HTTP request must fail before producing any historical forecast.
    response = client.post(
        "/experiments",
        json={
            "snapshot_id": key,
            "test_origins": 1,
            "windows": [60],
            "data_kind": "simulated",
        },
    )
    assert response.status_code == 422
    assert (
        client.post(
            "/experiments", json={"snapshot_id": key, "horizons": [12]}
        ).status_code
        == 422
    )


def test_artifacts_match_computed_metrics(research_store, tmp_path):
    store = research_store
    key = seed_snapshot(store)
    config = ResearchConfig(
        test_origins=2,
        windows=(60,),
        models=("naive",),
        information_mode="experimental_latest_vintage",
        data_kind="simulated",
    )
    manifest, _predictions, _tables = execute_experiment(store, key, config, tmp_path)
    output = tmp_path / manifest["experiment_id"]
    artifact_manifest = json.loads((output / "manifest.json").read_text())
    for name, digest in artifact_manifest["artifact_sha256"].items():
        assert hashlib.sha256((output / name).read_bytes()).hexdigest() == digest
    assert (output / "mae.png").stat().st_size > 1000
    assert "simulated" in (output / "RESULTS.md").read_text()


def test_research_dashboard_loads_without_network(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(
        timeout=30
    )
    assert not app.exception
    assert app.title[0].value == "MacroMind"


def test_repeat_tolerates_one_float_step_but_rejects_larger_changes(research_store):
    import math

    from sqlalchemy import select, update

    from src.store import forecasts

    store = research_store
    key = seed_snapshot(store)
    cfg = ResearchConfig(
        test_origins=1,
        windows=(60,),
        models=("naive",),
        information_mode="experimental_latest_vintage",
        data_kind="simulated",
    )
    info, predictions, tables = execute_experiment(store, key, cfg)
    with store.engine.begin() as conn:
        row = (
            conn.execute(
                select(forecasts).where(
                    forecasts.c.experiment_id == info["experiment_id"]
                )
            )
            .mappings()
            .first()
        )
        where = (
            (forecasts.c.experiment_id == row["experiment_id"])
            & (forecasts.c.window == row["window"])
            & (forecasts.c.origin == row["origin"])
            & (forecasts.c.horizon == row["horizon"])
            & (forecasts.c.model == row["model"])
        )
        details = dict(row["details"])
        details["actual"] = math.nextafter(details["actual"], math.inf)
        conn.execute(update(forecasts).where(where).values(details=details))
    store.save_experiment(info, predictions, tables)
    with store.engine.begin() as conn:
        details["actual"] += 1e-6
        conn.execute(update(forecasts).where(where).values(details=details))
    with pytest.raises(ValueError, match="Reproducibility failure"):
        store.save_experiment(info, predictions, tables)
