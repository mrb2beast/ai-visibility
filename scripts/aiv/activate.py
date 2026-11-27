"""From citation gap to outreach draft.

A citation gap is a page that an LLM cites for one of your prompts while your brand is not in the answer.
For each gap the tool picks your own page that fits best and writes a short draft to the page's author.

Drafts are files. This tool has no way to send email, DMs or forms, and it never will.
"""
from __future__ import annotations

import collections
import json

from . import analyze, config
from .util import slug_words, tokens

ENGINE_NAMES = {"openai": "ChatGPT", "perplexity": "Perplexity", "gemini": "Gemini", "anthropic": "Claude"}


def own_pages() -> list:
    p = config.home() / "pages.json"
    return json.loads(p.read_text()) if p.exists() else []


def match_page(text: str, target: str, pages: list) -> tuple[str, float]:
    """Best own page for a gap: the prompt's target page if set, otherwise the closest page by words."""
    if target:
        return target, 1.0
    q = set(tokens(text))
    best, score = "", 0.0
    for p in pages:
        t = set(tokens((p.get("topic") or "") + " " + slug_words(p["url"])))
        if q and t:
            s = len(q & t) / len(q | t)
            if s > score:
                best, score = p["url"], s
    return best, round(score, 2)


def gaps(analysis: dict, prompts: dict, pages: list, cfg: dict) -> list:
    """One entry per cited third-party URL that you could influence, ranked by reach."""
    by_url = {}
    for r in analysis["rows"]:
        if r["mentioned"]:
            continue
        for q in r["cited"]:
            if q["category"] in analyze.NOT_INFLUENCEABLE or not q["url"]:
                continue
            g = by_url.setdefault(q["url"], {"url": q["url"], "domain": q["domain"], "title": q.get("title", ""),
                                             "category": q["category"], "prompts": set(), "engines": set(),
                                             "target": collections.Counter()})
            g["prompts"].add(r["prompt"])
            g["engines"].add(r["engine"])
            if r.get("target_url"):
                g["target"][r["target_url"]] += 1
    rel = cfg.get("relationships") or {}
    out = []
    for g in by_url.values():
        target = g["target"].most_common(1)[0][0] if g["target"] else ""
        ptexts = " ".join(prompts.get(p, {}).get("prompt", "") for p in g["prompts"])
        page, fit = match_page(g["title"] + " " + ptexts, target, pages)
        out.append({**g, "prompts": sorted(g["prompts"]), "engines": sorted(g["engines"]), "own_page": page,
                    "fit": fit, "relationship": rel.get(g["domain"], ""),
                    "action": analyze.ACTIONS.get(g["category"], "check by hand"),
                    "score": len(g["prompts"]) * 2 + len(g["engines"]) + (5 if rel.get(g["domain"]) else 0)})
    out.sort(key=lambda x: (-x["score"], x["domain"]))
    return out


def names(engines: list) -> str:
    n = [ENGINE_NAMES.get(e, e) for e in engines]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1]


def draft(g: dict, prompts: dict, brand: str, boiler: str = "") -> str:
    engines = names(g["engines"])
    verb = "points" if len(g["engines"]) == 1 else "point"
    asked = prompts.get(g["prompts"][0], {}).get("prompt", "") if g["prompts"] else ""
    title = g["title"] or g["url"]
    page = g["own_page"] or "[your most relevant page]"
    about = boiler or f"[one sentence on what {brand} is]"
    if g["category"] in ("Forums and communities", "Other social networks", "LinkedIn", "Video"):
        return (f"No email for this one. {g['action']}. Thread: {g['url']}\n"
                f"Useful page to mention only if it answers the question: {page}")
    return "\n".join([
        f"Subject: A source for \"{title[:70]}\"",
        "",
        "Hi [first name],",
        "",
        f"I read \"{title}\". It is one of the pages {engines} {verb} to when someone asks "
        f"\"{asked[:120]}\", which is how I found it.",
        "",
        f"{about}",
        "",
        f"If it helps the next update, this page covers the same question with dated numbers: {page}",
        "Happy to send a short quote or a screenshot if that is easier.",
        "",
        "[your name]",
    ])


def write(run: str, analysis: dict, prompt_list: list, cfg: dict, top: int = 10) -> dict:
    prompts = {p["id"]: p for p in prompt_list}
    pages = own_pages()
    gl = gaps(analysis, prompts, pages, cfg)
    boiler = ""
    bp = config.home() / "boilerplate.md"
    if bp.exists():
        import re
        m = re.search(r"(?ms)^## .*?25.*?\n+(.+?)(\n## |\Z)", bp.read_text())
        boiler = m.group(1).strip() if m else ""
    brand = cfg["brand"]["name"]
    # Clusters: categories with share of citations
    cats = collections.Counter()
    for d in analysis["domains"]:
        cats[d["category"]] += d["citations"]
    total = sum(cats.values()) or 1
    L = [f"# Activate: cited sources and outreach ({brand}, run {run})", "",
         "## Where the answers come from", "",
         "| Cluster | Citations | Share | Top domains | What to do |", "|---|---|---|---|---|"]
    for c, n in cats.most_common():
        top_d = [d for d in analysis["domains"] if d["category"] == c][:3]
        L.append(f"| {c} | {n} | {100 * n / total:.0f} % | " + ", ".join(f"{d['domain']} ({d['citations']})" for d in top_d)
                 + f" | {'not influenceable' if c in analyze.NOT_INFLUENCEABLE else analyze.ACTIONS.get(c, 'check')} |")
    L += ["", "## Priorities", "",
          "Score = 2 x prompts where the page is cited without you + number of LLMs citing it + 5 for an existing "
          "relationship.", "",
          "| # | Page | Cluster | Score | Prompts | LLMs | Your page | Fit |", "|---|---|---|---|---|---|---|---|"]
    for i, g in enumerate(gl[:40], 1):
        L.append(f"| {i} | [{g['domain']}]({g['url']}) | {g['category']} | {g['score']} | {len(g['prompts'])} | "
                 f"{len(g['engines'])} | {g['own_page'] or 'none found'} | {g['fit']} |")
    D = [f"# Outreach drafts ({brand}, run {run})", "",
         "DRAFTS ONLY. Nothing here has been sent, and this tool cannot send anything. Check every fact, find the "
         "right person, rewrite in your own words, then decide yourself.", ""]
    for i, g in enumerate(gl[:top], 1):
        D += [f"## {i}. {g['domain']} ({g['category']})", "",
              f"- Cited page: {g['url']}", f"- Cited by: {names(g['engines'])}",
              f"- Prompts: {', '.join(g['prompts'])}", f"- Your page: {g['own_page'] or 'none found, write one first'}",
              f"- Relationship: {g['relationship'] or 'none known'}", "", "```text", draft(g, prompts, brand, boiler),
              "```", ""]
    out = config.ensure_home() / "outreach"
    out.mkdir(exist_ok=True)
    (out / f"priorities-{run}.md").write_text("\n".join(L) + "\n")
    (out / f"drafts-{run}.md").write_text("\n".join(D))
    return {"gaps": len(gl), "drafts": min(top, len(gl)), "priorities": str(out / f"priorities-{run}.md"),
            "drafts_file": str(out / f"drafts-{run}.md")}
