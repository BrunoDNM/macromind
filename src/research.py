"""Rolling-origin research with explicit information sets and horizons."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from src.features import ensure_monthly_series
from src.indicators import _asof_validated, validate_vintages
from src.research_models import DEFAULT_MODELS, predict_model, select_params

logger = logging.getLogger(__name__)
TARGET = "ipca_monthly_pct"


@dataclass(frozen=True)
class ResearchConfig:
    test_origins: int = 60
    horizons: tuple[int, ...] = (1, 3, 6)
    windows: tuple[int | None, ...] = (None, 60, 120)
    models: tuple[str, ...] = DEFAULT_MODELS
    information_mode: str = "strict"
    data_kind: str = "real"
    # Assumed lag ONLY for experimental_latest_vintage; never silently strict.
    assumed_release_lag_months: int = 1
    min_train: int = 36
    inner_offsets: tuple[int, ...] = (3, 6)
    interval_alpha: float = 0.1
    seed: int = 42

    def validate(self):
        if self.information_mode not in ("strict", "experimental_latest_vintage"):
            raise ValueError("Unknown information mode")
        if self.data_kind not in ("real", "experimental", "simulated"):
            raise ValueError("Unknown data kind")
        for name in ("test_origins", "min_train", "assumed_release_lag_months"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        for values, name in (
            (self.horizons, "horizons"),
            (self.inner_offsets, "inner_offsets"),
        ):
            if (
                not values
                or any(type(v) is not int or v < 1 for v in values)
                or len(set(values)) != len(values)
            ):
                raise ValueError(f"Invalid {name}")
        if not self.windows or len(set(self.windows)) != len(self.windows):
            raise ValueError("Invalid windows")
        if any(
            v is not None and (type(v) is not int or v < self.min_train)
            for v in self.windows
        ):
            raise ValueError("Window below min_train")
        if (
            not self.models
            or len(set(self.models)) != len(self.models)
            or not set(self.models).issubset(DEFAULT_MODELS)
        ):
            raise ValueError("Unknown or duplicated models")
        if not 0 < self.interval_alpha < 1:
            raise ValueError("Invalid interval alpha")


def month_end(month) -> pd.Timestamp:
    return pd.Timestamp(month).to_period("M").end_time.floor("s").tz_localize("UTC")


def distance(start, end):
    return end.to_period("M").ordinal - start.to_period("M").ordinal


def rolling_origin(
    series: pd.Series, config: ResearchConfig, *, vintages: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Target = monthly IPCA at calendar origin month + h, never cumulative.

    Test uses common ORIGINS: every h has N observations, target periods differ.
    Strict mode reconstructs vintages at outer AND inner origins. Labels for inner
    validation must be known in the outer train. Truth is a separate fixed snapshot.
    """
    config.validate()
    truth = ensure_monthly_series(series)
    if config.information_mode == "strict":
        if vintages is None:
            raise ValueError("Strict backtest requires availability/vintage evidence")
        vintages = validate_vintages(vintages)
        if set(vintages.data_kind) != {config.data_kind}:
            raise ValueError("Vintage data_kind differs from experiment")

    def history_at(origin_month, window):
        if config.information_mode == "strict":
            hist = _asof_validated(vintages, "ipca", month_end(origin_month))
            hist = hist.loc[hist.index <= origin_month]
        else:
            cutoff = (
                origin_month.to_period("M") - config.assumed_release_lag_months
            ).to_timestamp()
            hist = truth.loc[:cutoff]
        if window is not None:
            hist = hist.iloc[-window:]
        return ensure_monthly_series(hist, min_observations=config.min_train)

    last_origin = (truth.index[-1].to_period("M") - max(config.horizons)).to_timestamp()
    origins = pd.date_range(end=last_origin, periods=config.test_origins, freq="MS")
    rows = []
    for window in config.windows:
        window_label = "expanding" if window is None else f"rolling_{window}"
        for origin in origins:
            history = history_at(origin, window)
            if window is not None and len(history) < window:
                raise ValueError(f"Incomplete initial window: {window_label}")
            if (
                history.index[-1]
                >= (origin.to_period("M") + min(config.horizons)).to_timestamp()
            ):
                raise ValueError("Training reaches target")
            trailing = history.iloc[-12:]
            inflation12 = (
                float((np.prod(1 + trailing.to_numpy() / 100) - 1) * 100)
                if len(trailing) == 12
                else np.nan
            )
            regime = (
                "high_trailing_inflation"
                if inflation12 > 6
                else "lower_trailing_inflation"
            )
            for h in config.horizons:
                target = (origin.to_period("M") + h).to_timestamp()
                lead = distance(history.index[-1], target)
                folds, fold_metadata = [], []
                for offset in config.inner_offsets:
                    inner_origin = (origin.to_period("M") - h - offset).to_timestamp()
                    inner_target = (inner_origin.to_period("M") + h).to_timestamp()
                    if inner_target not in history.index:
                        raise ValueError(
                            "Inner validation label unavailable in outer train"
                        )
                    inner = history_at(inner_origin, window).loc[history.index[0] :]
                    inner = ensure_monthly_series(
                        inner, min_observations=config.min_train
                    )
                    inner_lead = distance(inner.index[-1], inner_target)
                    folds.append(
                        (
                            inner,
                            inner_lead,
                            float(history.loc[inner_target]),
                            inner_origin,
                            inner_target,
                        )
                    )
                    fold_metadata.append(
                        {
                            "origin": str(month_end(inner_origin)),
                            "train_end": str(inner.index[-1].date()),
                            "target": str(inner_target.date()),
                            "n": len(inner),
                        }
                    )
                for model in config.models:
                    try:
                        params, scores = select_params(
                            model, folds, alpha=config.interval_alpha
                        )
                        forecast, lower, upper, notices = predict_model(
                            model, history, lead, params, config.interval_alpha
                        )
                    except Exception as exc:
                        logger.exception(
                            "forecast failed model=%s origin=%s h=%d window=%s",
                            model,
                            origin.date(),
                            h,
                            window_label,
                        )
                        raise ValueError(
                            f"Forecast failed: model={model}, origin={origin.date()}, h={h}, window={window_label}: {exc}"
                        ) from exc
                    rows.append(
                        {
                            "origin": month_end(origin),
                            "date": target,
                            "horizon": h,
                            "lead_from_last_observation": lead,
                            "window": window_label,
                            "target": TARGET,
                            "model": model,
                            "actual": float(truth.loc[target]),
                            "forecast": forecast,
                            "lower": lower,
                            "upper": upper,
                            "interval_level": 1 - config.interval_alpha
                            if lower is not None
                            else None,
                            "interval_method": "conditional_gaussian_sarima"
                            if lower is not None
                            else None,
                            "train_start": history.index[0],
                            "train_end": history.index[-1],
                            "history_size": len(history),
                            "params": json.dumps(params, sort_keys=True),
                            "inner_scores": json.dumps(scores, sort_keys=True),
                            "inner_folds": json.dumps(fold_metadata, sort_keys=True),
                            "warnings": json.dumps(notices),
                            "information_mode": config.information_mode,
                            "data_kind": config.data_kind,
                            "forecast_kind": "experimental"
                            if config.information_mode != "strict"
                            else config.data_kind,
                            "trailing_inflation12_at_origin": inflation12,
                            "regime": regime,
                        }
                    )
            logger.info(
                "origin=%s window=%s models=%d completed",
                origin.date(),
                window_label,
                len(config.models),
            )
    predictions = pd.DataFrame(rows)
    validate_panel(predictions, config.models)
    return predictions


