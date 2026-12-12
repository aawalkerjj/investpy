# Copyright 2018-2021 Alvaro Bartolome, alvarobartt @ GitHub
# See LICENSE for details.

"""Historical data from ``api.investing.com``, shared by every product module."""

from datetime import date, datetime, timedelta
from typing import Any, Dict, List

from . import http
from .extra import random_user_agent

URL = "https://api.investing.com/api/financialdata/historical/{}"

# The endpoint returns at most about 5,000 rows and drops the rest without an error.
CHUNK_DAYS = 3650  # under the limit even for a product that trades every day
ROW_LIMIT = 4900  # an answer this long may be cut, so split its range

RECENT_DAYS = 30


def _number(value: str) -> float:
    return float(value.replace(",", ""))


def _parse(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "Date": datetime.strptime(row["rowDateTimestamp"][:10], "%Y-%m-%d"),
        "Open": _number(row["last_open"]),
        "High": _number(row["last_max"]),
        "Low": _number(row["last_min"]),
        "Close": _number(row["last_close"]),
        "Volume": int(row.get("volumeRaw") or 0),
        "Change Pct": _number(str(row.get("change_precent") or 0)),
    }


def _request(id_: int, start: date, end: date, interval: str) -> List[Dict[str, Any]]:
    response = http.get(
        URL.format(int(id_)),
        params={
            "start-date": start.strftime("%Y-%m-%d"),
            "end-date": end.strftime("%Y-%m-%d"),
            "time-frame": interval.capitalize(),
            "add-missing-rows": "false",
        },
        headers={
            "User-Agent": random_user_agent(),
            "Accept": "application/json",
            "domain-id": "www",
        },
    )

    if response.status_code != 200:
        raise ConnectionError(
            "ERR#0015: error " + str(response.status_code) + ", try again later."
        )

    try:
        # "data" is null, not an empty list, when the range holds nothing
        rows = [_parse(row) for row in response.json()["data"] or []]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeError("ERR#0004: data retrieval error while scraping.")

    if len(rows) >= ROW_LIMIT:
        middle = start + (end - start) / 2
        if middle >= end:
            raise RuntimeError("ERR#0004: data retrieval error while scraping.")
        return _request(id_, start, middle, interval) + _request(
            id_, middle + timedelta(days=1), end, interval
        )

    return rows


def fetch(
    id_: int, start: date, end: date, interval: str = "Daily"
) -> List[Dict[str, Any]]:
    """Rows from ``start`` to ``end``, newest first; empty when there is no data.

    Only daily ranges are split into chunks: a split would cut a week or a month in two, and
    those series are far below the row limit.
    """
    ranges = []
    if interval.lower() == "daily":
        while (end - start).days > CHUNK_DAYS:
            ranges.append((start, start + timedelta(days=CHUNK_DAYS)))
            start += timedelta(days=CHUNK_DAYS + 1)
    ranges.append((start, end))

    rows = {}
    for first, last in ranges:
        for row in _request(id_, first, last, interval):
            rows[row["Date"]] = row

    return [rows[day] for day in sorted(rows, reverse=True)]


def fetch_recent(id_: int, interval: str = "Daily") -> List[Dict[str, Any]]:
    """The last :obj:`RECENT_DAYS` days of rows, newest first."""
    today = datetime.today()
    return fetch(id_, today - timedelta(days=RECENT_DAYS), today, interval)
