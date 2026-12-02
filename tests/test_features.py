"""Testes de validação e preparação temporal dos dados."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.features import (
    SeriesValidationError,
    build_lag_features,
    chronological_train_test_split,
    ensure_monthly_series,
    latest_lag_features,
    next_month,
)


def test_ensure_monthly_series_sorts_and_normalizes() -> None:
    index = pd.to_datetime(["2024-03-23", "2024-01-15", "2024-02-02"])
    series = pd.Series([3.0, 1.0, 2.0], index=index)

    result = ensure_monthly_series(series)

    assert result.index.tolist() == [
        pd.Timestamp("2024-01-01"),
        pd.Timestamp("2024-02-01"),
        pd.Timestamp("2024-03-01"),
    ]
    assert result.tolist() == [1.0, 2.0, 3.0]


def test_ensure_monthly_series_rejects_duplicates_and_gaps() -> None:
    duplicate = pd.Series(
        [1.0, 2.0],
        index=pd.to_datetime(["2024-01-01", "2024-01-20"]),
    )
    with pytest.raises(SeriesValidationError, match="mesmo mês"):
        ensure_monthly_series(duplicate)

    gap = pd.Series(
        [1.0, 2.0],
        index=pd.to_datetime(["2024-01-01", "2024-03-01"]),
    )
    with pytest.raises(SeriesValidationError, match="lacunas"):
        ensure_monthly_series(gap)


def test_ensure_monthly_series_rejects_missing_or_infinite_values() -> None:
    index = pd.date_range("2024-01-01", periods=3, freq="MS")
    with pytest.raises(SeriesValidationError, match="ausentes"):
        ensure_monthly_series(pd.Series([1.0, np.nan, 2.0], index=index))
    with pytest.raises(SeriesValidationError, match="infinitos"):
        ensure_monthly_series(pd.Series([1.0, np.inf, 2.0], index=index))


def test_build_lag_features_aligns_values_without_target_in_features() -> None:
    index = pd.date_range("2024-01-01", periods=5, freq="MS")
    series = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0], index=index)

    X, y = build_lag_features(series, n_lags=2)

    assert list(X.columns) == ["lag_1", "lag_2"]
    assert X.index.tolist() == index[2:].tolist()
    assert y.tolist() == [3.0, 4.0, 5.0]
    assert X.iloc[0].tolist() == [2.0, 1.0]
    assert X.iloc[-1].tolist() == [4.0, 3.0]


def test_latest_lag_features_target_next_month(monthly_series: pd.Series) -> None:
    features = latest_lag_features(monthly_series, n_lags=3)

    assert len(features) == 1
    assert features.index[0] == next_month(monthly_series.index[-1])
    assert features.iloc[0].tolist() == [
        monthly_series.iloc[-1],
        monthly_series.iloc[-2],
        monthly_series.iloc[-3],
    ]


def test_chronological_split_never_shuffles(monthly_series: pd.Series) -> None:
    train, test = chronological_train_test_split(monthly_series, test_size=12)

    assert len(train) == len(monthly_series) - 12
    assert len(test) == 12
    assert train.index.max() < test.index.min()
    assert train.index.min() == monthly_series.index.min()
    assert test.index.max() == monthly_series.index.max()
    assert train.tolist() == monthly_series.iloc[:-12].tolist()


def test_chronological_split_respects_minimum_train_size(
    monthly_series: pd.Series,
) -> None:
    with pytest.raises(SeriesValidationError, match="abaixo do mínimo"):
        chronological_train_test_split(
            monthly_series, test_size=60, min_train_observations=24
        )
