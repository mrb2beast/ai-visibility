"""Build the prompt set automatically from your sitemap and your Search Console queries.

Short prompts are category questions ("best crm for dentists"). Long prompts are the detailed questions a
buyer types into a chat ("I run a two-person dental practice and ..."). Both are tracked separately, because
LLMs answer them from different sources.

Search Console: export Performance > Queries as CSV (or pass any CSV with a query column and an
impressions column). No Google login is needed by this tool.
"""
from __future__ import annotations

import csv
import html as html_mod
import io
import json
import re
from pathlib import Path

from . import config
from .util import get_text, slug_words, tokens

QUESTION = re.compile(r"^(how|what|why|which|who|when|where|can|should|is|are|do|does|will|would|could)\b", re.I)
SKIP_PATH = re.compile(r"/(privacy|imprint|impressum|terms|legal|cookies?|login|signup|cart|checkout|account|tag|tags|"
                       r"category|categories|author|page/\d+|feed|search|404|thank)(/|$)", re.I)


def kind_of(q: str) -> str:
    """short = typed like a search ("best crm for dentists", "how to fix x"); long = a chat question."""
    words = q.split()
    if len(words) >= 8 or (q.rstrip().endswith("?") and len(words) >= 6) or re.search(r"[.?!]\s+\S", q):
        return "long"
    return "short"


def sitemap_urls(url: str, limit: int = 500, _depth: int = 0) -> list:
    st, xml = get_text(url)
    if st != 200 or not xml:
        return []
    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
    if "<sitemapindex" in xml and _depth < 2:
        out = []
        for child in locs[:20]:
            out += sitemap_urls(child, limit - len(out), _depth + 1)
            if len(out) >= limit:
                break
        return out[:limit]
    return locs[:limit]


