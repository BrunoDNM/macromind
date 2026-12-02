"""Testes dos três modelos de previsão."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.features import SeriesValidationError
from src.models import (
    ARIMAForecaster,
    NaiveForecaster,
    RidgeForecaster,
    create_models,
)


def test_naive_forecast_repeats_last_value(monthly_series: pd.Series) -> None:
    model = NaiveForecaster()
    prediction = model.forecast_next(monthly_series)
    assert prediction == pytest.approx(monthly_series.iloc[-1])
    assert np.isfinite(prediction)


def test_ridge_forecast_is_finite(monthly_series: pd.Series) -> None:
    model = RidgeForecaster(n_lags=6)
    prediction = model.forecast_next(monthly_series)
    assert np.isfinite(prediction)


def test_arima_forecast_is_finite(monthly_series: pd.Series) -> None:
    model = ARIMAForecaster()
    prediction = model.forecast_next(monthly_series)
    assert np.isfinite(prediction)


def test_create_models_returns_three_models() -> None:
    models = create_models()
    assert set(models) == {"naive", "ridge", "arima"}
    assert all(model.key in models for model in models.values())


def test_models_reject_insufficient_history(monthly_series: pd.Series) -> None:
    with pytest.raises(SeriesValidationError, match="necessárias"):
        RidgeForecaster(n_lags=12).fit(monthly_series.iloc[:20])
    with pytest.raises(SeriesValidationError, match="necessárias"):
        ARIMAForecaster().fit(monthly_series.iloc[:20])
