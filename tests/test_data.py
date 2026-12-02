"""Testes de coleta, padronização, CSV e cache local."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import requests

from src.data import (
    ApiError,
    DataFormatError,
    DataUnavailableError,
    fetch_ipca_series,
    import_csv_to_database,
    load_ipca_data,
    normalize_ipca_frame,
    parse_month,
    read_ipca_csv,
)
from src.database import load_series


def _api_frame(n: int = 12) -> pd.DataFrame:
    dates = pd.date_range("2023-01-01", periods=n, freq="MS")
    return pd.DataFrame(
        {
            "date": dates.strftime("%d/%m/%Y"),
            "ipca": [f"{0.1 + i / 100:.2f}".replace(".", ",") for i in range(n)],
        }
    )


class FakeResponse:
    def __init__(self, payload: object) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> object:
        return self._payload


class FakeSession:
    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.calls: list[dict[str, object]] = []

    def get(self, url: str, **kwargs: object) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        return FakeResponse(self.payload)


class FailingSession:
    def get(self, url: str, **kwargs: object) -> FakeResponse:
        raise requests.ConnectionError("sem rede")


def test_parse_month_supports_common_formats() -> None:
    expected = pd.Timestamp("2024-03-01")
    for value in ("01/03/2024", "2024-03-01", "03/2024", "2024-03", "202403"):
        assert parse_month(value) == expected
    assert pd.isna(parse_month("data inválida"))


def test_normalize_ipca_frame_sorts_and_parses_brazilian_values() -> None:
    frame = pd.DataFrame(
        {
            "Data": ["01/03/2024", "01/01/2024", "01/02/2024"],
            "IPCA (%)": ["0,30", "-0,10", "1,20"],
        }
    )

    normalized = normalize_ipca_frame(frame, min_observations=3)

    assert normalized["date"].tolist() == [
        pd.Timestamp("2024-01-01"),
        pd.Timestamp("2024-02-01"),
        pd.Timestamp("2024-03-01"),
    ]
    assert normalized["ipca"].tolist() == pytest.approx([-0.10, 1.20, 0.30])


def test_normalize_ipca_frame_rejects_gaps_and_required_columns() -> None:
    gap = pd.DataFrame(
        {
            "data": ["01/01/2024", "01/03/2024"],
            "ipca": [0.1, 0.2],
        }
    )
    with pytest.raises(DataFormatError, match="lacunas"):
        normalize_ipca_frame(gap)

    missing = pd.DataFrame({"data": ["01/01/2024"], "outra": [0.1]})
    with pytest.raises(DataFormatError, match="inflação"):
        normalize_ipca_frame(missing)


def test_read_csv_with_semicolon_and_decimal_comma(tmp_path: Path) -> None:
    path = tmp_path / "ipca.csv"
    pd.DataFrame(
        {
            "data": pd.date_range("2023-01-01", periods=6, freq="MS").strftime("%Y-%m"),
            "ipca": ["0,10", "0,20", "0,30", "0,40", "0,50", "0,60"],
        }
    ).to_csv(path, sep=";", index=False)

    loaded = read_ipca_csv(path, min_observations=6)

    assert len(loaded) == 6
    assert loaded["ipca"].iloc[-1] == pytest.approx(0.60)


def test_read_csv_missing_file() -> None:
    with pytest.raises(DataFormatError, match="não encontrado"):
        read_ipca_csv("/caminho/que/nao/existe.csv")


def test_fetch_ipca_series_parses_api_payload() -> None:
    api_payload = (
        _api_frame(6)
        .rename(columns={"date": "data", "ipca": "valor"})
        .to_dict(orient="records")
    )
    session = FakeSession(api_payload)

    data = fetch_ipca_series(session=session)  # type: ignore[arg-type]

    assert len(data) == 6
    assert data.columns.tolist() == ["date", "ipca"]
    assert data["date"].is_monotonic_increasing
    assert session.calls[0]["url"].endswith("bcdata.sgs.433/dados")
    assert session.calls[0]["params"]["formato"] == "json"


def test_fetch_ipca_series_handles_api_errors() -> None:
    with pytest.raises(ApiError, match="erro"):
        fetch_ipca_series(session=FakeSession({"message": "série inválida"}))  # type: ignore[arg-type]

    with pytest.raises(ApiError, match="não retornou"):
        fetch_ipca_series(session=FakeSession([]))  # type: ignore[arg-type]

    with pytest.raises(ApiError, match="API do Banco Central"):
        fetch_ipca_series(session=FailingSession())  # type: ignore[arg-type]


def test_cache_avoids_unnecessary_downloads(tmp_path: Path) -> None:
    calls = 0

    def fetcher() -> pd.DataFrame:
        nonlocal calls
        calls += 1
        return _api_frame(24)

    db_path = tmp_path / "cache.db"
    first = load_ipca_data(db_path=db_path, fetcher=fetcher)
    second = load_ipca_data(db_path=db_path, fetcher=fetcher)

    assert calls == 1
    assert first.from_cache is False
    assert second.from_cache is True
    assert len(second.data) == 24

    load_ipca_data(db_path=db_path, force_refresh=True, fetcher=fetcher)
    assert calls == 2


def test_cache_fallback_when_api_fails(tmp_path: Path) -> None:
    db_path = tmp_path / "cache.db"
    load_ipca_data(db_path=db_path, fetcher=lambda: _api_frame(12))

    def failing_fetcher() -> pd.DataFrame:
        raise ApiError("indisponível")

    result = load_ipca_data(
        db_path=db_path, force_refresh=True, fetcher=failing_fetcher
    )

    assert result.from_cache is True
    assert result.warning is not None
    assert "indisponível" in result.warning
    assert len(load_series(db_path)) == 12


def test_no_data_and_api_failure_raises_clear_error(tmp_path: Path) -> None:
    def failing_fetcher() -> pd.DataFrame:
        raise ApiError("indisponível")

    with pytest.raises(DataUnavailableError, match="Importe um CSV"):
        load_ipca_data(db_path=tmp_path / "empty.db", fetcher=failing_fetcher)


def test_import_csv_updates_database_and_preserves_source(tmp_path: Path) -> None:
    path = tmp_path / "dados.csv"
    pd.DataFrame(
        {
            "data": pd.date_range("2022-01-01", periods=12, freq="MS").strftime(
                "%Y-%m-%d"
            ),
            "ipca": [0.1] * 12,
        }
    ).to_csv(path, index=False)

    result = import_csv_to_database(path, db_path=tmp_path / "local.db")
    local = load_series(tmp_path / "local.db")

    assert len(result.data) == 12
    assert len(local) == 12
    assert result.source.startswith("CSV importado")
