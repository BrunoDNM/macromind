"""Testes de armazenamento SQLite local."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.database import (
    DatabaseError,
    get_metadata,
    load_series,
    metadata_value,
    parse_utc_timestamp,
    save_series,
)


def _frame(n: int = 4) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.date_range("2024-01-01", periods=n, freq="MS"),
            "ipca": [0.1 * (i + 1) for i in range(n)],
        }
    )


def test_save_and_load_series(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    data = _frame()

    save_series(
        data.sort_values("date", ascending=False), source="teste", db_path=db_path
    )
    loaded = load_series(db_path)
    metadata = get_metadata(db_path)

    assert loaded["date"].is_monotonic_increasing
    assert loaded["ipca"].tolist() == pytest.approx(data["ipca"].tolist())
    assert metadata["source"] == "teste"
    assert metadata["row_count"] == "4"
    assert metadata_value(metadata, "last_observation") == "2024-04-01"
    assert parse_utc_timestamp(metadata["last_refresh_utc"]) is not None


def test_save_series_replaces_previous_dataset(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    save_series(_frame(5), source="primeira", db_path=db_path)
    save_series(_frame(2), source="segunda", db_path=db_path)

    loaded = load_series(db_path)
    assert len(loaded) == 2
    assert get_metadata(db_path)["source"] == "segunda"


def test_empty_database_returns_expected_columns(tmp_path: Path) -> None:
    loaded = load_series(tmp_path / "empty.db")
    assert loaded.empty
    assert loaded.columns.tolist() == ["date", "ipca"]


def test_save_rejects_duplicate_months(tmp_path: Path) -> None:
    data = _frame(2)
    data.loc[1, "date"] = data.loc[0, "date"]
    with pytest.raises(DatabaseError, match="mesmo mês"):
        save_series(data, source="teste", db_path=tmp_path / "test.db")


@pytest.mark.parametrize("bad", [float("inf"), float("nan")])
def test_save_rejects_nonfinite(tmp_path, bad):
    data = _frame(2)
    data.loc[0, "ipca"] = bad
    with pytest.raises(DatabaseError):
        save_series(data, source="teste", db_path=tmp_path / "test.db")


def test_save_rejects_monthly_gap(tmp_path):
    with pytest.raises(DatabaseError, match="lacunas"):
        save_series(
            _frame(3).iloc[[0, 2]], source="teste", db_path=tmp_path / "test.db"
        )
