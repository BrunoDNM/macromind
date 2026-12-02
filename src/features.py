"""Validação da série e criação de defasagens sem vazamento temporal.

Todas as defasagens usam somente meses anteriores ao alvo. O alvo de uma linha
com data ``t`` é o IPCA de ``t``; as features são os IPCA de ``t-1`` até
``t-n_lags``. Nenhuma operação usa valores posteriores ao alvo.
"""

from __future__ import annotations

import math

import pandas as pd


class SeriesValidationError(ValueError):
    """A série não atende aos requisitos de uma série mensal modelável."""


def _validate_positive_integer(value: int, name: str) -> int:
    """Valida e converte um parâmetro inteiro positivo."""
    if isinstance(value, bool) or not isinstance(value, (int,)) or value < 1:
        raise ValueError(f"{name} deve ser um inteiro positivo.")
    return int(value)


def ensure_monthly_series(
    series: pd.Series,
    min_observations: int = 1,
    require_contiguous: bool = True,
) -> pd.Series:
    """Valida e normaliza uma série mensal indexada por data.

    - converte o índice para o primeiro dia do mês;
    - ordena cronologicamente;
    - exige valores numéricos finitos e datas únicas;
    - por padrão, rejeita lacunas mensais em vez de imputá-las.

    Não remove outliers e não preenche observações ausentes.
    """
    min_observations = _validate_positive_integer(min_observations, "min_observations")
    if not isinstance(series, pd.Series):
        raise SeriesValidationError("A série deve ser um pandas.Series.")
    if series.empty:
        raise SeriesValidationError("A série está vazia.")

    try:
        index = pd.DatetimeIndex(pd.to_datetime(series.index, errors="raise"))
    except (TypeError, ValueError) as exc:
        raise SeriesValidationError(
            "O índice da série deve conter datas válidas."
        ) from exc

    if index.tz is not None:
        index = index.tz_localize(None)
    if index.isna().any():
        raise SeriesValidationError("O índice da série contém datas ausentes.")
    index = index.to_period("M").to_timestamp()

    values = pd.to_numeric(pd.Series(series.to_numpy(), index=index), errors="coerce")
    if values.isna().any():
        raise SeriesValidationError("A série contém valores ausentes ou não numéricos.")
    if not values.map(math.isfinite).all():
        raise SeriesValidationError("A série contém valores infinitos.")
    if values.index.has_duplicates:
        duplicated = (
            values.index[values.index.duplicated()].strftime("%m/%Y").unique().tolist()
        )
        raise SeriesValidationError(
            "Há mais de uma observação para o mesmo mês: " + ", ".join(duplicated[:5])
        )

    values = values.astype(float).sort_index()
    if require_contiguous:
        expected = pd.date_range(values.index.min(), values.index.max(), freq="MS")
        missing = expected.difference(values.index)
        if len(missing) > 0:
            examples = ", ".join(missing[:5].strftime("%m/%Y"))
            suffix = "..." if len(missing) > 5 else ""
            raise SeriesValidationError(
                "A série mensal possui lacunas. Exemplos ausentes: "
                f"{examples}{suffix}. Importe uma série mensal contínua; "
                "valores não serão imputados."
            )

    if len(values) < min_observations:
        raise SeriesValidationError(
            f"São necessárias ao menos {min_observations} observações; "
            f"a série possui {len(values)}."
        )

    values.name = series.name or "ipca"
    return values


def next_month(timestamp: pd.Timestamp | str) -> pd.Timestamp:
    """Retorna o primeiro dia do mês seguinte ao timestamp informado."""
    current = pd.Timestamp(timestamp).to_period("M")
    return (current + 1).to_timestamp()


def build_lag_features(
    series: pd.Series, n_lags: int
) -> tuple[pd.DataFrame, pd.Series]:
    """Constrói features defasadas e alvos para previsão um passo à frente.

    Retorna ``(X, y)`` indexados pela data do alvo. Para uma linha com índice
    ``t``, ``X`` contém somente valores de meses anteriores a ``t``.
    """
    n_lags = _validate_positive_integer(n_lags, "n_lags")
    normalized = ensure_monthly_series(series, min_observations=n_lags + 1)

    frame = pd.DataFrame({"ipca": normalized})
    for lag in range(1, n_lags + 1):
        frame[f"lag_{lag}"] = frame["ipca"].shift(lag)
    frame = frame.dropna()

    feature_columns = [f"lag_{lag}" for lag in range(1, n_lags + 1)]
    X = frame.loc[:, feature_columns].copy()
    y = frame["ipca"].copy()
    X.index.name = "date"
    y.index.name = "date"
    return X, y


def latest_lag_features(series: pd.Series, n_lags: int) -> pd.DataFrame:
    """Cria a linha de features para prever o mês seguinte ao fim da série.

    O índice da linha retornada é a data do mês que será previsto.
    """
    n_lags = _validate_positive_integer(n_lags, "n_lags")
    normalized = ensure_monthly_series(series, min_observations=n_lags + 1)
    row = {f"lag_{lag}": float(normalized.iloc[-lag]) for lag in range(1, n_lags + 1)}
    index = pd.DatetimeIndex([next_month(normalized.index[-1])], name="date")
    return pd.DataFrame([row], index=index, columns=list(row))


def chronological_train_test_split(
    series: pd.Series,
    test_size: int,
    min_train_observations: int = 1,
) -> tuple[pd.Series, pd.Series]:
    """Divide a série em treino e teste, preservando a ordem temporal.

    O teste é sempre o bloco final da série. Não há embaralhamento.
    """
    test_size = _validate_positive_integer(test_size, "test_size")
    min_train_observations = _validate_positive_integer(
        min_train_observations, "min_train_observations"
    )
    normalized = ensure_monthly_series(series, min_observations=test_size + 1)

    train = normalized.iloc[:-test_size].copy()
    test = normalized.iloc[-test_size:].copy()
    if len(train) < min_train_observations:
        raise SeriesValidationError(
            f"O treino teria {len(train)} observações, abaixo do mínimo de "
            f"{min_train_observations}. Reduza o período de teste ou amplie o intervalo."
        )
    if not train.index.max() < test.index.min():
        raise SeriesValidationError(
            "A divisão temporal é inválida: o treino não antecede o teste."
        )
    return train, test
