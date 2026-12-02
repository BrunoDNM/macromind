"""Testes do backtesting e das métricas."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from src.backtesting import (
    BacktestError,
    calculate_metrics,
    forecast_next_month,
    run_backtest,
)
from src.features import next_month
from src.models import NaiveForecaster


def test_run_backtest_with_naive_benchmark(monthly_series: pd.Series) -> None:
    result = run_backtest(
        monthly_series,
        models={"naive": NaiveForecaster()},
        test_size=6,
        min_train_observations=24,
    )

    assert len(result.predictions) == 6
    assert result.metrics.iloc[0]["model"] == "naive"
    assert result.metrics.iloc[0]["n"] == 6
    assert result.initial_train_size == len(monthly_series) - 6
    assert result.test_start == monthly_series.index[-6]
    assert result.test_end == monthly_series.index[-1]
    assert result.predictions["history_size"].is_monotonic_increasing

    previous_values = monthly_series.shift(1).loc[result.predictions["date"]]
    assert result.predictions["forecast"].tolist() == pytest.approx(
        previous_values.tolist()
    )


def test_metrics_calculation_is_explicit() -> None:
    predictions = pd.DataFrame(
        {
            "model": ["a", "a", "b", "b"],
            "model_label": ["A", "A", "B", "B"],
            "actual": [2.0, 4.0, 2.0, 4.0],
            "forecast": [1.0, 2.0, 3.0, 3.0],
        }
    )

    metrics = calculate_metrics(predictions)
    by_model = metrics.set_index("model")

    assert by_model.loc["a", "mae"] == pytest.approx(1.5)
    assert by_model.loc["a", "rmse"] == pytest.approx(math.sqrt(2.5))
    assert by_model.loc["b", "mae"] == pytest.approx(1.0)
    assert metrics["mae"].is_monotonic_increasing


def test_metrics_reject_nonfinite_and_mixed_horizons():
    data = pd.DataFrame(
        {
            "model": ["a", "a"],
            "model_label": ["A", "A"],
            "actual": [1.0, 2.0],
            "forecast": [1.0, float("nan")],
        }
    )
    with pytest.raises(BacktestError, match="finitas"):
        calculate_metrics(data)
    data["forecast"] = 1.0
    data["horizon"] = [1, 3]
    with pytest.raises(BacktestError, match="horizon"):
        calculate_metrics(data)


def test_final_forecast_targets_month_after_history(monthly_series: pd.Series) -> None:
    result = forecast_next_month(monthly_series, {"naive": NaiveForecaster()})

    assert result.target_date == next_month(monthly_series.index[-1])
    assert result.history_end == monthly_series.index[-1]
    assert result.observations_used == len(monthly_series)
    assert result.forecasts["forecast"].iloc[0] == pytest.approx(
        monthly_series.iloc[-1]
    )
    assert "actual" not in result.forecasts.columns


def test_backtest_rejects_too_little_training_data(monthly_series: pd.Series) -> None:
    with pytest.raises(BacktestError, match="abaixo do mínimo"):
        run_backtest(
            monthly_series.iloc[:40],
            models={"naive": NaiveForecaster()},
            test_size=12,
            min_train_observations=36,
        )
