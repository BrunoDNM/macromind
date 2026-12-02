"""Synthetic fixtures validate mechanics; never reported as economic evidence."""

import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from src.indicators import asof_series, validate_vintages
from src.inference import diebold_mariano, paired_comparisons, summarize
from src.research import ResearchConfig, rolling_origin, validate_panel
from src.research_models import predict_model


@pytest.fixture
def long_series():
    dates = pd.date_range("2000-01-01", periods=240, freq="MS")
    rng = np.random.default_rng(19)
    return pd.Series(
        0.4 + 0.2 * np.sin(np.arange(240) * 2 * np.pi / 12) + rng.normal(0, 0.1, 240),
        index=dates,
        name="ipca",
    )


@pytest.fixture
def config():
    return ResearchConfig(
        test_origins=3,
        windows=(None, 60),
        horizons=(1, 3, 6),
        models=("naive", "seasonal_naive", "ridge", "hgb"),
        information_mode="experimental_latest_vintage",
        data_kind="simulated",
    )


def vintage_fixture(series):
    releases = series.index + pd.DateOffset(months=1, days=10)
    return pd.DataFrame(
        {
            "series_id": "ipca",
            "reference_month": series.index,
            "value": series.values,
            "available_at": releases,
            "release_at": releases,
            "retrieved_at": "2026-11-05",
            "availability_basis": "documented_vintage",
            "data_kind": "simulated",
            "evidence_url": "https://example.test/synthetic-vintages",
        }
    )


def test_strict_run_validates_vintages_once(long_series, monkeypatch):
    import src.indicators as indicators
    import src.research as research

    calls = []
    validate = indicators.validate_vintages

    def counted(frame):
        calls.append(len(frame))
        return validate(frame)

    monkeypatch.setattr(indicators, "validate_vintages", counted)
    monkeypatch.setattr(research, "validate_vintages", counted)
    config = ResearchConfig(
        test_origins=3,
        windows=(None, 60),
        models=("naive",),
        data_kind="simulated",
    )
    vintages = vintage_fixture(long_series)
    before = vintages.copy(deep=True)
    rolling_origin(long_series, config, vintages=vintages)
    assert calls == [len(vintages)]
    pd.testing.assert_frame_equal(vintages, before)


def test_rolling_alignment_windows_and_inner_training(long_series, config):
    result = rolling_origin(long_series, config)
    assert len(result) == 3 * 2 * 3 * 4
    assert set(result.forecast_kind) == {"experimental"}
    assert result.loc[result.window.eq("rolling_60"), "history_size"].eq(60).all()
    for row in result.itertuples():
        origin_month = row.origin.tz_localize(None).to_period("M")
        assert row.date.to_period("M") - origin_month == pd.offsets.MonthEnd(
            row.horizon
        )
        assert row.lead_from_last_observation == row.horizon + 1
        assert row.actual == long_series.loc[row.date]
        for fold in json.loads(row.inner_folds):
            assert (
                pd.Timestamp(fold["train_end"])
                < pd.Timestamp(fold["target"])
                <= row.train_end
            )
            assert pd.Timestamp(fold["origin"]) < row.origin
            assert fold["n"] >= 36


def test_outer_future_perturbation_does_not_change_first_forecast(long_series, config):
    config = replace(config, test_origins=2, windows=(60,))
    original = rolling_origin(long_series, config)
    first_origin = original.origin.min()
    changed = long_series.copy()
    cutoff = first_origin.tz_localize(None).to_period("M").to_timestamp()
    changed.loc[cutoff:] += 100
    modified = rolling_origin(changed, config)
    pd.testing.assert_series_equal(
        original.loc[original.origin.eq(first_origin), "forecast"],
        modified.loc[modified.origin.eq(first_origin), "forecast"],
    )


def test_strict_rejects_latest_snapshot_and_missing_evidence(long_series, config):
    config = replace(config, information_mode="strict", windows=(None,))
    with pytest.raises(ValueError, match="requires"):
        rolling_origin(long_series, config)
    frame = vintage_fixture(long_series)
    frame["availability_basis"] = "retrieval"
    frame["available_at"] = frame.retrieved_at
    with pytest.raises(ValueError, match="vazia"):
        rolling_origin(long_series, config, vintages=frame)


def test_strict_reconstructs_each_origin_and_ignores_late_revisions(
    long_series, config
):
    config = replace(
        config,
        information_mode="strict",
        windows=(None,),
        models=("naive", "seasonal_naive"),
    )
    vintages = vintage_fixture(long_series)
    revision = vintages.iloc[[200]].copy()
    revision["value"] = 999
    revision["available_at"] = "2025-01-01"
    with_revision = pd.concat([vintages, revision])
    result = rolling_origin(long_series, config, vintages=with_revision)
    expected = rolling_origin(long_series, config, vintages=vintages)
    pd.testing.assert_frame_equal(result, expected)
    assert (
        asof_series(with_revision, "ipca", "2026-01-01").loc[long_series.index[200]]
        == 999
    )


