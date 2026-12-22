"""Reads the location out of a Google Maps link the owner pastes (free, no API key).

Full links carry the coordinates (``@32.53,-117.03`` or ``!3d32.53!4d-117.03`` or
``?q=32.53,-117.03``). Short "Share" links (maps.app.goo.gl) are resolved by
following their redirects, only ever to Google hosts, with a short timeout and
without reading the page: never an arbitrary URL (no SSRF).
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

import httpx

SHORT_HOSTS = {"maps.app.goo.gl", "goo.gl"}
GOOGLE_HOST = re.compile(r"^(?:www\.|maps\.)?google\.(?:com|com\.mx)$")
MAX_REDIRECTS = 4

_PATTERNS = (
    re.compile(r"!3d(-?\d{1,2}\.\d+)!4d(-?\d{1,3}\.\d+)"),  # the place itself
    re.compile(r"@(-?\d{1,2}\.\d+),(-?\d{1,3}\.\d+)"),  # map centre
    re.compile(r"[?&](?:q|query|ll|destination)=(-?\d{1,2}\.\d+),\s*(-?\d{1,3}\.\d+)"),
)


def is_maps_link(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username or parts.password or parts.port:
        return False
    if host in SHORT_HOSTS:
        return host == "maps.app.goo.gl" or parts.path.startswith("/maps")
    return bool(GOOGLE_HOST.match(host)) and parts.path.startswith("/maps")


def coords_in(url: str) -> tuple[float, float] | None:
    text = unquote(url)
    for pattern in _PATTERNS:
        m = pattern.search(text)
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if -90 <= lat <= 90 and -180 <= lng <= 180:
                return round(lat, 6), round(lng, 6)
    return None


def resolve(url: str, client: httpx.Client | None = None) -> tuple[float, float] | None:
    """Coordinates of a Google Maps link, following short-link redirects; None if unknown."""
    if not is_maps_link(url):
        raise ValueError("not a Google Maps link")
    found = coords_in(url)
    if found or urlsplit(url).hostname not in SHORT_HOSTS:
        return found
    own = client is None
    client = client or httpx.Client(timeout=4.0, follow_redirects=False)
    try:
        current = url
        for _ in range(MAX_REDIRECTS):
            # HEAD: only the Location header matters; the page is never read.
            r = client.head(current)
            location = r.headers.get("location")
            if r.status_code not in (301, 302, 303, 307, 308) or not location:
                return None
            if not is_maps_link(location):
                return None
            found = coords_in(location)
            if found:
                return found
            current = location
        return None
    except httpx.HTTPError:
        return None
    finally:
        if own:
            client.close()
