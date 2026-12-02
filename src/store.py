"""Research persistence. MySQL in deployment; SQLite explicitly for isolated tests."""

from __future__ import annotations

import math
import os
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    select,
)
from sqlalchemy.dialects.mysql import DATETIME

UTC_DATETIME = DateTime().with_variant(DATETIME(fsp=6), "mysql")

metadata = MetaData()
snapshots = Table(
    "research_snapshots",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("series_id", String(64), nullable=False, index=True),
    Column("manifest", JSON, nullable=False),
    Column("created_at", UTC_DATETIME, nullable=False),
)
observations = Table(
    "research_observations",
    metadata,
    Column(
        "snapshot_id", String(64), ForeignKey("research_snapshots.id"), primary_key=True
    ),
    Column("reference_month", Date, primary_key=True),
    Column("value", Double, nullable=False),
    Column("available_at", UTC_DATETIME, nullable=False, index=True),
    Column("retrieved_at", UTC_DATETIME, nullable=False),
    Column("release_at", UTC_DATETIME),
    Column("availability_basis", String(32), nullable=False),
    Column("data_kind", String(16), nullable=False),
    Column("evidence_url", String(1024), nullable=False),
)
experiments = Table(
    "research_experiments",
    metadata,
    Column("id", String(64), primary_key=True),
    Column(
        "snapshot_id", String(64), ForeignKey("research_snapshots.id"), nullable=False
    ),
    Column("manifest", JSON, nullable=False),
    Column("created_at", UTC_DATETIME, nullable=False),
)
forecasts = Table(
    "research_forecasts",
    metadata,
    Column(
        "experiment_id",
        String(64),
        ForeignKey("research_experiments.id"),
        primary_key=True,
    ),
    Column("window", String(32), primary_key=True),
    Column("origin", DateTime, primary_key=True),
    Column("horizon", Integer, primary_key=True),
    Column("model", String(32), primary_key=True),
    Column("target_date", Date, nullable=False),
    Column("forecast", Double, nullable=False),
    Column("actual", Double, nullable=False),
    Column("details", JSON, nullable=False),
)
metrics = Table(
    "research_metrics",
    metadata,
    Column(
        "experiment_id",
        String(64),
        ForeignKey("research_experiments.id"),
        primary_key=True,
    ),
    Column("metric_type", String(32), primary_key=True),
    Column("row_number", Integer, primary_key=True),
    Column("details", JSON, nullable=False),
)


def make_engine(url=None):
    url = url or os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL and run alembic upgrade head")
    if not url.startswith(("mysql+pymysql://", "sqlite://")):
        raise ValueError("Use mysql+pymysql:// (deployment) or sqlite:// (local/test)")
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def records(frame):
    def clean(value):
        if value is None or pd.isna(value):
            return None
        if isinstance(value, (pd.Timestamp, datetime, date)):
            return value.isoformat()
        if isinstance(value, np.generic):
            return value.item()
        return value

    # pandas.to_json defaults to 10 decimal digits, which changes forecast metrics.
    return [
        {key: clean(value) for key, value in row.items()}
        for row in frame.to_dict(orient="records")
    ]


def naive_utc(value):
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is not None:
        stamp = stamp.tz_convert("UTC").tz_localize(None)
    return stamp.to_pydatetime()


