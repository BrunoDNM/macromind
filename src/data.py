"""Coleta, importação e cache local da série mensal do IPCA (SGS 433)."""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import IO, Any

import pandas as pd
import requests

from src.database import (
    DEFAULT_DB_PATH,
    DatabaseError,
    get_metadata,
    load_series,
    parse_utc_timestamp,
    save_series,
)
from src.features import SeriesValidationError, ensure_monthly_series

SGS_IPCA_URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados"
SGS_SOURCE = "BCB SGS 433 (API)"
DEFAULT_CACHE_TTL_HOURS = 24
DEFAULT_TIMEOUT_SECONDS = 20

_DATE_ALIASES = {
    "data",
    "date",
    "mes",
    "periodo",
    "competencia",
    "data_referencia",
    "mes_referencia",
}
_VALUE_ALIASES = {
    "ipca",
    "valor",
    "value",
    "inflacao",
    "inflacao_mensal",
    "ipca_mensal",
    "variacao",
    "variacao_mensal",
}


class DataError(RuntimeError):
    """Erro base na obtenção ou validação dos dados."""


class DataFormatError(DataError):
    """Os dados recebidos não estão em um formato mensal válido."""


class DataUnavailableError(DataError):
    """Não há dados locais nem dados disponíveis na API."""


class ApiError(DataError):
    """Falha de comunicação ou resposta inválida da API do Banco Central."""


@dataclass(frozen=True)
class DataLoadResult:
    """Dados carregados e a procedência da carga."""

    data: pd.DataFrame
    source: str
    refreshed_at: datetime | None
    from_cache: bool
    warning: str | None = None


def _column_token(name: Any) -> str:
    """Normaliza um nome de coluna para comparação (sem acentos)."""
    text = str(name).strip().lower()
    text = "".join(
        char
        for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char)
    )
    cleaned = "".join(char if char.isalnum() else "_" for char in text)
    return "_".join(part for part in cleaned.split("_") if part)


def parse_month(value: Any) -> pd.Timestamp:
    """Converte datas comuns de séries mensais para o primeiro dia do mês.

    Formatos aceitos incluem ``DD/MM/AAAA``, ``AAAA-MM-DD``, ``MM/AAAA``,
    ``AAAA-MM`` e ``AAAAMM``. Retorna ``NaT`` quando o valor é inválido.
    """
    if value is None or pd.isna(value):
        return pd.NaT
    if isinstance(value, pd.Timestamp):
        return value.to_period("M").to_timestamp()
    if isinstance(value, (datetime, date)):
        return pd.Timestamp(value).to_period("M").to_timestamp()
    if isinstance(value, (int,)) and not isinstance(value, bool):
        text = str(value)
        if len(text) == 6:
            try:
                return pd.Timestamp(f"{text[:4]}-{text[4:]}-01")
            except ValueError:
                return pd.NaT

    text = str(value).strip().replace("\u00a0", "")
    if not text:
        return pd.NaT

    explicit_formats = (
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%m/%Y",
        "%m-%Y",
        "%Y-%m",
        "%Y/%m",
        "%d/%m/%y",
        "%d-%m-%y",
    )
    for fmt in explicit_formats:
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return pd.Timestamp(parsed).to_period("M").to_timestamp()

    if len(text) == 6 and text.isdigit():
        try:
            return pd.Timestamp(f"{text[:4]}-{text[4:]}-01")
        except ValueError:
            return pd.NaT

    try:
        parsed = pd.to_datetime(text, dayfirst=True, errors="coerce")
    except (TypeError, ValueError, OverflowError):
        return pd.NaT
    if pd.isna(parsed):
        return pd.NaT
    return pd.Timestamp(parsed).to_period("M").to_timestamp()


def _parse_numeric(value: Any) -> float:
    """Converte valores numéricos, inclusive no formato brasileiro."""
    if value is None or pd.isna(value):
        return float("nan")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)

    text = str(value).strip().replace("\u00a0", "").replace("%", "")
    if not text:
        return float("nan")
    if text.startswith("(") and text.endswith(")"):
        text = f"-{text[1:-1]}"
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return float("nan")


