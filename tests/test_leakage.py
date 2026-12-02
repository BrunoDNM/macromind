"""Testes explícitos contra vazamento temporal no treino e no backtest."""

from __future__ import annotations

import pandas as pd
import pytest

from src.backtesting import BacktestError, run_backtest
from src.features import build_lag_features, chronological_train_test_split
from src.models import BaseForecaster, NaiveForecaster


class RecordingNaive(NaiveForecaster):
    """Modelo ingênuo que registra cada histórico recebido no fit."""

    def __init__(self) -> None:
        super().__init__()
        self.histories: list[pd.Series] = []

    def fit(self, history: pd.Series) -> RecordingNaive:
        self.histories.append(history.copy())
        super().fit(history)
        return self


class BrokenForecaster(BaseForecaster):
    """Modelo que sempre falha para verificar o tratamento de erros."""

    key = "broken"
    label = "Quebrado"
    min_observations = 1

    def __init__(self) -> None:
        super().__init__()

    def fit(self, history: pd.Series) -> BrokenForecaster:
        return self

    def predict_next(self) -> float:
        return float("nan")


def test_lag_features_at_target_t_do_not_change_with_target_or_future() -> None:
    index = pd.date_range("2020-01-01", periods=14, freq="MS")
    original = pd.Series([0.1 * i for i in range(14)], index=index)
    modified = original.copy()
    modified.loc[index[8] :] += 1000.0

    X_original, _ = build_lag_features(original, n_lags=3)
    X_modified, _ = build_lag_features(modified, n_lags=3)

    # Na linha cujo alvo é index[8], as features usam somente index[5:8].
    pd.testing.assert_frame_equal(
        X_original.loc[: index[8]],
        X_modified.loc[: index[8]],
    )


def test_train_and_test_are_strictly_separated(monthly_series: pd.Series) -> None:
    train, test = chronological_train_test_split(monthly_series, test_size=8)

    assert train.index.max() < test.index.min()
    assert set(train.index).isdisjoint(test.index)


def test_backtest_only_fits_on_data_prior_to_each_target(
    monthly_series: pd.Series,
) -> None:
    model = RecordingNaive()
    result = run_backtest(
        monthly_series,
        models={"naive": model},
        test_size=6,
        min_train_observations=24,
    )

    test_dates = result.predictions["date"].tolist()
    assert len(model.histories) == 6
    assert result.predictions["origin"].lt(result.predictions["date"]).all()
    for history, target in zip(model.histories, test_dates):
        assert history.index.max() < target
        assert len(history) < len(monthly_series)
        assert target not in history.index
    lengths = [len(history) for history in model.histories]
    assert lengths == sorted(lengths)
    assert lengths[-1] == lengths[0] + 5


def test_backtest_never_presents_invalid_prediction(monthly_series: pd.Series) -> None:
    with pytest.raises(BacktestError, match="previsão inválida"):
        run_backtest(
            monthly_series,
            models={"broken": BrokenForecaster()},
            test_size=3,
            min_train_observations=24,
        )
