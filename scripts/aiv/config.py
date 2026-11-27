"""Project state, config, keys and the cost ledger.

Everything the tool writes lives in one folder inside the user's project, `.ai-visibility/` by default
(override with the AIV_HOME environment variable). Nothing is written anywhere else.

Keys come from the environment or from `.ai-visibility/.env`. They are never printed, logged or written.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

LOCK = threading.Lock()

DEFAULT_CONFIG = {
    "brand": {"name": "Your Brand", "variants": ["~your brand", "~yourbrand.com"]},
    "own_domains": ["yourbrand.com"],
    "site_url": "https://yourbrand.com",
    "sitemap_url": "https://yourbrand.com/sitemap.xml",
    "about_url": "https://yourbrand.com/about",
    "market": {"country": "US", "language": "en"},
    "engines": ["openai", "perplexity", "gemini"],
    "provider": "own_keys",
    "models": {
        "openai": "gpt-5-mini",
        "perplexity": "sonar",
        "gemini": "gemini-2.5-flash",
        "anthropic": "claude-haiku-4-5",
    },
    "budget": {"max_usd_per_run": 2.0, "max_usd_per_month": 5.0},
    "prices_usd_per_query": {},
    "competitors": {},
    "competitor_domains": {},
    "vendor_domains": [],
    "official_domains": [],
    "category_overrides": {},
    "relationships": {},
    "report": {"credit_line": True, "badge_snippet": True},
}


def home() -> Path:
    return Path(os.environ.get("AIV_HOME", ".ai-visibility")).resolve()


def ensure_home() -> Path:
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    gi = h / ".gitignore"
    if not gi.exists():
        gi.write_text(".env\nruns/*/raw/\n")
    return h


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: Path | None = None) -> dict:
    p = path or home() / "config.json"
    if not p.exists():
        raise SystemExit(f"No config at {p}. Run: aiv.py init")
    return _merge(DEFAULT_CONFIG, json.loads(p.read_text()))


def load_prompts(path: Path | None = None, only_active: bool = True) -> list:
    p = path or home() / "prompts.json"
    if not p.exists():
        raise SystemExit(f"No prompt set at {p}. Run: aiv.py prompts --sitemap ... or write it by hand")
    items = json.loads(p.read_text()).get("prompts", [])
    return [x for x in items if x.get("active", True)] if only_active else items


def load_env() -> dict:
    """Environment variables first, then `.ai-visibility/.env` for anything not set."""
    env = dict(os.environ)
    f = home() / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


# ---------------------------------------------------------------- cost ledger

def ledger() -> Path:
    return home() / "costs.jsonl"


def log_cost(entry: dict) -> None:
    with LOCK:
        ensure_home()
        with open(ledger(), "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _entries():
    p = ledger()
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            continue


def spent(run: str | None = None, month: str | None = None) -> float:
    s = 0.0
    for e in _entries():
        if run and e.get("run") != run:
            continue
        if month and not str(e.get("run", "")).startswith(month):
            continue
        s += float(e.get("usd") or 0)
    return round(s, 6)


class Budget:
    """Hard cost cap. `reserve` is called before every paid request and refuses once a cap would be crossed."""

    def __init__(self, run: str, max_run: float, max_month: float):
        self.run, self.max_run, self.max_month = run, float(max_run), float(max_month)
        self.run_spent = spent(run=run)
        self.month_spent = spent(month=run[:7])
        self._lock = threading.Lock()

    def reserve(self, usd: float) -> bool:
        with self._lock:
            if self.run_spent + usd > self.max_run + 1e-9 or self.month_spent + usd > self.max_month + 1e-9:
                return False
            self.run_spent += usd
            self.month_spent += usd
            return True

    def settle(self, reserved: float, actual: float) -> None:
        with self._lock:
            self.run_spent += actual - reserved
            self.month_spent += actual - reserved
