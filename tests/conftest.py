"""Fixtures com séries sintéticas usadas apenas em testes."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def monthly_series() -> pd.Series:
    """Série mensal sintética, sem qualquer relação com valores reais."""
    rng = np.random.default_rng(42)
    dates = pd.date_range("2017-01-01", periods=72, freq="MS")
    values = (
        0.35
        + 0.18 * np.sin(np.arange(len(dates)) / 3)
        + rng.normal(0, 0.08, len(dates))
    )
    return pd.Series(values, index=dates, name="ipca")
