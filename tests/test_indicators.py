"""Official connector contracts tested with explicitly synthetic HTTP payloads."""

import json
from urllib.parse import parse_qs

import pandas as pd
import pytest

from src.indicators import collect_indicator, read_snapshot


class Response:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload
        self.content = json.dumps(payload).encode()
        self.url = "https://example.test/synthetic-http"

    def json(self):
        return self.payload

    def raise_for_status(self):
        pass


class Session:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url, **kwargs):
        self.calls.append(kwargs)
        return Response(self.pages[len(self.calls) - 1])


def focus_row(day, value, **overrides):
    return {
        "Indicador": "IPCA",
        "Suavizada": "N",
        "baseCalculo": 0,
        "Data": day,
        "Mediana": value,
        **overrides,
    }


def test_focus_filters_pagination_encoding_and_cache(tmp_path):
    first = {
        "value": [focus_row("2024-01-05", 4), focus_row("2024-01-30", 4.5)],
        "@odata.nextLink": "untrusted-link-not-followed",
    }
    second = {
        "value": [
            focus_row("2024-02-20", 5),
            focus_row("2024-02-20", 99, Indicador="IGP-M"),
        ]
    }
    session = Session([first, second])
    manifest_path = collect_indicator(
        "focus_ipca12", "2024-01-01", "2024-02-29", tmp_path, session=session
    )
    frame, info = read_snapshot(manifest_path)
    assert frame.value.tolist() == [4.5, 5]
    assert frame.release_at.isna().all()
    assert frame.available_at.eq(frame.retrieved_at).all()
    assert "%20" in session.calls[0]["params"] and "+" not in session.calls[0]["params"]
    assert parse_qs(session.calls[1]["params"])["$skip"] == ["2"]
    assert (
        collect_indicator(
            "focus_ipca12", "2024-01-01", "2024-02-29", tmp_path, session=session
        )
        == manifest_path
    )
    assert len(session.calls) == 2
    assert len(info["request_urls"]) == 2


def test_snapshot_detects_tampering_and_omits_unfinished_month(tmp_path):
    current = pd.Timestamp.now(tz="UTC").strftime("01/%m/%Y")
    session = Session(
        [[{"data": "01/01/2024", "valor": "0.4"}, {"data": current, "valor": "0.01"}]]
    )
    path = collect_indicator("selic", "2024-01-01", current, tmp_path, session=session)
    frame, info = read_snapshot(path)
    assert len(frame) == 1
    csv = tmp_path / info["csv"]
    csv.write_bytes(csv.read_bytes() + b"tampering")
    with pytest.raises(ValueError, match="hash mismatch"):
        read_snapshot(path)