def validate_panel(predictions: pd.DataFrame, models=None):
    keys = ["window", "origin", "horizon", "target", "information_mode", "data_kind"]
    if predictions.empty or predictions.duplicated(keys + ["model"]).any():
        raise ValueError("Empty or duplicated forecast panel")
    if not np.isfinite(predictions[["actual", "forecast"]].to_numpy(dtype=float)).all():
        raise ValueError("Nonfinite forecast panel")
    expected = set(models or predictions.model.unique())
    for _, group in predictions.groupby(keys, dropna=False):
        if (
            set(group.model) != expected
            or group.actual.nunique() != 1
            or group.date.nunique() != 1
        ):
            raise ValueError("Models do not share paired information/targets")
        if group.train_end.nunique() != 1 or group.history_size.nunique() != 1:
            raise ValueError("Models do not share training information")
    for row in predictions.itertuples():
        origin = pd.Timestamp(row.origin).tz_localize(None)
        target = pd.Timestamp(row.date)
        if (
            distance(origin, target) != row.horizon
            or not pd.Timestamp(row.train_end) < target
            or pd.Timestamp(row.train_end).to_period("M") > origin.to_period("M")
        ):
            raise ValueError("Misaligned target/horizon/training")


def experiment_fingerprint(
    series: pd.Series,
    config: ResearchConfig,
    code_hash: str,
    snapshot_hash: str,
    environment_hash: str = "",
):
    canonical = series.to_csv(float_format="%.17g", date_format="%Y-%m-%d").encode()
    dataset_hash = hashlib.sha256(canonical).hexdigest()
    identity = json.dumps(
        {
            "config": asdict(config),
            "data": dataset_hash,
            "code": code_hash,
            "snapshot": snapshot_hash,
            "environment": environment_hash,
        },
        sort_keys=True,
    )
    return hashlib.sha256(identity.encode()).hexdigest(), dataset_hash
