# Copyright 2018-2021 Alvaro Bartolome, alvarobartt @ GitHub
# See LICENSE for details.

"""HTTP layer: ``requests`` calls, optionally routed through a Cloudflare bypass server.

Investing.com sits behind Cloudflare, which answers plain ``requests`` calls with 403 or an empty
body. When a bypass server such as ``CloudflareBypassForScraping`` is running, call
``investpy.set_bypass("http://127.0.0.1:8000")`` (or set ``INVESTPY_BYPASS_URL``) and every call to
Investing.com is sent to that server's request-mirroring mode, with the original host in the
``x-hostname`` header. The server uses its own browser's cookies and User-Agent, so those headers
are dropped. Calls to any other host are left alone. With no bypass set nothing changes.

If the server was started with an auth token, give it with ``set_bypass(url, token=...)`` or the
``INVESTPY_BYPASS_TOKEN`` variable; it is sent to the bypass server only, in ``x-auth-token``.
"""

import os
from typing import Any, Optional
from urllib.parse import urlsplit

import requests

HOST_SUFFIX = "investing.com"
BYPASS_TIMEOUT = 90  # seconds: the server may need to solve a challenge first

_bypass_url: Optional[str] = None
_bypass_token: Optional[str] = None


def set_bypass(url: Optional[str], token: Optional[str] = None) -> None:
    """Route Investing.com requests through the bypass server at ``url``; ``None`` turns it off.

    ``token`` is the server's auth token, if it has one.
    """
    global _bypass_url, _bypass_token
    _bypass_token = token or None
    if url is not None and not url.startswith(("http://", "https://")):
        raise ValueError("bypass url must start with http:// or https://")
    _bypass_url = url.rstrip("/") if url else None


def get_bypass() -> Optional[str]:
    return _bypass_url or os.environ.get("INVESTPY_BYPASS_URL") or None


def _token() -> Optional[str]:
    return _bypass_token or os.environ.get("INVESTPY_BYPASS_TOKEN") or None


def _mirror(url: str, kwargs: dict) -> str:
    """Rewrite ``url`` and ``kwargs`` for the bypass server when it applies; return the new url."""
    base = get_bypass()
    parts = urlsplit(url)
    host = parts.hostname or ""
    if not base or not (host == HOST_SUFFIX or host.endswith("." + HOST_SUFFIX)):
        return url
    headers = {
        k: v
        for k, v in (kwargs.get("headers") or {}).items()
        if k.lower() not in ("host", "user-agent")
    }
    headers["x-hostname"] = host
    if _token():
        headers["x-auth-token"] = _token()
    kwargs["headers"] = headers
    kwargs.setdefault("timeout", BYPASS_TIMEOUT)
    return base.rstrip("/") + (parts.path or "/") + ("?" + parts.query if parts.query else "")


def get(url: str, **kwargs: Any) -> requests.Response:
    url = _mirror(url, kwargs)
    return requests.get(url, **kwargs)


def post(url: str, **kwargs: Any) -> requests.Response:
    url = _mirror(url, kwargs)
    return requests.post(url, **kwargs)
