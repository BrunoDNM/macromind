"""Local research API. Start: uvicorn src.api:app --host 127.0.0.1 --port 8000."""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.experiments import execute_experiment
from src.indicators import CATALOG
from src.research import ResearchConfig
from src.store import ResearchStore, make_engine, records


class ExperimentRequest(BaseModel):
    snapshot_id: str = Field(pattern="^[a-f0-9]{64}$")
    test_origins: int = Field(default=60, ge=1, le=120)
    horizons: list[Literal[1, 3, 6]] = [1, 3, 6]
    windows: list[int | None] = [None, 60, 120]
    information_mode: Literal["strict", "experimental_latest_vintage"] = "strict"
    data_kind: Literal["real", "experimental", "simulated"] = "real"


def create_app(engine=None):
    application = FastAPI(
        title="MacroMind Research",
        version="1.0.0",
        description="Monthly IPCA rolling-origin research. Strict availability by default. Local use.",
    )

    def store():
        nonlocal engine
        try:
            if engine is None:
                engine = make_engine()
            return ResearchStore(engine)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(
                503, "Database not configured; set DATABASE_URL and migrate"
            ) from exc

    @application.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        from fastapi.responses import JSONResponse

        logging.getLogger(__name__).error("Database failure: %s", type(exc).__name__)
        return JSONResponse(
            status_code=503,
            content={"detail": "Database unavailable or schema not migrated"},
        )

    @application.get("/health")
    def health():
        with store().engine.connect() as conn:
            conn.execute(text("SELECT version_num FROM alembic_version"))
        return {"status": "ok"}

    @application.get("/catalog")
    def catalog():
        return [asdict(v) for v in CATALOG.values()]

    @application.get("/snapshots")
    def list_snapshots(series_id: str | None = None):
        return store().list_snapshots(series_id)

    @application.get("/snapshots/{snapshot_id}")
    def snapshot(
        snapshot_id: str,
        limit: int = Query(1000, ge=1, le=10000),
        offset: int = Query(0, ge=0),
    ):
        try:
            frame, manifest = store().snapshot(snapshot_id)
            return {
                "manifest": manifest,
                "observations": records(frame.iloc[offset : offset + limit]),
            }
        except KeyError as exc:
            raise HTTPException(404, "Snapshot not found") from exc

    @application.get("/experiments")
    def list_experiments():
        return store().list_experiments()

    @application.post("/experiments", status_code=201)
    def run_experiment(body: ExperimentRequest):
        config = ResearchConfig(
            test_origins=body.test_origins,
            horizons=tuple(body.horizons),
            windows=tuple(body.windows),
            information_mode=body.information_mode,
            data_kind=body.data_kind,
        )
        try:
            manifest, _, _ = execute_experiment(store(), body.snapshot_id, config)
            return manifest
        except KeyError as exc:
            raise HTTPException(404, "Snapshot not found") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @application.get("/experiments/{experiment_id}")
    def experiment(experiment_id: str):
        try:
            return store().experiment(experiment_id)
        except KeyError as exc:
            raise HTTPException(404, "Experiment not found") from exc

    @application.get("/experiments/{experiment_id}/{kind}")
    def results(
        experiment_id: str,
        kind: Literal["predictions", "metrics", "comparisons", "heterogeneity"],
        limit: int = Query(1000, ge=1, le=10000),
        offset: int = Query(0, ge=0),
    ):
        try:
            return store().results(experiment_id, kind, limit, offset)
        except KeyError as exc:
            raise HTTPException(404, "Experiment not found") from exc

    return application


app = create_app()
