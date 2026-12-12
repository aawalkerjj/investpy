# Copyright 2018-2021 Alvaro Bartolome, alvarobartt @ GitHub
# See LICENSE for details.

"""Offline tests of the history endpoint and the instrument lookup: ``requests`` is faked."""

import json
from datetime import datetime, timedelta

import pytest

import investpy
from investpy.utils import history, http


def row(day, close="1,736.99"):
    return {
        "rowDateTimestamp": day.strftime("%Y-%m-%dT00:00:00Z"),
        "last_close": close,
        "last_open": "1,700.00",
        "last_max": "1,800.00",
        "last_min": "1,600.00",
        "volume": "140.17M",
        "volumeRaw": 140170000,
        "change_precent": "-0.06",
    }


class Response:
    def __init__(self, status_code=200, body=None, text=None):
        self.status_code = status_code
        self.text = json.dumps(body) if text is None else text

    def json(self):
        return json.loads(self.text)


@pytest.fixture
def server(monkeypatch):
    """Set ``server.answer`` to a function of (url, params); calls are kept in ``server.calls``."""

    class Server:
        calls = []
        answer = None

    def get(url, **kwargs):
        Server.calls.append((url, kwargs))
        return Server.answer(url, kwargs.get("params"))

    monkeypatch.setattr(http.requests, "get", get)
    monkeypatch.delenv("INVESTPY_BYPASS_URL", raising=False)
    http.set_bypass(None)
    return Server


def days_between(params):
    start = datetime.strptime(params["start-date"], "%Y-%m-%d")
    end = datetime.strptime(params["end-date"], "%Y-%m-%d")
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def every_day(limit=5000):
    """A product that trades daily, behind an endpoint that silently keeps the oldest rows."""

    def answer(url, params):
        rows = [row(day) for day in days_between(params)[:limit]]
        return Response(body={"data": rows[::-1] or None})

    return answer


def test_rows_are_parsed(server):
    server.answer = lambda url, params: Response(
        body={"data": [row(datetime(2025, 3, 31))]}
    )

    result = history.fetch(1160931, datetime(2025, 3, 1), datetime(2025, 3, 31))

    assert result == [
        {
            "Date": datetime(2025, 3, 31),
            "Open": 1700.0,
            "High": 1800.0,
            "Low": 1600.0,
            "Close": 1736.99,
            "Volume": 140170000,
            "Change Pct": -0.06,
        }
    ]
    url, kwargs = server.calls[0]
    assert url == "https://api.investing.com/api/financialdata/historical/1160931"
    assert kwargs["headers"]["domain-id"] == "www"
    assert kwargs["params"]["time-frame"] == "Daily"


@pytest.mark.parametrize("start", [datetime(1985, 1, 1), datetime(1988, 2, 29)])
def test_long_daily_range_keeps_every_day(server, start):
    server.answer = every_day()
    end = datetime(2026, 12, 11)

    result = history.fetch(1, start, end)

    assert len(result) == (end - start).days + 1
    assert result[0]["Date"] == end and result[-1]["Date"] == start
    assert len(server.calls) > 1


def test_full_answer_is_split(server, monkeypatch):
    monkeypatch.setattr(history, "ROW_LIMIT", 100)
    server.answer = every_day(limit=100)

    result = history.fetch(1, datetime(2025, 1, 1), datetime(2025, 12, 31))

    assert len(result) == 365


@pytest.mark.parametrize("interval", ["Weekly", "Monthly"])
def test_weeks_and_months_are_one_request(server, interval):
    server.answer = lambda url, params: Response(body={"data": None})

    assert history.fetch(1, datetime(1985, 1, 1), datetime(2026, 1, 1), interval) == []
    assert len(server.calls) == 1


def test_empty_last_chunk_is_not_an_error(server):
    server.answer = lambda url, params: Response(
        body={
            "data": [row(datetime(2000, 1, 3))]
            if params["start-date"] == "1990-01-01"
            else None
        }
    )

    result = history.fetch(1, datetime(1990, 1, 1), datetime(2026, 1, 1))

    assert [r["Date"] for r in result] == [datetime(2000, 1, 3)]


