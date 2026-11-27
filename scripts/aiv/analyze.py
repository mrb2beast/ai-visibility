"""Mentions, positions, cited domains and their categories. Pure functions over parsed answers."""
from __future__ import annotations

import collections
import re
import urllib.parse

from .util import matches_domain

CATEGORIES = [
    "Own domain", "Competitor: list or comparison", "Competitor: product or blog", "Vendor: list or comparison",
    "Vendor: product or blog", "Lists and comparisons (third party)", "Review sites and directories", "App stores",
    "Forums and communities", "LinkedIn", "Other social networks", "Video", "News and media",
    "Research and reference", "Official docs and vendors you can't influence", "Code and repositories",
    "Blog and newsletter platforms", "Guides and blogs",
]

RULES = [
    ("App stores", r"^(apps\.apple\.com|play\.google\.com|chromewebstore\.google\.com|microsoft\.com/store)"),
    ("Review sites and directories", r"(^|\.)(g2\.com|capterra\.|getapp\.|softwareadvice\.|trustpilot\.|trustradius\.com|"
     r"producthunt\.com|alternativeto\.net|saashub\.com|sourceforge\.net|slashdot\.org|theresanaiforthat\.com|"
     r"futurepedia\.io|toolify\.ai|uneed\.best|betalist\.com|softwaresuggest\.|yelp\.|tripadvisor\.|clutch\.co)"),
    ("Forums and communities", r"(^|\.)(reddit\.com|quora\.com|news\.ycombinator\.com|stackexchange\.com|"
     r"stackoverflow\.com|discord\.|community\.|forum\.|forums\.|discourse\.|dev\.to)"),
    ("LinkedIn", r"(^|\.)linkedin\.com$"),
    ("Other social networks", r"(^|\.)(x\.com|twitter\.com|t\.co|facebook\.com|instagram\.com|threads\.net|"
     r"threads\.com|tiktok\.com|pinterest\.|bsky\.app|mastodon)"),
    ("Video", r"(^|\.)(youtube\.com|youtu\.be|vimeo\.com|loom\.com|twitch\.tv)$"),
    ("Research and reference", r"(^|\.)(wikipedia\.org|britannica\.com|nih\.gov|sciencedirect\.com|researchgate\.net|"
     r"springer\.com|nature\.com|arxiv\.org|ssrn\.com|jstor\.org|statista\.com|doi\.org|nber\.org|"
     r"pewresearch\.org|gallup\.com|oecd\.org|worldbank\.org)$|\.edu$|\.gov$|\.ac\.uk$"),
    ("News and media", r"(^|\.)(forbes\.com|nytimes\.com|theverge\.com|techcrunch\.com|wired\.com|cnbc\.com|cnn\.com|"
     r"bbc\.co\.uk|bbc\.com|theguardian\.com|businessinsider\.com|inc\.com|fastcompany\.com|entrepreneur\.com|"
     r"hbr\.org|zdnet\.com|cnet\.com|engadget\.com|pcmag\.com|techradar\.com|venturebeat\.com|axios\.com|"
     r"bloomberg\.com|reuters\.com|wsj\.com|ft\.com|theatlantic\.com|vox\.com|time\.com|arstechnica\.com|"
     r"thenextweb\.com|mashable\.com|zapier\.com/blog)$"),
    ("Code and repositories", r"(^|\.)(github\.com|gitlab\.com|npmjs\.com|pypi\.org|huggingface\.co|github\.io)$"),
    ("Blog and newsletter platforms", r"(^|\.)(medium\.com|substack\.com|beehiiv\.com|ghost\.io|wordpress\.com|"
     r"blogspot\.com|tumblr\.com|notion\.site|hashnode\.dev|buttondown\.email)$"),
]
LISTICLE = re.compile(r"(best|top-?\d|top-|-vs-|/vs/|versus|alternative|compare|comparison|ranking|-tools|-apps|"
                      r"tools-for|apps-for|review)", re.I)

ACTIONS = {
    "Lists and comparisons (third party)": "Ask to be added or for an update",
    "Vendor: list or comparison": "Ask to be added or for an update",
    "Competitor: list or comparison": "Possible, low odds (competitor's own list)",
    "News and media": "Pitch data or a quote",
    "Guides and blogs": "Ask to be added or for an update",
    "Vendor: product or blog": "Ask to be added or for an update",
    "Blog and newsletter platforms": "Reach out to the author",
    "Review sites and directories": "Claim or complete your profile",
    "App stores": "List the product, if you have an app",
    "Forums and communities": "Answer with real help, no outreach",
    "LinkedIn": "Publish there yourself",
    "Other social networks": "Publish and reply there yourself",
    "Video": "Make a video or appear as a guest",
}
NOT_INFLUENCEABLE = {"Own domain", "Official docs and vendors you can't influence", "Research and reference",
                     "Code and repositories", "Competitor: product or blog"}


def brand_pattern(variants: list) -> re.Pattern:
    """A variant starting with ~ matches case-insensitively, anything else exactly (so a brand that is also a
    common word only counts when capitalised)."""
    parts = [f"(?i:{re.escape(v[1:])})" if v.startswith("~") else re.escape(v) for v in variants if v]
    return re.compile(r"(?<![\w.])(" + "|".join(parts) + r")(?![\w])")


def order_of_brands(text: str, brands: dict) -> list:
    hits = []
    for name, variants in brands.items():
        m = brand_pattern(variants).search(text)
        if m:
            hits.append((m.start(), name))
    return [n for _, n in sorted(hits)]


