"""Official-source snapshots. Retrieval time is evidence, reference time is not.

No connector fabricates historical release times. Collected latest-vintage data
are unavailable before retrieval in strict backtests, including Focus survey dates.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlencode

import numpy as np
import pandas as pd
import requests

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Indicator:
    key: str
    label: str
    unit: str
    frequency: str
    url: str
    documentation_url: str
    provider: str = "sgs"


def sgs(key, label, unit, code):
    return Indicator(
        key,
        label,
        unit,
        "monthly",
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados",
        f"https://www3.bcb.gov.br/sgspub/consultarvalores/consultarValoresSeries.do?method=consultarSeries&series={code}",
    )


CATALOG = {
    "ipca": sgs("ipca", "IPCA mensal", "% monthly", 433),
    "selic": sgs("selic", "Selic acumulada no mês", "% monthly", 4390),
    "fx": sgs("fx", "USD venda, média mensal", "BRL/USD", 3698),
    "ibc_br": sgs(
        "ibc_br",
        "IBC-Br sem ajuste sazonal",
        "index; base conforme metadados SGS",
        24363,
    ),
    "focus_ipca12": Indicator(
        "focus_ipca12",
        "Focus mediana IPCA próximos 12 meses, não suavizada, base 0",
        "% next 12 months",
        "daily survey; monthly last survey",
        "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoInflacao12Meses",
        "https://dadosabertos.bcb.gov.br/dataset/expectativas-mercado",
        "focus",
    ),
    "brent": Indicator(
        "brent",
        "Brent Europe (EIA via Federal Reserve FRED)",
        "USD/barrel",
        "daily; monthly mean",
        "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILBRENTEU",
        "https://fred.stlouisfed.org/series/DCOILBRENTEU",
        "fred",
    ),
}


def utc(value) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    return (
        timestamp.tz_localize("UTC")
        if timestamp.tzinfo is None
        else timestamp.tz_convert("UTC")
    )


def validate_vintages(frame: pd.DataFrame) -> pd.DataFrame:
    required = {
        "series_id",
        "reference_month",
        "value",
        "available_at",
        "retrieved_at",
        "release_at",
        "availability_basis",
        "data_kind",
        "evidence_url",
    }
    if not required.issubset(frame):
        raise ValueError(f"Missing vintage columns: {sorted(required - set(frame))}")
    out = frame.copy()
    out["reference_month"] = (
        pd.to_datetime(out.reference_month, errors="raise")
        .dt.to_period("M")
        .dt.to_timestamp()
    )
    for column in ("available_at", "retrieved_at", "release_at"):
        out[column] = pd.to_datetime(out[column], utc=True, errors="raise")
    if out[["reference_month", "available_at", "retrieved_at"]].isna().any().any():
        raise ValueError("Missing reference/availability/retrieval timestamp")
    if not np.isfinite(out.value.to_numpy(dtype=float)).all():
        raise ValueError("Nonfinite indicator")
    if not out.data_kind.isin(["real", "experimental", "simulated"]).all():
        raise ValueError("Invalid data_kind")
    if not out.availability_basis.isin(["retrieval", "documented_vintage"]).all():
        raise ValueError("Unknown availability basis")
    documented = out.availability_basis.eq("documented_vintage")
    if (
        out.loc[documented, "release_at"].isna().any()
        or out.loc[documented, "evidence_url"].fillna("").str.strip().eq("").any()
    ):
        raise ValueError("Historical vintage needs release_at and evidence_url")
    if (out.available_at < out.release_at).any():
        raise ValueError("Availability precedes release")
    retrieval = ~documented
    if (out.loc[retrieval, "available_at"] < out.loc[retrieval, "retrieved_at"]).any():
        raise ValueError("Latest snapshot cannot predate retrieval")
    if (out.available_at.dt.tz_localize(None) < out.reference_month).any():
        raise ValueError("Observation available before its reference month")
    if out.duplicated(["series_id", "reference_month", "available_at"]).any():
        raise ValueError("Ambiguous duplicate vintage")
    return out.sort_values(
        ["series_id", "reference_month", "available_at"]
    ).reset_index(drop=True)


def asof_series(vintages: pd.DataFrame, series_id: str, origin) -> pd.Series:
    return _asof_validated(validate_vintages(vintages), series_id, origin)


def _asof_validated(frame: pd.DataFrame, series_id: str, origin) -> pd.Series:
    """Select from the sorted, unambiguous output of validate_vintages."""
    eligible = frame.loc[
        (frame.series_id == series_id) & (frame.available_at <= utc(origin))
    ]
    latest = eligible.drop_duplicates("reference_month", keep="last")
    return pd.Series(
        latest.value.to_numpy(dtype=float),
        index=pd.DatetimeIndex(latest.reference_month),
        name=series_id,
    )


def collect_indicator(
    key: str,
    start: str,
    end: str,
    directory="data/snapshots",
    *,
    session=None,
    refresh=False,
) -> Path:
    """Save immutable normalized CSV + raw payload + JSON manifest; 24h cache.

    Focus Data is a survey date, deliberately NOT a release timestamp.
    """
    spec = CATALOG[key]
    start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
    if start_ts > end_ts:
        raise ValueError("start > end")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    request_id = hashlib.sha256(f"{key}|{start}|{end}".encode()).hexdigest()[:16]
    pointer = directory / f"cache-{request_id}.json"
    now = datetime.now(UTC)
    if pointer.exists() and not refresh:
        cached = json.loads(pointer.read_text())
        manifest_path = directory / cached["manifest"]
        age = (pd.Timestamp(now) - utc(cached["retrieved_at"])).total_seconds()
        if 0 <= age < 86400 and manifest_path.exists():
            return manifest_path
    client = session or requests.Session()
    params = {}
    if spec.provider == "sgs":
        params = {
            "formato": "json",
            "dataInicial": start_ts.strftime("%d/%m/%Y"),
            "dataFinal": end_ts.strftime("%d/%m/%Y"),
        }
    elif spec.provider == "focus":
        params = {
            "$format": "json",
            "$filter": f"Indicador eq 'IPCA' and Suavizada eq 'N' and baseCalculo eq 0 and Data ge '{start}' and Data le '{end}'",
            "$orderby": "Data asc",
            "$top": 10000,
        }
    # Olinda does not decode '+' as a space in OData expressions. Use %20.
    response = client.get(
        spec.url,
        params=urlencode(params, quote_via=quote)
        if spec.provider == "focus"
        else params,
        timeout=30,
    )
    request_urls = [response.url]
    if spec.provider == "focus" and response.status_code == 400:
        logger.warning(
            "Focus rejected OData filter; paging unfiltered official data and filtering locally"
        )
        params = {"$format": "json", "$orderby": "Data asc", "$top": 1000, "$skip": 0}
        response = client.get(
            spec.url, params=urlencode(params, quote_via=quote), timeout=30
        )
        request_urls = [response.url]
    response.raise_for_status()
    raw = response.content
    if spec.provider == "sgs":
        payload = response.json()
        if not isinstance(payload, list) or not payload:
            raise ValueError("SGS returned no observations")
        df = pd.DataFrame(payload).rename(
            columns={"data": "reference_month", "valor": "value"}
        )
        df["reference_month"] = pd.to_datetime(df.reference_month, format="%d/%m/%Y")
        df["value"] = pd.to_numeric(
            df.value.astype(str).str.replace(",", ".", regex=False), errors="raise"
        )
        df["reference_month"] = df.reference_month.dt.to_period("M").dt.to_timestamp()
        if df.reference_month.duplicated().any():
            raise ValueError("Duplicate monthly SGS observation")
    elif spec.provider == "focus":
        payload = response.json()
        values = list(payload["value"])
        pages = [raw]
        seen = {hashlib.sha256(raw).hexdigest()}
        page_size = params["$top"]
        for _ in range(200):
            if len(payload["value"]) < page_size and not (
                payload.get("@odata.nextLink") or payload.get("odata.nextLink")
            ):
                break
            params["$skip"] = params.get("$skip", 0) + len(payload["value"])
            page_response = client.get(
                spec.url, params=urlencode(params, quote_via=quote), timeout=30
            )
            page_response.raise_for_status()
            page_raw = page_response.content
            digest = hashlib.sha256(page_raw).hexdigest()
            if digest in seen:
                raise ValueError("Focus pagination repeated a page")
            seen.add(digest)
            pages.append(page_raw)
            request_urls.append(page_response.url)
            payload = page_response.json()
            values.extend(payload["value"])
        else:
            raise ValueError("Focus pagination limit exceeded")
        raw = b"\n".join(pages)
        df = pd.DataFrame(values)
        if df.empty:
            raise ValueError("Focus returned no observations")
        df = df.loc[
            (df.Indicador == "IPCA") & (df.Suavizada == "N") & (df.baseCalculo == 0)
        ]
        df = df.rename(columns={"Data": "survey_date", "Mediana": "value"})
        df["survey_date"] = pd.to_datetime(df.survey_date)
        if df.survey_date.duplicated().any():
            raise ValueError("Ambiguous Focus survey; check filters")
        df["reference_month"] = df.survey_date.dt.to_period("M").dt.to_timestamp()
        df = df.sort_values("survey_date").drop_duplicates(
            "reference_month", keep="last"
        )
    else:
        df = pd.read_csv(io.BytesIO(raw))
        df = df.rename(
            columns={df.columns[0]: "reference_month", "DCOILBRENTEU": "value"}
        )
        df["reference_month"] = pd.to_datetime(df.reference_month)
        df["value"] = pd.to_numeric(df.value.replace(".", np.nan), errors="raise")
        df = (
            df.set_index("reference_month")
            .value.resample("MS")
            .mean()
            .dropna()
            .reset_index()
        )
    df = df.loc[
        (df.reference_month >= start_ts.to_period("M").to_timestamp())
        & (df.reference_month <= end_ts)
    ]
    # SGS monthly Selic may already contain a partial current month as well.
    df = df.loc[
        df.reference_month
        < pd.Timestamp(now).tz_localize(None).to_period("M").to_timestamp()
    ]
    now = datetime.now(UTC)
    df = df.assign(
        series_id=key,
        available_at=now.isoformat(),
        retrieved_at=now.isoformat(),
        release_at=None,
        availability_basis="retrieval",
        data_kind="real",
        evidence_url=spec.documentation_url,
    )
    if df.empty:
        raise ValueError("No observations in requested range")
    df = validate_vintages(df)
    digest = hashlib.sha256(raw).hexdigest()
    stem = f"{key}-{now.strftime('%Y%m%dT%H%M%S%f')}-{digest[:12]}"
    csv_path = directory / f"{stem}.csv"
    raw_path = directory / f"{stem}.raw"
    raw_path.write_bytes(raw)
    df.to_csv(csv_path, index=False)
    manifest = {
        **asdict(spec),
        "retrieved_at": now.isoformat(),
        "source_last_modified": getattr(response, "headers", {}).get("Last-Modified"),
        "release_at": None,
        "request_url": response.url,
        "request_urls": request_urls,
        "request_start": start,
        "request_end": end,
        "raw_sha256": digest,
        "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "csv": csv_path.name,
        "raw": raw_path.name,
        "rows": len(df),
        "data_kind": "real",
        "availability_basis": "retrieval",
        "limitation": "No historical publication dates or vintages verified; strict availability begins at retrieval.",
    }
    manifest_path = directory / f"{stem}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    pointer.write_text(
        json.dumps({"manifest": manifest_path.name, "retrieved_at": now.isoformat()})
    )
    logger.info("collected indicator=%s rows=%d sha256=%s", key, len(df), digest)
    return manifest_path


def read_snapshot(manifest_path: str | Path):
    path = Path(manifest_path)
    metadata = json.loads(path.read_text())
    csv_path, raw_path = path.parent / metadata["csv"], path.parent / metadata["raw"]
    for file, key in ((csv_path, "csv_sha256"), (raw_path, "raw_sha256")):
        if hashlib.sha256(file.read_bytes()).hexdigest() != metadata[key]:
            raise ValueError(f"Snapshot hash mismatch: {file.name}")
    return validate_vintages(
        pd.read_csv(csv_path, float_precision="round_trip")
    ), metadata