@pytest.mark.parametrize(
    "response, error",
    [
        (Response(status_code=500, body={}), ConnectionError),
        (Response(text="<html>"), RuntimeError),
        (Response(body={"data": [{}]}), RuntimeError),
    ],
)
def test_bad_answers(server, response, error):
    server.answer = lambda url, params: response

    with pytest.raises(error):
        history.fetch(1, datetime(2025, 1, 1), datetime(2025, 2, 1))


def test_index_function_keeps_columns_and_order(server):
    server.answer = lambda url, params: Response(
        body={"data": [row(datetime(2025, 1, 3)), row(datetime(2025, 1, 2))]}
    )
    arguments = dict(
        index="Nasdaq 100",
        country="united states",
        from_date="01/01/2025",
        to_date="31/01/2025",
    )

    frame = investpy.get_index_historical_data(**arguments)
    assert list(frame.columns) == [
        "Open",
        "High",
        "Low",
        "Close",
        "Volume",
        "Currency",
    ]
    assert frame.index.name == "Date" and frame.index.is_monotonic_increasing

    down = investpy.get_index_historical_data(order="desc", **arguments)
    assert down.index.is_monotonic_decreasing

    as_json = json.loads(investpy.get_index_historical_data(as_json=True, **arguments))
    assert as_json["historical"][0]["date"] == "02/01/2025"


def test_index_function_with_no_data(server):
    server.answer = lambda url, params: Response(body={"data": None})

    with pytest.raises(IndexError, match="ERR#0046"):
        investpy.get_index_recent_data(index="Nasdaq 100", country="united states")


def page(instrument):
    state = {"props": {"pageProps": {"state": {"indexStore": instrument}}}}
    return (
        '<script id="__NEXT_DATA__" type="application/json">'
        + json.dumps(state)
        + "</script>"
    )


INSTRUMENT = {
    "instrument": {
        "base": {"id": "1160931"},
        "name": {"fullName": "ICE BofA US High Yield\xa0", "symbol": "MERH0A0"},
        "price": {"currency": "USD"},
    }
}


@pytest.mark.parametrize(
    "url",
    [
        "/indices/ice-bofa-us-high-yield",
        "https://www.investing.com/indices/ice-bofa-us-high-yield-historical-data",
        "https://www.investing.com/indices/ice-bofa-us-high-yield/?x=1",
    ],
)
def test_instrument_from_page(server, url):
    server.answer = lambda url, params: Response(text=page(INSTRUMENT))

    assert investpy.get_instrument(url) == {
        "id": 1160931,
        "name": "ICE BofA US High Yield",
        "symbol": "MERH0A0",
        "currency": "USD",
    }
    assert server.calls[0][0] == (
        "https://www.investing.com/indices/ice-bofa-us-high-yield-historical-data"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/indices/x",
        "http://www.investing.com/indices/x",
        "https://www.investing.com@example.com/indices/x",
        "//example.com/indices/x",
        "/indices/../x",
        "indices/x",
        "",
    ],
)
def test_other_urls_are_refused(server, url):
    with pytest.raises(ValueError):
        investpy.get_instrument(url)
    assert server.calls == []


@pytest.mark.parametrize(
    "text",
    ["<html></html>", page({}), page({"instrument": {"base": {"id": "1; rm"}}})],
)
def test_unreadable_page(server, text):
    server.answer = lambda url, params: Response(text=text)

    with pytest.raises(RuntimeError):
        investpy.get_instrument("/indices/x")


def test_instrument_history(server):
    server.answer = lambda url, params: Response(
        body={"data": [row(datetime(2025, 3, 31))]}
    )

    frame = investpy.get_instrument_historical_data(
        1160931, "01/03/2025", "31/03/2025", currency="USD"
    )

    assert frame["Close"].tolist() == [1736.99]
    assert frame["Currency"].tolist() == ["USD"]
    with pytest.raises(ValueError):
        investpy.get_instrument_historical_data("1160931", "01/03/2025", "31/03/2025")
