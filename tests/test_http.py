# Copyright 2018-2021 Alvaro Bartolome, alvarobartt @ GitHub
# See LICENSE for details.

"""Offline tests of the optional Cloudflare bypass routing: ``requests`` is replaced by a recorder."""

import pytest

from investpy.utils import http


@pytest.fixture(autouse=True)
def recorder(monkeypatch):
    calls = []

    def fake(method):
        def call(url, **kwargs):
            calls.append((method, url, kwargs))
            return "response"

        return call

    monkeypatch.setattr(http.requests, "get", fake("GET"))
    monkeypatch.setattr(http.requests, "post", fake("POST"))
    monkeypatch.delenv("INVESTPY_BYPASS_URL", raising=False)
    http.set_bypass(None)
    yield calls
    http.set_bypass(None)


def test_unchanged_without_bypass(recorder):
    headers = {"User-Agent": "x", "Host": "h"}
    http.get("https://www.investing.com/a?b=1", headers=headers, timeout=5)
    assert recorder == [("GET", "https://www.investing.com/a?b=1", {"headers": headers, "timeout": 5})]


def test_mirrors_investing_requests(recorder):
    http.set_bypass("http://127.0.0.1:8000/")
    http.post(
        "https://www.investing.com/instruments/HistoricalDataAjax",
        headers={"User-Agent": "x", "Host": "y", "X-Requested-With": "XMLHttpRequest"},
        data={"a": 1},
    )
    method, url, kwargs = recorder[0]
    assert (method, url) == ("POST", "http://127.0.0.1:8000/instruments/HistoricalDataAjax")
    assert kwargs["headers"] == {"X-Requested-With": "XMLHttpRequest", "x-hostname": "www.investing.com"}
    assert kwargs["data"] == {"a": 1}
    assert kwargs["timeout"] == http.BYPASS_TIMEOUT


def test_keeps_query_and_explicit_timeout(recorder):
    http.set_bypass("http://127.0.0.1:8000")
    http.get("https://api.investing.com/x?y=2", timeout=7)
    assert recorder[0][1] == "http://127.0.0.1:8000/x?y=2"
    assert recorder[0][2]["timeout"] == 7


def test_other_hosts_untouched(recorder):
    http.set_bypass("http://127.0.0.1:8000")
    for url in ("https://example.com/a", "https://notinvesting.com/a", "https://investing.com.evil.org/a"):
        http.get(url)
    assert [c[1] for c in recorder][0:3] == [
        "https://example.com/a",
        "https://notinvesting.com/a",
        "https://investing.com.evil.org/a",
    ]


def test_environment_variable(recorder, monkeypatch):
    monkeypatch.setenv("INVESTPY_BYPASS_URL", "http://10.0.0.5:9000")
    http.get("https://www.investing.com/z")
    assert recorder[0][1] == "http://10.0.0.5:9000/z"


def test_set_bypass_rejects_bad_url():
    with pytest.raises(ValueError):
        http.set_bypass("127.0.0.1:8000")