def category(url: str, dom: str, cfg: dict) -> str:
    over = cfg.get("category_overrides") or {}
    if dom in over:
        return over[dom]
    if matches_domain(dom, cfg.get("own_domains") or []):
        return "Own domain"
    path = urllib.parse.urlsplit(url).path.lower() if url else ""
    if matches_domain(dom, (cfg.get("competitor_domains") or {}).keys()):
        return "Competitor: list or comparison" if LISTICLE.search(path) else "Competitor: product or blog"
    if matches_domain(dom, cfg.get("vendor_domains") or []):
        return "Vendor: list or comparison" if LISTICLE.search(path) else "Vendor: product or blog"
    for name, rx in RULES:
        target = dom + path if name == "App stores" else dom
        if re.search(rx, target):
            return name
    if matches_domain(dom, cfg.get("official_domains") or []):
        return "Official docs and vendors you can't influence"
    if LISTICLE.search(path):
        return "Lists and comparisons (third party)"
    return "Guides and blogs"


def analyze_answer(prompt: dict, engine: str, parsed: dict, cfg: dict) -> dict:
    brand = cfg["brand"]
    brands = {brand["name"]: brand["variants"]}
    brands.update({k: (v.get("variants") if isinstance(v, dict) else v) for k, v in (cfg.get("competitors") or {}).items()})
    text = parsed.get("text") or ""
    order = order_of_brands(text, brands)
    for b in parsed.get("brands") or []:
        if b and b not in order and not any(brand_pattern(v).fullmatch(b) for v in brands.values()):
            order.append(b)
    own = cfg.get("own_domains") or []
    cited_own = [q["url"] or q["domain"] for q in parsed["cited"] if matches_domain(q["domain"], own)]
    retr_own = [q["url"] or q["domain"] for q in parsed["retrieved"] if matches_domain(q["domain"], own)]
    rank = next((i + 1 for i, q in enumerate(parsed["cited"]) if matches_domain(q["domain"], own)), None)
    mentioned = brand["name"] in order
    return {
        "prompt": prompt["id"], "kind": prompt.get("kind", ""), "topic": prompt.get("topic", ""),
        "target_url": prompt.get("target_url", ""), "engine": engine, "mentioned": mentioned,
        "position": order.index(brand["name"]) + 1 if mentioned else None, "brands": order[:15],
        "own_cited": bool(cited_own), "own_urls": cited_own, "own_retrieved": bool(retr_own), "own_rank": rank,
        "cited": [{**q, "category": category(q["url"], q["domain"], cfg)} for q in parsed["cited"]],
        "retrieved": [{"url": q["url"], "domain": q["domain"]} for q in parsed["retrieved"]],
        "chars": len(text),
    }


def domain_table(rows: list, engines: list, cfg: dict) -> list:
    agg = collections.defaultdict(lambda: {"cit": 0, "by": collections.Counter(), "prompts": set(), "retr": 0,
                                           "urls": collections.Counter(), "cats": collections.Counter(),
                                           "titles": {}})
    for r in rows:
        for q in r["cited"]:
            d = agg[q["domain"]]
            d["cit"] += 1
            d["by"][r["engine"]] += 1
            d["prompts"].add(r["prompt"])
            if q["url"]:
                d["urls"][q["url"]] += 1
                d["titles"].setdefault(q["url"], q.get("title", ""))
            d["cats"][q["category"]] += 1
        for q in r["retrieved"]:
            agg[q["domain"]]["retr"] += 1
    rel = cfg.get("relationships") or {}
    out = []
    for dom, d in agg.items():
        if not dom or not d["cit"]:
            continue
        cat = d["cats"].most_common(1)[0][0]
        n_eng = sum(1 for e in engines if d["by"][e])
        out.append({"domain": dom, "category": cat, "citations": d["cit"], "prompts": sorted(d["prompts"]),
                    "by_engine": {e: d["by"][e] for e in engines}, "engines": n_eng, "retrieved": d["retr"],
                    "relationship": rel.get(dom, ""),
                    "top_urls": [{"url": u, "title": d["titles"].get(u, ""), "n": n} for u, n in d["urls"].most_common(3)],
                    "score": d["cit"] + 2 * len(d["prompts"]) + n_eng + (5 if rel.get(dom) else 0),
                    "action": "not influenceable" if cat in NOT_INFLUENCEABLE else ACTIONS.get(cat, "check by hand")})
    out.sort(key=lambda r: (-r["citations"], -len(r["prompts"]), r["domain"]))
    return out


def summary(rows: list, engines: list) -> dict:
    by = {}
    for e in engines:
        z = [r for r in rows if r["engine"] == e]
        pos = [r["position"] for r in z if r["position"]]
        by[e] = {"answers": len(z), "mentioned": sum(r["mentioned"] for r in z),
                 "own_cited": sum(r["own_cited"] for r in z),
                 "avg_position": round(sum(pos) / len(pos), 1) if pos else None,
                 "avg_sources": round(sum(len(r["cited"]) for r in z) / len(z), 1) if z else 0}
    kinds = {}
    for k in ("short", "long"):
        z = [r for r in rows if r["kind"] == k]
        if z:
            kinds[k] = {"answers": len(z), "mentioned": sum(r["mentioned"] for r in z),
                        "own_cited": sum(r["own_cited"] for r in z)}
    brands = collections.Counter()
    for r in rows:
        for b in set(r["brands"]):
            brands[b] += 1
    return {"answers": len(rows), "mentioned": sum(r["mentioned"] for r in rows),
            "own_cited": sum(r["own_cited"] for r in rows), "own_retrieved": sum(r["own_retrieved"] for r in rows),
            "by_engine": by, "by_kind": kinds, "top_brands": sorted(brands.items(), key=lambda x: (-x[1], x[0]))[:20]}