class ResearchStore:
    def __init__(self, engine):
        self.engine = engine

    def put_snapshot(self, frame, manifest):
        from src.indicators import validate_vintages

        frame = validate_vintages(frame)
        key = manifest["csv_sha256"]
        if set(frame.series_id) != {manifest["key"]}:
            raise ValueError("Snapshot series differs from manifest")
        with self.engine.begin() as conn:
            if conn.execute(
                select(snapshots.c.id).where(snapshots.c.id == key)
            ).first():
                return key
            conn.execute(
                snapshots.insert().values(
                    id=key,
                    series_id=manifest["key"],
                    manifest=manifest,
                    created_at=naive_utc(manifest["retrieved_at"]),
                )
            )
            rows = []
            for row in frame.itertuples():
                rows.append(
                    {
                        "snapshot_id": key,
                        "reference_month": row.reference_month.date(),
                        "value": float(row.value),
                        "available_at": naive_utc(row.available_at),
                        "retrieved_at": naive_utc(row.retrieved_at),
                        "release_at": None
                        if pd.isna(row.release_at)
                        else naive_utc(row.release_at),
                        "availability_basis": row.availability_basis,
                        "data_kind": row.data_kind,
                        "evidence_url": row.evidence_url,
                    }
                )
            conn.execute(observations.insert(), rows)
        return key

    def snapshot(self, key):
        with self.engine.connect() as conn:
            info = (
                conn.execute(select(snapshots).where(snapshots.c.id == key))
                .mappings()
                .first()
            )
            if info is None:
                raise KeyError("Snapshot not found")
            rows = (
                conn.execute(
                    select(observations)
                    .where(observations.c.snapshot_id == key)
                    .order_by(observations.c.reference_month)
                )
                .mappings()
                .all()
            )
        df = pd.DataFrame(rows)
        df["series_id"] = info["series_id"]
        return df, info["manifest"]

    def vintage_panel(self, series_id):
        with self.engine.connect() as conn:
            query = (
                select(observations, snapshots.c.series_id)
                .join(snapshots)
                .where(snapshots.c.series_id == series_id)
            )
            df = pd.DataFrame(conn.execute(query).mappings().all())
        if df.empty:
            raise ValueError("No vintages stored")
        # Identical records in repeated snapshots are not distinct releases.
        return df.drop_duplicates(
            ["series_id", "reference_month", "available_at", "value"]
        )

    def save_experiment(self, manifest, predictions, tables):
        key = manifest["experiment_id"]
        details = records(predictions)
        with self.engine.begin() as conn:
            if conn.execute(
                select(experiments.c.id).where(experiments.c.id == key)
            ).first():
                old = list(
                    conn.execute(
                        select(forecasts.c.details).where(
                            forecasts.c.experiment_id == key
                        )
                    ).scalars()
                )

                def order(row):
                    return (row["window"], row["origin"], row["horizon"], row["model"])

                def same_record(saved, current):
                    if saved.keys() != current.keys():
                        return False
                    for field, value in saved.items():
                        other = current[field]
                        if value == other:
                            continue
                        # MySQL JSON can return the adjacent IEEE-754 value.
                        if (
                            isinstance(value, float)
                            and isinstance(other, float)
                            and math.isfinite(value)
                            and math.isfinite(other)
                            and abs(value - other)
                            <= max(math.ulp(value), math.ulp(other))
                        ):
                            continue
                        return False
                    return True

                if len(old) != len(details) or any(
                    not same_record(saved, current)
                    for saved, current in zip(
                        sorted(old, key=order), sorted(details, key=order)
                    )
                ):
                    raise ValueError(
                        "Reproducibility failure: same identity produced different forecasts"
                    )
                return key
            conn.execute(
                experiments.insert().values(
                    id=key,
                    snapshot_id=manifest["snapshot_id"],
                    manifest=manifest,
                    created_at=datetime.now(UTC).replace(tzinfo=None),
                )
            )
            conn.execute(
                forecasts.insert(),
                [
                    {
                        "experiment_id": key,
                        "window": row["window"],
                        "origin": naive_utc(row["origin"]),
                        "horizon": row["horizon"],
                        "model": row["model"],
                        "target_date": pd.Timestamp(row["date"]).date(),
                        "forecast": row["forecast"],
                        "actual": row["actual"],
                        "details": row,
                    }
                    for row in details
                ],
            )
            for kind, table in tables.items():
                if not table.empty:
                    conn.execute(
                        metrics.insert(),
                        [
                            {
                                "experiment_id": key,
                                "metric_type": kind,
                                "row_number": i,
                                "details": row,
                            }
                            for i, row in enumerate(records(table))
                        ],
                    )
        return key

    def list_snapshots(self, series_id=None):
        query = select(snapshots).order_by(snapshots.c.created_at.desc())
        if series_id:
            query = query.where(snapshots.c.series_id == series_id)
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(query.limit(100)).mappings()]

    def list_experiments(self):
        with self.engine.connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    select(experiments)
                    .order_by(experiments.c.created_at.desc())
                    .limit(100)
                ).mappings()
            ]

    def experiment(self, key):
        with self.engine.connect() as conn:
            row = (
                conn.execute(select(experiments).where(experiments.c.id == key))
                .mappings()
                .first()
            )
        if row is None:
            raise KeyError("Experiment not found")
        return dict(row)

    def results(self, key, kind="predictions", limit=10000, offset=0):
        self.experiment(key)
        if kind == "predictions":
            query = (
                select(forecasts.c.details)
                .where(forecasts.c.experiment_id == key)
                .order_by(
                    forecasts.c.window,
                    forecasts.c.origin,
                    forecasts.c.horizon,
                    forecasts.c.model,
                )
            )
        else:
            query = (
                select(metrics.c.details)
                .where(
                    (metrics.c.experiment_id == key) & (metrics.c.metric_type == kind)
                )
                .order_by(metrics.c.row_number)
            )
        with self.engine.connect() as conn:
            return list(conn.execute(query.limit(limit).offset(offset)).scalars())
