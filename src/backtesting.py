"""Backtesting temporal com janela expansiva e previsão do próximo mês."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.features import (
    chronological_train_test_split,
    ensure_monthly_series,
    next_month,
)
from src.models import BaseForecaster, validate_models

DEFAULT_MIN_TRAIN_OBSERVATIONS = 36


class BacktestError(RuntimeError):
    """Falha durante o backtesting ou a previsão final."""


@dataclass(frozen=True)
class BacktestResult:
    """Resultados do backtest um passo à frente."""

    predictions: pd.DataFrame
    metrics: pd.DataFrame
    initial_train_size: int
    initial_train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    test_size: int


@dataclass(frozen=True)
class ForecastResult:
    """Previsões do mês seguinte, geradas com todo o histórico disponível."""

    forecasts: pd.DataFrame
    target_date: pd.Timestamp
    history_end: pd.Timestamp
    observations_used: int


def _check_finite_prediction(value: float, model_label: str, context: str) -> float:
    """Garante que uma previsão não é NaN/infinita."""
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise BacktestError(
            f"O modelo {model_label} retornou uma previsão inválida em {context}."
        )
    return float(value)


def _fit_and_predict(model: BaseForecaster, history: pd.Series, context: str) -> float:
    """Ajusta um modelo no histórico e gera uma previsão, com erro contextual."""
    try:
        model.fit(history)
        prediction = model.predict_next()
    except Exception as exc:
        raise BacktestError(
            f"O modelo {model.label} falhou em {context}. Detalhe: {exc}"
        ) from exc
    return _check_finite_prediction(prediction, model.label, context)


def calculate_metrics(predictions: pd.DataFrame) -> pd.DataFrame:
    """Calcula MAE e RMSE por modelo a partir das previsões do backtest."""
    required = {"model", "model_label", "actual", "forecast"}
    if not required.issubset(predictions.columns) or predictions.empty:
        raise BacktestError("Não há previsões válidas para calcular as métricas.")
    if not np.isfinite(predictions[["actual", "forecast"]].to_numpy(dtype=float)).all():
        raise BacktestError("Métricas exigem observações e previsões finitas.")
    for column in ("horizon", "window", "target", "information_mode"):
        if column in predictions and predictions[column].nunique(dropna=False) > 1:
            raise BacktestError(f"Separe {column} antes de calcular as métricas.")

    records: list[dict[str, object]] = []
    for model_key, group in predictions.groupby("model", sort=False):
        errors = group["forecast"].to_numpy(dtype=float) - group["actual"].to_numpy(
            dtype=float
        )
        records.append(
            {
                "model": model_key,
                "model_label": group["model_label"].iloc[0],
                "mae": float(np.mean(np.abs(errors))),
                "rmse": float(np.sqrt(np.mean(np.square(errors)))),
                "n": len(group),
            }
        )
    return (
        pd.DataFrame(records).sort_values("mae", ascending=True).reset_index(drop=True)
    )


def run_backtest(
    series: pd.Series,
    models: Mapping[str, BaseForecaster],
    test_size: int = 12,
    min_train_observations: int = DEFAULT_MIN_TRAIN_OBSERVATIONS,
) -> BacktestResult:
    """Executa backtesting de um passo com janela expansiva.

    Para cada mês do bloco de teste, todos os modelos são reajustados apenas
    com as observações anteriores àquele mês. O conjunto de treino cresce a
    cada origem. Nenhum valor do mês-alvo é usado para gerar sua previsão.
    """
    validate_models(models)
    if isinstance(test_size, bool) or not isinstance(test_size, int) or test_size < 1:
        raise BacktestError("test_size deve ser um inteiro positivo.")
    if (
        isinstance(min_train_observations, bool)
        or not isinstance(min_train_observations, int)
        or min_train_observations < 1
    ):
        raise BacktestError("min_train_observations deve ser um inteiro positivo.")

    try:
        normalized = ensure_monthly_series(series)
        train, test = chronological_train_test_split(
            normalized,
            test_size=test_size,
            min_train_observations=min_train_observations,
        )
    except Exception as exc:
        raise BacktestError(f"Não foi possível preparar o backtest: {exc}") from exc

    required_history = max(
        [min_train_observations] + [model.min_observations for model in models.values()]
    )
    if len(train) < required_history:
        raise BacktestError(
            f"O primeiro treino teria {len(train)} observações, mas são necessárias "
            f"ao menos {required_history}. Amplie o intervalo histórico ou reduza o teste."
        )

    records: list[dict[str, object]] = []
    for target_date, actual in test.items():
        history = normalized.loc[normalized.index < target_date]
        if history.empty:
            raise BacktestError(f"Não há histórico anterior a {target_date:%m/%Y}.")
        origin = history.index[-1]
        if not origin < target_date:
            raise BacktestError(
                f"Vazamento temporal detectado: origem {origin:%m/%Y} não antecede o alvo."
            )

        for model_key, model in models.items():
            context = f"origem {origin:%m/%Y} (alvo {target_date:%m/%Y})"
            prediction = _fit_and_predict(model, history, context)
            records.append(
                {
                    "date": target_date,
                    "origin": origin,
                    "model": model_key,
                    "model_label": model.label,
                    "forecast": prediction,
                    "actual": float(actual),
                    "error": prediction - float(actual),
                    "abs_error": abs(prediction - float(actual)),
                    "history_size": len(history),
                }
            )

    predictions = pd.DataFrame(records)
    if predictions.empty:
        raise BacktestError("O backtest não gerou previsões.")
    if not (predictions["origin"] < predictions["date"]).all():
        raise BacktestError("Vazamento temporal detectado nas previsões do backtest.")

    metrics = calculate_metrics(predictions)
    return BacktestResult(
        predictions=predictions,
        metrics=metrics,
        initial_train_size=len(train),
        initial_train_end=train.index[-1],
        test_start=test.index[0],
        test_end=test.index[-1],
        test_size=int(test_size),
    )


def forecast_next_month(
    series: pd.Series,
    models: Mapping[str, BaseForecaster],
) -> ForecastResult:
    """Gera previsões para o primeiro mês após o fim da série.

    Os modelos são reajustados em todo o histórico disponível. O resultado
    contém apenas previsões, nunca valores observados para o mês-alvo.
    """
    validate_models(models)
    required = max(model.min_observations for model in models.values())
    try:
        normalized = ensure_monthly_series(series, min_observations=required)
    except Exception as exc:
        raise BacktestError(
            f"Não foi possível preparar a previsão final: {exc}"
        ) from exc

    target_date = next_month(normalized.index[-1])
    records: list[dict[str, object]] = []
    for model_key, model in models.items():
        context = f"previsão de {target_date:%m/%Y}"
        prediction = _fit_and_predict(model, normalized, context)
        records.append(
            {
                "target_date": target_date,
                "model": model_key,
                "model_label": model.label,
                "forecast": prediction,
                "last_observation": normalized.index[-1],
            }
        )

    forecasts = pd.DataFrame(records)
    return ForecastResult(
        forecasts=forecasts,
        target_date=target_date,
        history_end=normalized.index[-1],
        observations_used=len(normalized),
    )
