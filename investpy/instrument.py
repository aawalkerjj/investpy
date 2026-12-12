# Copyright 2018-2021 Alvaro Bartolome, alvarobartt @ GitHub
# See LICENSE for details.

"""Instruments that are not in the resource files, looked up from their own page.

The page is untrusted: only its ``__NEXT_DATA__`` JSON is read, and only as JSON.
"""

import json
import re
from datetime import datetime
from urllib.parse import urlsplit

import pandas as pd

from .utils import http
from .utils.data import Data
from .utils.extra import random_user_agent
from .utils.history import fetch

HOST = "www.investing.com"
SUFFIX = "-historical-data"
PAGE_TIMEOUT = 240  # seconds: pages are large and slow, more so through a bypass server


def _page_url(url: str) -> str:
    """The history page of ``url``, which is a page path or a ``https://www.investing.com`` URL."""
    if not isinstance(url, str):
        raise ValueError("url must be a str: an Investing.com page URL or path.")

    parts = urlsplit(url.strip())

    if (parts.scheme or parts.netloc) and (parts.scheme, parts.netloc) != (
        "https",
        HOST,
    ):
        raise ValueError("url must be on https://" + HOST + ".")

    path = parts.path.rstrip("/")

    if not re.fullmatch(r"(/[A-Za-z0-9_()%.-]+)+", path) or ".." in path:
        raise ValueError("url must name an instrument page, like /indices/<name>.")

    if not path.endswith(SUFFIX):
        path += SUFFIX

    return "https://" + HOST + path


def get_instrument(url):
    """Look up an instrument from its Investing.com page, whether or not investpy lists it.

    Args:
        url (:obj:`str`): the page URL or path, with or without ``-historical-data``.

    Returns:
        :obj:`dict` - ``id`` (:obj:`int`), ``name``, ``symbol`` and ``currency`` of the instrument.

    Raises:
        ValueError: ``url`` is not an Investing.com instrument page.
        ConnectionError: the page could not be fetched.
        RuntimeError: the page does not hold the data in the layout of an index page.
    """
    response = http.get(
        _page_url(url),
        headers={"User-Agent": random_user_agent()},
        timeout=PAGE_TIMEOUT,
    )

    if response.status_code != 200:
        raise ConnectionError(
            "ERR#0015: error " + str(response.status_code) + ", try again later."
        )

    script = re.search(
        r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', response.text, re.S
    )

    try:
        state = json.loads(script.group(1))["props"]["pageProps"]["state"]
        # index pages use this store; other types may not, and are reported rather than guessed
        instrument = state["indexStore"]["instrument"]
        id_ = str(instrument["base"]["id"])
        if not id_.isdigit():
            raise ValueError
        return {
            "id": int(id_),
            "name": instrument["name"]["fullName"].strip(),
            "symbol": instrument["name"]["symbol"].strip(),
            "currency": instrument["price"].get("currency"),
        }
    except (AttributeError, KeyError, TypeError, ValueError):
        raise RuntimeError("ERR#0004: data retrieval error while scraping.")


def get_instrument_historical_data(
    id_,
    from_date,
    to_date,
    as_json=False,
    order="ascending",
    interval="Daily",
    currency=None,
):
    """Historical data of an instrument by its Investing.com id, as :func:`get_instrument` gives it.

    Args:
        id_ (:obj:`int`): the instrument's id.
        from_date (:obj:`str`): first date, as dd/mm/yyyy.
        to_date (:obj:`str`): last date, as dd/mm/yyyy.
        as_json (:obj:`bool`, optional): return a JSON str instead of a DataFrame.
        order (:obj:`str`, optional): ``ascending`` or ``descending``, by date.
        interval (:obj:`str`, optional): ``Daily``, ``Weekly`` or ``Monthly``.
        currency (:obj:`str`, optional): filled into the ``Currency`` column.

    Returns:
        :obj:`pandas.DataFrame` or :obj:`json`, with the columns of the index functions.

    Raises:
        ValueError: an argument is not valid.
        IndexError: there is no data in the range.
        ConnectionError, RuntimeError: the data could not be retrieved.
    """
    if not isinstance(id_, int) or isinstance(id_, bool) or id_ <= 0:
        raise ValueError("id_ must be a positive int.")

    try:
        start_date = datetime.strptime(from_date, "%d/%m/%Y")
    except (TypeError, ValueError):
        raise ValueError(
            "ERR#0011: incorrect from_date date format, it should be 'dd/mm/yyyy'."
        )

    try:
        end_date = datetime.strptime(to_date, "%d/%m/%Y")
    except (TypeError, ValueError):
        raise ValueError(
            "ERR#0012: incorrect to_date format, it should be 'dd/mm/yyyy'."
        )

    if start_date >= end_date:
        raise ValueError(
            "ERR#0032: to_date should be greater than from_date, both formatted as"
            " 'dd/mm/yyyy'."
        )

    if order not in ["ascending", "asc", "descending", "desc"]:
        raise ValueError(
            "ERR#0003: order argument can just be ascending (asc) or descending (desc),"
            " str type."
        )

    if not isinstance(interval, str) or interval.lower() not in [
        "daily",
        "weekly",
        "monthly",
    ]:
        raise ValueError(
            "ERR#0073: interval value should be a str type and it can just be either"
            " 'Daily', 'Weekly' or 'Monthly'."
        )

    rows = fetch(id_, start_date, end_date, interval)

    if not rows:
        raise IndexError("ERR#0033: information unavailable or not found.")

    result = [
        Data(
            row["Date"],
            row["Open"],
            row["High"],
            row["Low"],
            row["Close"],
            row["Volume"],
            currency,
            None,
        )
        for row in rows
    ]

    if order in ["ascending", "asc"]:
        result = result[::-1]

    if as_json:
        return json.dumps(
            {"id": id_, "historical": [value.index_as_json() for value in result]}
        )

    df = pd.DataFrame.from_records([value.index_to_dict() for value in result])
    df.set_index("Date", inplace=True)

    return df