def test_vintage_validation_rejects_ambiguous_and_backdated(long_series):
    frame = vintage_fixture(long_series.iloc[:5])
    with pytest.raises(ValueError, match="duplicate"):
        validate_vintages(pd.concat([frame, frame]))
    frame["availability_basis"] = "retrieval"
    with pytest.raises(ValueError, match="predate retrieval"):
        validate_vintages(frame)


def test_research_metrics_and_paired_samples(long_series, config):
    predictions = rolling_origin(long_series, replace(config, models=("naive", "hgb")))
    metrics = summarize(predictions, repetitions=100)
    for row in metrics.itertuples():
        group = predictions.loc[
            (predictions.model == row.model)
            & (predictions.window == row.window)
            & (predictions.horizon == row.horizon)
        ]
        error = group.forecast - group.actual
        assert row.mae == pytest.approx(abs(error).mean())
        assert row.rmse == pytest.approx(np.sqrt(np.mean(error**2)))
    comparisons = paired_comparisons(predictions, repetitions=100)
    assert comparisons.n.eq(3).all()
    assert comparisons.dm_status.eq("insufficient_sample").all()
    with pytest.raises(ValueError, match="paired"):
        validate_panel(predictions.iloc[1:])


def test_dm_degenerate_small_and_hac_symmetry():
    assert diebold_mariano(np.zeros(60), 3)["dm_status"] == "degenerate_variance"
    assert diebold_mariano(np.ones(10), 6)["dm_status"] == "insufficient_sample"
    rng = np.random.default_rng(1)
    d = rng.normal(0.2, 1, 100)
    a, b = diebold_mariano(d, 6), diebold_mariano(-d, 6)
    assert a["dm_lags"] >= 5
    assert a["dm_stat"] == pytest.approx(-b["dm_stat"])
    assert a["dm_pvalue"] == pytest.approx(b["dm_pvalue"])


def test_sarima_intervals_are_ordered_and_explicit(long_series):
    result = predict_model(
        "sarima",
        long_series.iloc[-120:],
        6,
        {"order": (1, 0, 0), "seasonal_order": (1, 0, 0, 12)},
    )
    mean, lower, upper, _ = result
    assert lower < mean < upper
    assert predict_model(
        "hgb", long_series.iloc[-60:], 6, {"max_leaf_nodes": 3, "l2_regularization": 1}
    )[1:3] == (None, None)


def test_invalid_config_and_target_alignment(long_series, config):
    for bad in (
        replace(config, horizons=(1, 1)),
        replace(config, windows=(12,)),
        replace(config, test_origins=True),
        replace(config, models=("unknown",)),
    ):
        with pytest.raises(ValueError):
            bad.validate()
    result = rolling_origin(long_series, replace(config, models=("naive",)))
    result.loc[0, "date"] += pd.DateOffset(months=1)
    with pytest.raises(ValueError):
        validate_panel(result)


def test_sarima_retry_preserves_model_and_rejects_total_nonconvergence(
    monkeypatch, long_series
):
    import src.research_models as module

    calls = []

    class Result:
        def __init__(self, converged):
            self.mle_retvals = {"converged": converged}

        def get_forecast(self, steps):
            self.predicted_mean = np.zeros(steps)
            return self

        def conf_int(self, alpha):
            return np.tile([-1.0, 1.0], (len(self.predicted_mean), 1))

    class Estimator:
        def __init__(self, history, **kwargs):
            assert history.index.max() == long_series.index[-1]
            assert kwargs["seasonal_order"] == (1, 0, 0, 12)

        def fit(self, **kwargs):
            calls.append(kwargs)
            return Result(kwargs["method"] == "powell")

    monkeypatch.setattr(module, "SARIMAX", Estimator)
    params = {"order": (1, 0, 0), "seasonal_order": (1, 0, 0, 12)}
    forecast = predict_model("sarima", long_series, 3, params)
    assert [c["method"] for c in calls] == ["lbfgs", "powell"]
    assert all(c["maxiter"] == 500 for c in calls)
    assert "converged optimizer=powell" in forecast[3]
    monkeypatch.setattr(Estimator, "fit", lambda self, **kwargs: Result(False))
    with pytest.raises(ValueError, match="did not converge"):
        predict_model("sarima", long_series, 3, params)
