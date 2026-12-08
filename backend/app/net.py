"""One shared internet connection pool for every feed (ESPN, BBC, Google News, FPL, Open-Meteo, The Odds API).

Plain httpx.get() opens a brand-new secure connection (and reloads the certificate bundle) on every call.
Re-using connections makes repeat calls to the same site about 3x faster and uses less CPU, which matters on
Render's small free instance. Cookies are switched off so each call behaves exactly like a fresh httpx.get().
"""
from __future__ import annotations

from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

_client = httpx.Client(
    cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=[])),
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=60),
)


def get(url: str, **kwargs) -> httpx.Response:
    """Same arguments and behaviour as httpx.get (params, headers, timeout, follow_redirects)."""
    return _client.get(url, **kwargs)
