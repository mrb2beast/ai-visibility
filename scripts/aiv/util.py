"""Small shared helpers: HTTP, URLs, text."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "ai-visibility/0.1 (+https://github.com/mrb2beast/ai-visibility)"


def http(url: str, data: dict | list | None = None, headers: dict | None = None, timeout: int = 120,
         tries: int = 3, method: str | None = None) -> tuple[int, bytes, dict]:
    """GET or POST (JSON). Returns (status, body, headers). Retries network errors and 5xx, never 429."""
    body = json.dumps(data).encode() if data is not None else None
    h = {"User-Agent": UA}
    if body is not None:
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    last: Exception | None = None
    for i in range(tries):
        req = urllib.request.Request(url, data=body, headers=h, method=method or ("POST" if body else "GET"))
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            if e.code >= 500 and i < tries - 1:
                time.sleep(3 * (i + 1))
                continue
            return e.code, e.read() or b"", dict(e.headers or {})
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            if i < tries - 1:
                time.sleep(3 * (i + 1))
    raise RuntimeError(f"unreachable: {url.split('?')[0]} ({last})")


def get_text(url: str, timeout: int = 30) -> tuple[int, str]:
    try:
        st, b, _ = http(url, timeout=timeout, tries=2)
    except RuntimeError:
        return 0, ""
    return st, b.decode("utf-8", "replace")


def domain(url: str) -> str:
    try:
        h = urllib.parse.urlsplit(url if "//" in url else "https://" + url).netloc.lower()
    except ValueError:
        return ""
    h = h.split("@")[-1].split(":")[0]
    for p in ("www.", "m.", "amp."):
        if h.startswith(p):
            h = h[len(p):]
    return h


def clean_url(url: str) -> str:
    """Drop tracking parameters and fragments so the same page counts once."""
    try:
        s = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    q = [(k, v) for k, v in urllib.parse.parse_qsl(s.query)
         if not (k.startswith("utm_") or k in ("ref", "srsltid", "gclid", "fbclid"))]
    return urllib.parse.urlunsplit((s.scheme, s.netloc, s.path, urllib.parse.urlencode(q), ""))


def matches_domain(d: str, candidates) -> bool:
    return any(d == c or d.endswith("." + c) for c in candidates)


STOP = set("""a an and are as at be best by can do does for from get has have how i in is it my of on or should
that the this to vs what when where which who why will with you your yours me we our us 2024 2025 2026 2027 than
into about more most new top guide use using used way ways tips""".split())


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 1]


def slug_words(url: str) -> str:
    path = urllib.parse.urlsplit(url).path.strip("/")
    last = path.split("/")[-1] if path else ""
    last = re.sub(r"\.(html?|php|aspx?)$", "", last)
    return re.sub(r"[-_]+", " ", last).strip()
