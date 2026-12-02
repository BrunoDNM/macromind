"""Persistência local da série do IPCA em SQLite.

O banco guarda as observações e metadados de atualização. Ele é intencionalmente
simples: uma tabela de observações mensais e uma tabela chave-valor.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.features import SeriesValidationError, ensure_monthly_series

# Diretório data/ na raiz do projeto.
DEFAULT_DB_PATH = Path(
    os.getenv(
        "MACROMIND_CACHE_DB",
        str(Path(__file__).resolve().parent.parent / "data" / "macromind.db"),
    )
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    date TEXT PRIMARY KEY,
    value REAL NOT NULL,
    source TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class DatabaseError(RuntimeError):
    """Erro ao ler ou gravar no banco local."""


def _connect(db_path: str | Path) -> sqlite3.Connection:
    """Abre uma conexão SQLite, criando o diretório pai se necessário."""
    path = Path(db_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(path), timeout=10)
        connection.row_factory = sqlite3.Row
        return connection
    except (OSError, sqlite3.Error) as exc:
        raise DatabaseError(
            f"Não foi possível abrir o banco local em {path}: {exc}"
        ) from exc


def initialize_database(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Cria as tabelas do banco caso ainda não existam."""
    connection = _connect(db_path)
    try:
        connection.executescript(_SCHEMA)
        connection.commit()
    except sqlite3.Error as exc:
        connection.rollback()
        raise DatabaseError(f"Falha ao inicializar o banco de dados: {exc}") from exc
    finally:
        connection.close()


def save_series(
    data: pd.DataFrame,
    source: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    """Substitui a série local por um conjunto de observações mensais.

    A substituição é transacional. O formato esperado é ``date`` e ``ipca``;
    as datas são normalizadas para o primeiro dia do mês.
    """
    if not isinstance(data, pd.DataFrame) or data.empty:
        raise DatabaseError("Nenhuma observação foi fornecida para salvar.")
    if not {"date", "ipca"}.issubset(data.columns):
        raise DatabaseError(
            "O conjunto de dados deve conter as colunas 'date' e 'ipca'."
        )
    if not source or not str(source).strip():
        raise DatabaseError("A fonte dos dados deve ser informada.")

    prepared = data.loc[:, ["date", "ipca"]].copy()
    try:
        prepared["date"] = pd.to_datetime(prepared["date"], errors="raise")
        prepared["date"] = prepared["date"].dt.to_period("M").dt.to_timestamp()
        prepared["ipca"] = pd.to_numeric(prepared["ipca"], errors="raise").astype(float)
    except (ValueError, TypeError) as exc:
        raise DatabaseError(f"Observações inválidas: {exc}") from exc

    if prepared["date"].duplicated().any():
        raise DatabaseError("Há mais de uma observação para o mesmo mês.")
    if prepared["ipca"].isna().any():
        raise DatabaseError("A série contém valores ausentes.")

    try:
        validated = ensure_monthly_series(
            pd.Series(prepared["ipca"].to_numpy(), index=prepared["date"])
        )
    except (SeriesValidationError, ValueError) as exc:
        raise DatabaseError(str(exc)) from exc
    prepared = pd.DataFrame({"date": validated.index, "ipca": validated.to_numpy()})
    refreshed_at = datetime.now(UTC).isoformat(timespec="seconds")
    rows = [
        (
            row.date.strftime("%Y-%m-%d"),
            float(row.ipca),
            str(source).strip(),
            refreshed_at,
        )
        for row in prepared.itertuples(index=False)
    ]
    metadata = {
        "last_refresh_utc": refreshed_at,
        "source": str(source).strip(),
        "row_count": str(len(prepared)),
        "first_observation": prepared["date"].iloc[0].strftime("%Y-%m-%d"),
        "last_observation": prepared["date"].iloc[-1].strftime("%Y-%m-%d"),
    }

    connection = _connect(db_path)
    try:
        connection.executescript(_SCHEMA)
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM observations")
        connection.executemany(
            "INSERT INTO observations (date, value, source, updated_at) VALUES (?, ?, ?, ?)",
            rows,
        )
        connection.executemany(
            "INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)",
            list(metadata.items()),
        )
        connection.commit()
    except sqlite3.Error as exc:
        connection.rollback()
        raise DatabaseError(f"Falha ao salvar os dados localmente: {exc}") from exc
    finally:
        connection.close()


def load_series(db_path: str | Path = DEFAULT_DB_PATH) -> pd.DataFrame:
    """Lê a série local, ordenada cronologicamente.

    Retorna um DataFrame vazio (com as colunas esperadas) quando ainda não há
    observações. Nunca preenche lacunas nem inventa valores.
    """
    initialize_database(db_path)
    connection = _connect(db_path)
    try:
        frame = pd.read_sql_query(
            "SELECT date, value AS ipca FROM observations ORDER BY date",
            connection,
        )
    except (sqlite3.Error, pd.errors.DatabaseError) as exc:
        raise DatabaseError(f"Falha ao ler os dados locais: {exc}") from exc
    finally:
        connection.close()

    if frame.empty:
        return pd.DataFrame(
            {"date": pd.Series(dtype="datetime64[ns]"), "ipca": pd.Series(dtype=float)}
        )

    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame["ipca"] = pd.to_numeric(frame["ipca"], errors="coerce")
    try:
        validated = ensure_monthly_series(
            pd.Series(frame["ipca"].to_numpy(), index=frame["date"])
        )
    except (SeriesValidationError, ValueError) as exc:
        raise DatabaseError(f"Cache corrompido: {exc}") from exc
    return pd.DataFrame({"date": validated.index, "ipca": validated.to_numpy()})


def get_metadata(db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, str]:
    """Retorna os metadados de atualização do banco local."""
    initialize_database(db_path)
    connection = _connect(db_path)
    try:
        rows = connection.execute("SELECT key, value FROM metadata").fetchall()
    except sqlite3.Error as exc:
        raise DatabaseError(f"Falha ao ler os metadados locais: {exc}") from exc
    finally:
        connection.close()
    return {row["key"]: row["value"] for row in rows}


def parse_utc_timestamp(value: str | None) -> datetime | None:
    """Converte um timestamp ISO em ``datetime`` com fuso UTC."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def metadata_value(metadata: dict[str, Any], key: str) -> str | None:
    """Acesso seguro a um metadado opcional."""
    value = metadata.get(key)
    return str(value) if value is not None else None