def normalize_ipca_frame(
    frame: pd.DataFrame,
    date_col: str | None = None,
    value_col: str | None = None,
    min_observations: int = 1,
    source_label: str = "dados recebidos",
) -> pd.DataFrame:
    """Padroniza uma tabela para as colunas ``date`` e ``ipca``.

    Datas são normalizadas ao primeiro dia do mês, a série é ordenada e
    duplicidades/lacunas são rejeitadas. Não há imputação nem criação de
    observações.
    """
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise DataFormatError(f"{source_label}: nenhum registro foi encontrado.")

    columns = {_column_token(column): column for column in frame.columns}
    if date_col is None:
        date_col = next((columns[key] for key in columns if key in _DATE_ALIASES), None)
    else:
        date_col = columns.get(_column_token(date_col), date_col)
    if value_col is None:
        value_col = next(
            (columns[key] for key in columns if key in _VALUE_ALIASES), None
        )
    else:
        value_col = columns.get(_column_token(value_col), value_col)

    if date_col is None or date_col not in frame.columns:
        raise DataFormatError(
            f"{source_label}: coluna de data não encontrada. "
            "Use um cabeçalho como 'data' ou 'date'."
        )
    if value_col is None or value_col not in frame.columns:
        raise DataFormatError(
            f"{source_label}: coluna de inflação não encontrada. "
            "Use um cabeçalho como 'ipca' ou 'valor'."
        )

    dates = frame[date_col].map(parse_month)
    invalid_dates = int(dates.isna().sum())
    if invalid_dates:
        raise DataFormatError(
            f"{source_label}: {invalid_dates} data(s) inválida(s). "
            "Use, por exemplo, 01/03/2024, 2024-03-01 ou 03/2024."
        )

    values = frame[value_col].map(_parse_numeric)
    invalid_values = int(values.isna().sum())
    if invalid_values:
        raise DataFormatError(
            f"{source_label}: {invalid_values} valor(es) de inflação inválido(s). "
            "A série deve conter números, por exemplo 0,45."
        )

    try:
        monthly = ensure_monthly_series(
            pd.Series(values.to_numpy(), index=pd.DatetimeIndex(dates)),
            min_observations=min_observations,
            require_contiguous=True,
        )
    except SeriesValidationError as exc:
        raise DataFormatError(f"{source_label}: {exc}") from exc

    return pd.DataFrame(
        {"date": monthly.index, "ipca": monthly.to_numpy()}
    ).reset_index(drop=True)


def _read_csv_with_encoding(
    source: str | Path | IO[Any], encoding: str
) -> pd.DataFrame:
    """Lê um CSV com separador detectado automaticamente."""
    if hasattr(source, "seek"):
        source.seek(0)  # type: ignore[union-attr]
    return pd.read_csv(source, sep=None, engine="python", encoding=encoding)


def read_ipca_csv(
    source: str | Path | IO[Any],
    min_observations: int = 1,
) -> pd.DataFrame:
    """Lê um CSV local ou arquivo enviado com datas e IPCA mensal.

    A leitura tenta UTF-8 (com BOM) e, em seguida, Latin-1. O separador é
    detectado automaticamente. O arquivo precisa conter datas mensais
    contínuas e valores em percentual, não em fração.
    """
    if isinstance(source, (str, Path)):
        path = Path(source)
        if not path.exists():
            raise DataFormatError(f"Arquivo CSV não encontrado: {path}")
        label = path.name
    else:
        label = getattr(source, "name", "arquivo enviado")

    frame: pd.DataFrame | None = None
    errors: list[str] = []
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            frame = _read_csv_with_encoding(source, encoding)
            break
        except (UnicodeDecodeError, pd.errors.ParserError) as exc:
            errors.append(str(exc))
        except pd.errors.EmptyDataError as exc:
            raise DataFormatError(f"O CSV '{label}' está vazio.") from exc
        except OSError as exc:
            raise DataFormatError(
                f"Não foi possível ler o CSV '{label}': {exc}"
            ) from exc

    if frame is None:
        detail = errors[-1] if errors else "formato não reconhecido"
        raise DataFormatError(f"Não foi possível interpretar o CSV '{label}': {detail}")

    return normalize_ipca_frame(
        frame,
        min_observations=min_observations,
        source_label=f"CSV '{label}'",
    )


def _api_date(value: Any) -> str:
    """Formata uma data no padrão esperado pela API SGS."""
    parsed = pd.Timestamp(value)
    return parsed.strftime("%d/%m/%Y")


