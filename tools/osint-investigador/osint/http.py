"""Cliente HTTP mínimo (solo biblioteca estándar) con caché en memoria."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_UA = os.environ.get(
    "OSINT_USER_AGENT",
    "OSINT-Investigador/1.0 (investigacion en fuentes abiertas; uso licito)",
)

_cache: dict[str, tuple[float, object]] = {}
_cache_lock = threading.Lock()
CACHE_TTL = int(os.environ.get("OSINT_CACHE_TTL", "900"))


class FetchError(Exception):
    pass


def build_url(base: str, params: dict | None = None) -> str:
    if not params:
        return base
    return f"{base}?{urllib.parse.urlencode(params, safe=':[]')}"


def post_json(url: str, body: dict, headers: dict | None = None, timeout: float = 12.0):
    req_headers = {"User-Agent": DEFAULT_UA, "Accept": "application/json",
                   "Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=req_headers,
                                 method="POST")
    host = urllib.parse.urlsplit(url).netloc
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        raise FetchError(f"HTTP {e.code} en {host}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise FetchError(f"Sin conexión con {host}: {e}") from e
    except json.JSONDecodeError as e:
        raise FetchError("Respuesta no es JSON válido") from e


def get_json(
    url: str,
    params: dict | None = None,
    headers: dict | None = None,
    timeout: float = 12.0,
    cache: bool = True,
):
    full = build_url(url, params)
    if cache:
        with _cache_lock:
            hit = _cache.get(full)
            if hit and time.time() - hit[0] < CACHE_TTL:
                return hit[1]

    req_headers = {"User-Agent": DEFAULT_UA, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(full, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raise FetchError(f"HTTP {e.code} en {urllib.parse.urlsplit(full).netloc}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise FetchError(f"Sin conexión con {urllib.parse.urlsplit(full).netloc}: {e}") from e

    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as e:
        raise FetchError("Respuesta no es JSON válido") from e

    if cache:
        with _cache_lock:
            _cache[full] = (time.time(), data)
    return data