def page_title(url: str) -> str:
    st, html = get_text(url, timeout=15)
    if st != 200:
        return ""
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.I | re.S) or re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    t = re.sub(r"<[^>]+>", " ", m.group(1)) if m else ""
    t = re.sub(r"\s+", " ", html_mod.unescape(t)).strip()
    half = t[: len(t) // 2].strip(" .")
    if half and t.replace(half, "", 1).strip(" .") == half:
        t = half
    return re.split(r"\s+[|\u2013\u2014:-]\s+", t)[0].strip()


def read_gsc_csv(text: str) -> list:
    """Rows of (query, impressions). Accepts the Search Console export and similar CSVs."""
    rd = csv.reader(io.StringIO(text))
    rows = list(rd)
    if not rows:
        return []
    head = [h.strip().lower() for h in rows[0]]
    qi = next((i for i, h in enumerate(head) if "quer" in h or h in ("keyword", "search term", "suchanfrage")), 0)
    ii = next((i for i, h in enumerate(head) if "impr" in h), None)
    out = []
    for r in rows[1:]:
        if len(r) <= qi or not r[qi].strip():
            continue
        try:
            imp = float(str(r[ii]).replace(",", "")) if ii is not None and len(r) > ii else 0.0
        except ValueError:
            imp = 0.0
        out.append((r[qi].strip(), imp))
    out.sort(key=lambda x: -x[1])
    return out


def best_page(query: str, pages: list) -> str:
    q = set(tokens(query))
    best, score = "", 0.0
    for p in pages:
        t = set(tokens(p["topic"] + " " + slug_words(p["url"])))
        if not t or not q:
            continue
        s = len(q & t) / len(q | t)
        if s > score:
            best, score = p["url"], s
    return best if score >= 0.2 else ""


NAV = {"about", "contact", "stream", "projects", "project", "speaking", "newsletter", "stats", "blog", "team",
       "careers", "jobs", "press", "home", "shop", "store", "events", "podcast", "videos", "faq", "help", "support"}


def long_form(topic: str, audience: str) -> str:
    """A detailed chat question built around the page topic, phrased the way buyers ask."""
    t = topic.strip().rstrip("?.")
    low = t.lower()
    who = f"I'm {audience}." if audience else "I'm new to this."
    m = re.match(r"(?i)how to (.+)", t)
    if m:
        return f"{who} How do I {m.group(1).lower()}? Give me the first three steps and the mistakes to avoid."
    m = re.match(r"(?i)(.+?) vs\.? (.+)", t)
    if m:
        return f"{who} I'm choosing between {m.group(1)} and {m.group(2)}. Which one fits me, and what are the tradeoffs?"
    if low.startswith(("best ", "top ")):
        return f"{who} I'm looking for the {low}. What would you recommend, and why?"
    if QUESTION.match(t):
        return f"{who} {t[0].upper() + t[1:]}? Please explain with examples and sources."
    return f"{who} Explain {low} in plain words and tell me what to do first."


def content_pages(pages: list) -> list:
    """Article-like pages first. One-word navigation pages (about, contact, newsletter) make poor prompts."""
    keep = [p for p in pages if len(p["topic"].split()) >= 2 and p["topic"].lower() not in NAV
            and slug_words(p["url"]).lower() not in NAV and slug_words(p["url"])]
    return sorted(keep, key=lambda p: -len(p["topic"].split()))


def build(pages: list, queries: list, audience: str = "", max_prompts: int = 24, min_impressions: float = 0) -> list:
    """pages: [{"url", "topic"}], queries: [(query, impressions)]. Returns prompts without ids."""
    short, long_ = [], []
    seen = set()

    def add(text, kind, target, source):
        key = " ".join(sorted(set(tokens(text))))
        if not key or key in seen:
            return
        seen.add(key)
        (short if kind == "short" else long_).append({"kind": kind, "topic": text if kind == "short" else "",
                                                       "target_url": target, "prompt": text, "source": source})

    for q, imp in queries:
        if imp < min_impressions or len(q) < 4:
            continue
        add(q, kind_of(q), best_page(q, pages), f"search console ({int(imp)} impressions)")
    for p in content_pages(pages):
        topic = p["topic"]
        if not topic or len(topic.split()) > 8:
            continue
        add(topic.lower(), kind_of(topic), p["url"], "sitemap")
        add(long_form(topic, audience), "long", p["url"], "sitemap")
    half = max_prompts // 2
    pick = short[:half] + long_[:max_prompts - half]
    if len(pick) < max_prompts:
        rest = short[half:] + long_[max_prompts - half:]
        pick += rest[:max_prompts - len(pick)]
    return pick


def merge(existing: list, new: list, prefix: str = "P") -> list:
    """Append new prompts with fresh ids. Existing prompts are never changed or renumbered, so the time series holds."""
    have = {" ".join(sorted(set(tokens(p["prompt"])))) for p in existing}
    n = max([int(m.group(1)) for p in existing for m in [re.search(r"(\d+)$", p.get("id", ""))] if m] or [0])
    out = list(existing)
    for p in new:
        key = " ".join(sorted(set(tokens(p["prompt"]))))
        if key in have:
            continue
        n += 1
        have.add(key)
        out.append({"id": f"{prefix}-{n:03d}", **p, "active": True})
    return out


def generate(cfg: dict, gsc_csv: Path | None, max_prompts: int, fetch_titles: int = 40, audience: str = "") -> dict:
    urls = [u for u in sitemap_urls(cfg.get("sitemap_url", "")) if not SKIP_PATH.search(u)]
    site = cfg.get("site_url", "").rstrip("/")
    urls = [u for u in urls if u.rstrip("/") != site]
    pages = []
    for i, u in enumerate(urls):
        slug = slug_words(u)
        title = page_title(u) if i < fetch_titles else ""
        # Slugs are usually the keyword a page targets, titles are headlines. Prefer the slug.
        pages.append({"url": u, "title": title, "topic": slug if len(slug.split()) >= 2 else (title or slug)})
    config.ensure_home()
    (config.home() / "pages.json").write_text(json.dumps(pages, ensure_ascii=False, indent=1))
    queries = read_gsc_csv(gsc_csv.read_text()) if gsc_csv else []
    new = build(pages, queries, audience or cfg.get("audience", ""), max_prompts)
    p = config.home() / "prompts.json"
    existing = json.loads(p.read_text()).get("prompts", []) if p.exists() else []
    merged = merge(existing, new)
    config.ensure_home()
    p.write_text(json.dumps({"_note": "Generated by aiv.py prompts. Append, never renumber; set active:false to retire.",
                             "prompts": merged}, ensure_ascii=False, indent=1))
    return {"pages": len(pages), "queries": len(queries), "added": len(merged) - len(existing), "total": len(merged)}