def fetch_ipca_series(
    start_date: Any | None = None,
    end_date: Any | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """Baixa a série 433 (IPCA mensal) da API SGS do Banco Central.

    Levanta :class:`ApiError` para falhas HTTP, JSON inválido ou resposta sem
    observações. Nunca retorna uma série sintética.
    """
    params: dict[str, str] = {"formato": "json"}
    if start_date is not None:
        params["dataInicial"] = _api_date(start_date)
    if end_date is not None:
        params["dataFinal"] = _api_date(end_date)

    client = session if session is not None else requests
    try:
        response = client.get(
            SGS_IPCA_URL,
            params=params,
            timeout=timeout,
            headers={"Accept": "application/json", "User-Agent": "MacroMind/0.1"},
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ApiError(
            "Não foi possível consultar a API do Banco Central. "
            f"Verifique a conexão e tente novamente. Detalhe: {exc}"
        ) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise ApiError(
            "A API do Banco Central retornou uma resposta que não é JSON."
        ) from exc

    if isinstance(payload, dict):
        detail = payload.get("message") or payload.get("error") or str(payload)
        raise ApiError(f"A API do Banco Central retornou um erro: {detail}")
    if not isinstance(payload, list) or not payload:
        raise ApiError("A API do Banco Central não retornou observações.")

    frame = pd.DataFrame(payload)
    try:
        return normalize_ipca_frame(
            frame,
            date_col="data",
            value_col="valor",
            min_observations=1,
            source_label="resposta da API SGS 433",
        )
    except (DataFormatError, KeyError) as exc:
        raise ApiError(f"Resposta inesperada da API do Banco Central: {exc}") from exc


def _cache_is_fresh(refreshed_at: datetime | None, ttl_hours: float) -> bool:
    """Indica se o cache está dentro da janela de validade."""
    if refreshed_at is None:
        return False
    now = datetime.now(UTC)
    age_hours = (now - refreshed_at).total_seconds() / 3600
    return 0 <= age_hours < float(ttl_hours)


def load_ipca_data(
    db_path: str | Path = DEFAULT_DB_PATH,
    force_refresh: bool = False,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    fetcher: Callable[..., pd.DataFrame] = fetch_ipca_series,
) -> DataLoadResult:
    """Carrega o IPCA do cache local e, quando necessário, atualiza via API.

    O cache é usado sem acesso à rede durante ``cache_ttl_hours``. Um CSV
    importado manualmente não é substituído automaticamente; use
    ``force_refresh=True`` para buscar a API. Se a API falhar e já houver
    cache, a série local é retornada com um aviso. Sem cache, o erro é claro
    e nenhum dado fictício é produzido.
    """
    if cache_ttl_hours <= 0:
        raise ValueError("cache_ttl_hours deve ser positivo.")

    try:
        cached = load_series(db_path)
        metadata = get_metadata(db_path)
    except DatabaseError as exc:
        raise DataUnavailableError(
            f"Falha ao acessar o armazenamento local: {exc}"
        ) from exc

    source = metadata.get("source", "Banco local")
    refreshed_at = parse_utc_timestamp(metadata.get("last_refresh_utc"))
    imported_csv = source.lower().startswith("csv")
    fresh = _cache_is_fresh(refreshed_at, cache_ttl_hours)

    if not force_refresh and not cached.empty and (fresh or imported_csv):
        return DataLoadResult(
            data=cached,
            source=source,
            refreshed_at=refreshed_at,
            from_cache=True,
        )

    try:
        downloaded = fetcher()
        downloaded = normalize_ipca_frame(
            downloaded,
            min_observations=1,
            source_label="dados da API SGS 433",
        )
        save_series(downloaded, source=SGS_SOURCE, db_path=db_path)
        updated_metadata = get_metadata(db_path)
        return DataLoadResult(
            data=downloaded,
            source=updated_metadata.get("source", SGS_SOURCE),
            refreshed_at=parse_utc_timestamp(updated_metadata.get("last_refresh_utc")),
            from_cache=False,
        )
    except Exception as exc:
        if not cached.empty:
            warning = (
                "Não foi possível atualizar os dados pela API do Banco Central. "
                "O dashboard está usando a última série armazenada localmente. "
                f"Detalhe: {exc}"
            )
            return DataLoadResult(
                data=cached,
                source=source,
                refreshed_at=refreshed_at,
                from_cache=True,
                warning=warning,
            )
        raise DataUnavailableError(
            "Não foi possível obter a série do IPCA pela API do Banco Central "
            f"e não há dados locais. Importe um CSV válido para continuar. Detalhe: {exc}"
        ) from exc


def import_csv_to_database(
    source: str | Path | IO[Any],
    db_path: str | Path = DEFAULT_DB_PATH,
    source_name: str | None = None,
) -> DataLoadResult:
    """Importa um CSV, armazena localmente e retorna a série carregada."""
    frame = read_ipca_csv(source, min_observations=1)
    if source_name is None:
        if isinstance(source, (str, Path)):
            source_name = Path(source).name
        else:
            source_name = getattr(source, "name", "arquivo.csv")
    source_label = f"CSV importado ({source_name})"
    try:
        save_series(frame, source=source_label, db_path=db_path)
        metadata = get_metadata(db_path)
    except DatabaseError as exc:
        raise DataError(f"Falha ao armazenar o CSV importado: {exc}") from exc
    return DataLoadResult(
        data=frame,
        source=source_label,
        refreshed_at=parse_utc_timestamp(metadata.get("last_refresh_utc")),
        from_cache=False,
    )
