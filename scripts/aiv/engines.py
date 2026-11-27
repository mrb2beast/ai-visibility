"""LLM engines with web search, over your own API keys or over DataForSEO.

Every engine turns a raw API answer into the same shape:
    {"text": str, "cited": [{"url", "title", "domain"}], "retrieved": [...], "brands": [str], "usd": float}

`cited` are the sources the answer points to. `retrieved` are all search hits the engine looked at.

Prices are estimates in USD per query and only steer the cost cap. Where an API reports its own cost
(Perplexity, DataForSEO) that number is logged instead. Override any price in config.json under
`prices_usd_per_query` or `token_prices`.
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request

from .util import clean_url, domain, http

# Engine ids are the same for both providers. DataForSEO reaches the real ChatGPT and Gemini web apps.
ENGINES = {
    "openai": {"label": "ChatGPT (OpenAI API, web search)", "dfs_label": "ChatGPT (web app via DataForSEO)",
               "key": "OPENAI_API_KEY", "usd": 0.015, "dfs_usd": 0.004,
               "dfs_path": "ai_optimization/chat_gpt/llm_scraper/live/advanced"},
    "perplexity": {"label": "Perplexity Sonar (API, web search)", "dfs_label": "Perplexity Sonar (via DataForSEO)",
                   "key": "PERPLEXITY_API_KEY", "usd": 0.008, "dfs_usd": 0.007,
                   "dfs_path": "ai_optimization/perplexity/llm_responses/live"},
    "gemini": {"label": "Gemini (API, Google Search grounding)", "dfs_label": "Gemini (web app via DataForSEO)",
               "key": "GEMINI_API_KEY", "usd": 0.035, "dfs_usd": 0.004,
               "dfs_path": "ai_optimization/gemini/llm_scraper/live/advanced"},
    "anthropic": {"label": "Claude (Anthropic API, web search)", "dfs_label": "Claude (via DataForSEO)",
                  "key": "ANTHROPIC_API_KEY", "usd": 0.022, "dfs_usd": 0.027,
                  "dfs_path": "ai_optimization/claude/llm_responses/live"},
}

# USD per million tokens and per search call, used to compute the cost of an own-key answer from its usage.
TOKEN_PRICES = {
    "openai": {"in": 0.25, "out": 2.0, "search": 0.01},
    "gemini": {"in": 0.30, "out": 2.50, "search": 0.035},
    "anthropic": {"in": 1.0, "out": 5.0, "search": 0.01},
}

DFS_API = "https://api.dataforseo.com/v3/"
COUNTRY = {"US": 2840, "GB": 2826, "DE": 2276, "FR": 2250, "ES": 2724, "IT": 2380, "NL": 2528, "CA": 2124,
           "AU": 2036, "IN": 2356, "BR": 2076, "AT": 2040, "CH": 2756}


def provider_for(engine: str, cfg: dict) -> str:
    return (cfg.get("providers") or {}).get(engine) or cfg.get("provider", "own_keys")


def label(engine: str, cfg: dict) -> str:
    e = ENGINES[engine]
    return e["dfs_label"] if provider_for(engine, cfg) == "dataforseo" else e["label"]


def estimate(engine: str, cfg: dict) -> float:
    over = cfg.get("prices_usd_per_query") or {}
    if engine in over:
        return float(over[engine])
    e = ENGINES[engine]
    return e["dfs_usd"] if provider_for(engine, cfg) == "dataforseo" else e["usd"]


def missing_keys(engines: list, cfg: dict, env: dict) -> list:
    out = []
    for e in engines:
        if provider_for(e, cfg) == "dataforseo":
            if not (env.get("DATAFORSEO_LOGIN") and env.get("DATAFORSEO_PASSWORD")):
                out.append("DATAFORSEO_LOGIN/DATAFORSEO_PASSWORD")
        elif not env.get(ENGINES[e]["key"]):
            out.append(ENGINES[e]["key"])
    return sorted(set(out))


# ---------------------------------------------------------------- requests

def _json(status: int, body: bytes, who: str) -> dict:
    try:
        d = json.loads(body or b"{}")
    except json.JSONDecodeError:
        d = {}
    if status != 200:
        msg = (d.get("error") or {}).get("message") if isinstance(d.get("error"), dict) else d.get("error")
        raise RuntimeError(f"{who} HTTP {status}: {str(msg or body[:200])[:200]}")
    return d


def ask(engine: str, prompt: dict, cfg: dict, env: dict) -> dict:
    """One paid request. Returns the raw answer plus the provider, so `parse` can read it later."""
    text = prompt["prompt"]
    market = cfg.get("market") or {}
    model = (cfg.get("models") or {}).get(engine)
    if provider_for(engine, cfg) == "dataforseo":
        return {"provider": "dataforseo", "engine": engine, "raw": _dfs(engine, text, market, env, model)}
    if engine == "openai":
        st, b, _ = http("https://api.openai.com/v1/responses",
                        {"model": model, "input": text, "tools": [{"type": "web_search"}],
                         "include": ["web_search_call.action.sources"]},
                        {"Authorization": "Bearer " + env["OPENAI_API_KEY"]}, timeout=300)
        raw = _json(st, b, "OpenAI")
    elif engine == "perplexity":
        st, b, _ = http("https://api.perplexity.ai/chat/completions",
                        {"model": model, "messages": [{"role": "user", "content": text}]},
                        {"Authorization": "Bearer " + env["PERPLEXITY_API_KEY"]}, timeout=300)
        raw = _json(st, b, "Perplexity")
    elif engine == "gemini":
        st, b, _ = http(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                        {"contents": [{"parts": [{"text": text}]}], "tools": [{"google_search": {}}]},
                        {"x-goog-api-key": env["GEMINI_API_KEY"]}, timeout=300)
        raw = _json(st, b, "Gemini")
        raw["_resolved"] = resolve_gemini(raw)
    elif engine == "anthropic":
        st, b, _ = http("https://api.anthropic.com/v1/messages",
                        {"model": model, "max_tokens": 1500, "messages": [{"role": "user", "content": text}],
                         "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}]},
                        {"x-api-key": env["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"}, timeout=300)
        raw = _json(st, b, "Anthropic")
    else:
        raise ValueError(engine)
    return {"provider": "own_keys", "engine": engine, "raw": raw}


def _dfs(engine: str, text: str, market: dict, env: dict, model: str | None) -> dict:
    auth = base64.b64encode(f"{env['DATAFORSEO_LOGIN']}:{env['DATAFORSEO_PASSWORD']}".encode()).decode()
    loc = COUNTRY.get((market.get("country") or "US").upper(), 2840)
    lang = market.get("language") or "en"
    if engine in ("openai", "gemini"):
        task = {"keyword": text[:2000], "location_code": loc, "language_code": lang}
    else:
        task = {"user_prompt": text[:500], "model_name": model or ("sonar" if engine == "perplexity" else
                                                                   "claude-haiku-4-5"),
                "web_search": True, "web_search_country_iso_code": (market.get("country") or "US").upper()}
        if engine == "anthropic":
            task["max_output_tokens"] = 1500
    st, b, _ = http(DFS_API + ENGINES[engine]["dfs_path"], [task], {"Authorization": "Basic " + auth}, timeout=300)
    d = _json(st, b, "DataForSEO")
    t = (d.get("tasks") or [{}])[0]
    if t.get("status_code") != 20000:
        raise RuntimeError(f"DataForSEO {t.get('status_code')}: {t.get('status_message')}")
    t["_cost"] = d.get("cost")
    return t


class _NoFollow(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def resolve_gemini(raw: dict, limit: int = 12) -> dict:
    """Gemini grounding links are redirects. Read the Location header once so outreach gets the real page."""
    out = {}
    opener = urllib.request.build_opener(_NoFollow)
    for c in _gemini_chunks(raw)[:limit]:
        uri = c.get("uri", "")
        if "grounding-api-redirect" not in uri or uri in out:
            continue
        try:
            opener.open(urllib.request.Request(uri, method="HEAD"), timeout=10)
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location")
            if loc:
                out[uri] = loc
        except Exception:
            continue
    return out


# ---------------------------------------------------------------- parsing (pure, tested)

def _src(url: str, title: str = "", dom: str = "") -> dict:
    u = clean_url(url)
    return {"url": u, "title": (title or "")[:200], "domain": dom or domain(u)}


def _unique(items: list) -> list:
    seen, out = set(), []
    for q in items:
        k = q["url"] or q["domain"]
        if k and k not in seen:
            seen.add(k)
            out.append(q)
    return out


def _gemini_chunks(raw: dict) -> list:
    cand = (raw.get("candidates") or [{}])[0]
    return [c.get("web") or {} for c in (cand.get("groundingMetadata") or {}).get("groundingChunks") or []]


def _token_cost(engine: str, cfg: dict, tin: int, tout: int, searches: int) -> float:
    p = dict(TOKEN_PRICES[engine])
    p.update((cfg.get("token_prices") or {}).get(engine) or {})
    return round(tin / 1e6 * p["in"] + tout / 1e6 * p["out"] + searches * p["search"], 6)


def parse(answer: dict, cfg: dict | None = None) -> dict:
    cfg = cfg or {}
    engine, raw = answer["engine"], answer["raw"]
    if answer.get("provider") == "dataforseo":
        return _parse_dfs(engine, raw)
    if engine == "openai":
        text, cited, retr, searches = [], [], [], 0
        for it in raw.get("output") or []:
            if it.get("type") == "web_search_call":
                searches += 1
                for s in (it.get("action") or {}).get("sources") or []:
                    if s.get("url"):
                        retr.append(_src(s["url"], s.get("title", "")))
            if it.get("type") == "message":
                for c in it.get("content") or []:
                    if c.get("type") == "output_text":
                        text.append(c.get("text") or "")
                        for a in c.get("annotations") or []:
                            if a.get("type") == "url_citation" and a.get("url"):
                                cited.append(_src(a["url"], a.get("title", "")))
        u = raw.get("usage") or {}
        usd = _token_cost("openai", cfg, u.get("input_tokens", 0), u.get("output_tokens", 0), searches)
        return {"text": "\n".join(text), "cited": _unique(cited), "retrieved": _unique(retr), "brands": [], "usd": usd}
    if engine == "perplexity":
        msg = ((raw.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        cited = [_src(u) for u in raw.get("citations") or [] if isinstance(u, str)]
        retr = [_src(s["url"], s.get("title", "")) for s in raw.get("search_results") or [] if s.get("url")]
        titles = {q["url"]: q["title"] for q in retr}
        for q in cited:
            q["title"] = q["title"] or titles.get(q["url"], "")
        cost = ((raw.get("usage") or {}).get("cost") or {}).get("total_cost")
        return {"text": msg, "cited": _unique(cited or retr), "retrieved": _unique(retr), "brands": [],
                "usd": float(cost) if cost is not None else estimate("perplexity", cfg)}
    if engine == "gemini":
        cand = (raw.get("candidates") or [{}])[0]
        text = "\n".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [])
        resolved = raw.get("_resolved") or {}
        chunks = []
        for c in _gemini_chunks(raw):
            uri, title = c.get("uri", ""), c.get("title", "")
            real = resolved.get(uri)
            if real:
                chunks.append(_src(real, title))
            elif "grounding-api-redirect" in uri:
                chunks.append({"url": "", "title": title, "domain": domain(title) if "." in title else title.lower()})
            elif uri:
                chunks.append(_src(uri, title))
        used = set()
        for s in (cand.get("groundingMetadata") or {}).get("groundingSupports") or []:
            used.update(s.get("groundingChunkIndices") or [])
        cited = [chunks[i] for i in sorted(used) if i < len(chunks)] or chunks
        u = raw.get("usageMetadata") or {}
        searches = 1 if (cand.get("groundingMetadata") or {}).get("webSearchQueries") else 0
        usd = _token_cost("gemini", cfg, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0), searches)
        return {"text": text, "cited": _unique(cited), "retrieved": _unique(chunks), "brands": [], "usd": usd}
    if engine == "anthropic":
        text, cited, retr = [], [], []
        for blk in raw.get("content") or []:
            if blk.get("type") == "text":
                text.append(blk.get("text") or "")
                for c in blk.get("citations") or []:
                    if c.get("url"):
                        cited.append(_src(c["url"], c.get("title", "")))
            elif blk.get("type") == "web_search_tool_result":
                for r in blk.get("content") or [] if isinstance(blk.get("content"), list) else []:
                    if r.get("url"):
                        retr.append(_src(r["url"], r.get("title", "")))
        u = raw.get("usage") or {}
        searches = (u.get("server_tool_use") or {}).get("web_search_requests", 0)
        usd = _token_cost("anthropic", cfg, u.get("input_tokens", 0), u.get("output_tokens", 0), searches)
        return {"text": "".join(text), "cited": _unique(cited), "retrieved": _unique(retr), "brands": [], "usd": usd}
    raise ValueError(engine)


def _parse_dfs(engine: str, t: dict) -> dict:
    r = (t.get("result") or [{}])[0] or {}
    cited, retr, brands = [], [], []
    if engine in ("openai", "gemini"):
        text = r.get("markdown") or ""
        for s in r.get("sources") or []:
            if s.get("url"):
                cited.append(_src(s["url"], s.get("title", "")))
        for it in r.get("items") or []:
            for s in it.get("sources") or []:
                if s.get("url"):
                    cited.append(_src(s["url"], s.get("title", "")))
        brands = [(b.get("title") or "").strip() for b in r.get("brand_entities") or [] if b.get("title")]
    else:
        parts = []
        for it in r.get("items") or []:
            if it.get("type") == "message":
                for s in it.get("sections") or []:
                    parts.append(s.get("text") or "")
                    for a in s.get("annotations") or []:
                        if a.get("url"):
                            cited.append(_src(a["url"], a.get("title", "")))
        text = "\n".join(parts)
    for s in r.get("search_results") or []:
        if s.get("url"):
            retr.append(_src(s["url"], s.get("title", "")))
    return {"text": text, "cited": _unique(cited), "retrieved": _unique(retr), "brands": brands,
            "usd": float(t.get("_cost") or t.get("cost") or 0)}
