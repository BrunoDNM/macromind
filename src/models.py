"""Modelos de previsão um mês à frente para a inflação mensal.

Os três modelos são deliberadamente enxutos:

* ingênuo: repete o último IPCA observado;
* Ridge: regressão linear regularizada com defasagens da própria série;
* ARIMA: modelo autoregressivo integrado de média móvel via statsmodels.

Todos recebem apenas o histórico disponível até a origem da previsão.
"""

from __future__ import annotations

import logging
import warnings
from abc import ABC, abstractmethod
from collections.abc import Mapping

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.arima.model import ARIMA

from src.features import (
    SeriesValidationError,
    build_lag_features,
    ensure_monthly_series,
    latest_lag_features,
)

MIN_MODEL_OBSERVATIONS = 36
RIDGE_LAGS = 12
ARIMA_ORDER = (1, 1, 1)


class ModelError(RuntimeError):
    """Falha ao treinar ou gerar uma previsão."""


class BaseForecaster(ABC):
    """Contrato comum dos modelos de previsão um passo à frente."""

    key: str
    label: str
    min_observations: int

    def __init__(self) -> None:
        self._is_fitted = False

    @abstractmethod
    def fit(self, history: pd.Series) -> BaseForecaster:
        """Ajusta o modelo usando apenas o histórico informado."""

    @abstractmethod
    def predict_next(self) -> float:
        """Prevê o próximo mês após o fim do histórico de treino."""

    def forecast_next(self, history: pd.Series) -> float:
        """Ajusta o modelo e retorna a previsão de um passo à frente."""
        self.fit(history)
        return self.predict_next()

    def _check_fitted(self) -> None:
        if not self._is_fitted:
            raise ModelError(
                f"O modelo {self.label} precisa ser ajustado antes da previsão."
            )


class NaiveForecaster(BaseForecaster):
    """Previsão ingênua: o próximo mês repete o último valor observado."""

    key = "naive"
    label = "Ingênuo (último valor)"
    min_observations = 1

    def __init__(self) -> None:
        super().__init__()
        self._last_value: float | None = None

    def fit(self, history: pd.Series) -> NaiveForecaster:
        normalized = ensure_monthly_series(
            history, min_observations=self.min_observations
        )
        self._last_value = float(normalized.iloc[-1])
        self._is_fitted = True
        return self

    def predict_next(self) -> float:
        self._check_fitted()
        if self._last_value is None:
            raise ModelError("O modelo ingênuo não possui histórico válido.")
        return self._last_value


class RidgeForecaster(BaseForecaster):
    """Ridge com defasagens da série, padronização e regularização L2."""

    key = "ridge"
    label = f"Ridge ({RIDGE_LAGS} defasagens)"

    def __init__(self, n_lags: int = RIDGE_LAGS, alpha: float = 1.0) -> None:
        super().__init__()
        if isinstance(n_lags, bool) or not isinstance(n_lags, int) or n_lags < 1:
            raise ValueError("n_lags deve ser um inteiro positivo.")
        if alpha <= 0:
            raise ValueError("alpha deve ser positivo.")
        self.n_lags = n_lags
        self.alpha = float(alpha)
        self.min_observations = max(MIN_MODEL_OBSERVATIONS, n_lags + 12)
        self._pipeline: Pipeline | None = None
        self._last_history: pd.Series | None = None

    def fit(self, history: pd.Series) -> RidgeForecaster:
        normalized = ensure_monthly_series(
            history,
            min_observations=self.min_observations,
        )
        X, y = build_lag_features(normalized, n_lags=self.n_lags)
        pipeline = Pipeline(
            steps=[
                ("scaler", StandardScaler()),
                ("ridge", Ridge(alpha=self.alpha)),
            ]
        )
        try:
            pipeline.fit(X, y)
        except (ValueError, TypeError) as exc:
            raise ModelError(f"Falha ao treinar o Ridge: {exc}") from exc

        self._pipeline = pipeline
        self._last_history = normalized
        self._is_fitted = True
        return self

    def predict_next(self) -> float:
        self._check_fitted()
        if self._pipeline is None or self._last_history is None:
            raise ModelError("O Ridge não foi ajustado corretamente.")
        features = latest_lag_features(self._last_history, n_lags=self.n_lags)
        try:
            prediction = float(self._pipeline.predict(features)[0])
        except (ValueError, TypeError) as exc:
            raise ModelError(f"Falha ao prever com o Ridge: {exc}") from exc
        if not np.isfinite(prediction):
            raise ModelError("O Ridge retornou uma previsão não finita.")
        return prediction


class ARIMAForecaster(BaseForecaster):
    """ARIMA univariado com intervenção sazonal omitida nesta versão."""

    key = "arima"
    label = f"ARIMA{ARIMA_ORDER}"

    def __init__(self, order: tuple[int, int, int] = ARIMA_ORDER) -> None:
        super().__init__()
        if len(order) != 3 or any(
            isinstance(part, bool) or not isinstance(part, int) or part < 0
            for part in order
        ):
            raise ValueError("order deve conter três inteiros não negativos (p, d, q).")
        self.order = order
        self.min_observations = MIN_MODEL_OBSERVATIONS
        self._result = None

    def fit(self, history: pd.Series) -> ARIMAForecaster:
        normalized = ensure_monthly_series(
            history,
            min_observations=self.min_observations,
        )
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                fitted = ARIMA(
                    normalized,
                    order=self.order,
                    trend="n",
                    enforce_stationarity=True,
                    enforce_invertibility=True,
                ).fit()
            for warning in caught:
                logging.getLogger(__name__).warning("ARIMA: %s", warning.message)
            if not fitted.mle_retvals.get("converged", False):
                raise ModelError("ARIMA não convergiu; previsão rejeitada.")
        except Exception as exc:  # statsmodels expõe várias exceções internas
            raise ModelError(f"Falha ao ajustar o ARIMA{self.order}: {exc}") from exc

        self._result = fitted
        self._is_fitted = True
        return self

    def predict_next(self) -> float:
        self._check_fitted()
        if self._result is None:
            raise ModelError("O ARIMA não foi ajustado corretamente.")
        try:
            forecast = np.asarray(self._result.forecast(steps=1), dtype=float).reshape(
                -1
            )
        except Exception as exc:
            raise ModelError(f"Falha ao prever com o ARIMA{self.order}: {exc}") from exc
        if forecast.size != 1 or not np.isfinite(forecast[0]):
            raise ModelError("O ARIMA retornou uma previsão inválida.")
        return float(forecast[0])


def create_models() -> Mapping[str, BaseForecaster]:
    """Cria uma instância nova de cada modelo, na ordem de apresentação."""
    return {
        "naive": NaiveForecaster(),
        "ridge": RidgeForecaster(),
        "arima": ARIMAForecaster(),
    }


def validate_models(models: Mapping[str, BaseForecaster]) -> None:
    """Valida o mínimo necessário em uma coleção de modelos."""
    if not models:
        raise ValueError("Pelo menos um modelo deve ser fornecido.")
    for key, model in models.items():
        if not isinstance(model, BaseForecaster):
            raise TypeError(f"O modelo '{key}' não segue a interface BaseForecaster.")


__all__ = [
    "ARIMA_ORDER",
    "MIN_MODEL_OBSERVATIONS",
    "RIDGE_LAGS",
    "ARIMAForecaster",
    "BaseForecaster",
    "ModelError",
    "NaiveForecaster",
    "RidgeForecaster",
    "SeriesValidationError",
    "create_models",
    "validate_models",
]
