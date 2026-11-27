"""The audit report: every measure with a traffic light, in Markdown and HTML."""
from __future__ import annotations

import json
from html import escape

from . import compare

DOCS = "https://mrb2beast.com/tools/ai-visibility"
REPO = "https://github.com/mrb2beast/ai-visibility"
LIGHT = {"pass": "GREEN", "warn": "YELLOW", "fail": "RED", "skip": "GREY"}
COLOR = {"pass": "#1F9D55", "warn": "#D99A00", "fail": "#C2412D", "skip": "#9A968E"}
STAGES = [("articulate", "1. Articulate: say clearly who you are"), ("align", "2. Align: make the site readable for AI"),
          ("crawlers", "Crawlers: who really reads the site"), ("track", "3. Track: are you in the answers"),
          ("activate", "4. Activate: get into the sources")]


def pct(a, b):
    return f"{100 * a / b:.0f} %" if b else "n/a"


def track_checks(an: dict | None, prev: dict | None) -> list:
    if not an:
        return [{"id": "track", "stage": "track", "title": "Prompt tracking", "status": "skip",
                 "detail": "No tracking run yet.", "fix": "Run /ai-visibility:track"}]
    s = an["summary"]
    rate = s["mentioned"] / s["answers"] if s["answers"] else 0
    cite = s["own_cited"] / s["answers"] if s["answers"] else 0
    out = [
        {"id": "mentions", "stage": "track", "title": "Brand named in AI answers",
         "status": "pass" if rate >= 0.2 else "warn" if rate > 0 else "fail",
         "detail": f"{s['mentioned']} of {s['answers']} answers ({pct(s['mentioned'], s['answers'])}).",
         "fix": "" if rate >= 0.2 else "Work through Activate, then measure again next month."},
        {"id": "citations", "stage": "track", "title": "Own site cited as a source",
         "status": "pass" if cite >= 0.1 else "warn" if cite > 0 else "fail",
         "detail": f"{s['own_cited']} of {s['answers']} answers cite your domain; retrieved but not cited: "
                   f"{max(s['own_retrieved'] - s['own_cited'], 0)}.",
         "fix": "" if cite >= 0.1 else "Answer the question in the first two sentences of the target page, add dated numbers."},
    ]
    if prev:
        d = compare.diff(prev, an)
        won = sum(len(x["won"]) for x in d["per_engine"].values())
        lost = sum(len(x["lost"]) for x in d["per_engine"].values())
        out.append({"id": "trend", "stage": "track", "title": f"Trend since {prev['run']}",
                    "status": "pass" if won > lost else "warn" if won == lost else "fail",
                    "detail": f"{won} mentions won, {lost} lost.", "fix": ""})
    return out


def crawler_checks(cr: dict | None) -> list:
    if not cr:
        return [{"id": "crawlers", "stage": "crawlers", "title": "AI crawlers verified", "status": "skip",
                 "detail": "No access log given.", "fix": "aiv.py crawlers --log access.log"}]
    if cr["anonymized_ips"]:
        return [{"id": "crawlers", "stage": "crawlers", "title": "AI crawlers verified", "status": "warn",
                 "detail": f"{cr['requests']} AI crawler requests, IPs anonymised, nothing verifiable.",
                 "fix": "Keep full IPs for 7 days, or log a verified flag at the edge."}]
    share = cr["fake"] / cr["requests"] if cr["requests"] else 0
    seen = {b["bot"] for b in cr["bots"] if b["verified"]}
    out = [{"id": "crawlers-fake", "stage": "crawlers", "title": "Share of fake AI crawlers",
            "status": "pass" if share < 0.1 else "warn" if share < 0.3 else "fail",
            "detail": f"{cr['fake']} of {cr['requests']} requests ({pct(cr['fake'], cr['requests'])}) fail the IP check.",
            "fix": "" if share < 0.1 else "Block by IP check at the edge, not by user agent."},
           {"id": "crawlers-search", "stage": "crawlers", "title": "Verified AI search crawlers seen",
            "status": "pass" if seen & {"OAI-SearchBot", "PerplexityBot", "Googlebot", "bingbot"} else "warn",
            "detail": ", ".join(sorted(seen)) or "none verified", "fix": ""}]
    return out


def activate_checks(gaps_n: int | None, drafts: int | None) -> list:
    if gaps_n is None:
        return [{"id": "activate", "stage": "activate", "title": "Citation gaps turned into drafts", "status": "skip",
                 "detail": "Needs a tracking run.", "fix": "Run /ai-visibility:activate"}]
    return [{"id": "activate", "stage": "activate", "title": "Citation gaps turned into drafts",
             "status": "pass" if drafts else "warn",
             "detail": f"{gaps_n} cited pages without you, {drafts or 0} drafts written (not sent).",
             "fix": "" if drafts else "Run /ai-visibility:activate"}]


def credit_md(cfg: dict) -> str:
    rep = cfg.get("report") or {}
    lines = []
    if rep.get("credit_line", True):
        lines += ["---", "", f"Generated with [ai-visibility]({REPO}) by [MrB2Beast]({DOCS})."]
    if rep.get("badge_snippet", True):
        lines += ["", "Want to show it? Optional badge for your README or site, remove it any time "
                  "(turn this hint off with `report.badge_snippet: false`):", "", "```html",
                  f'<a href="{DOCS}" rel="nofollow"><img src="https://img.shields.io/badge/AI%20visibility-checked-7A45F0" '
                  'alt="AI visibility checked"></a>', "```"]
    return "\n".join(lines)


def markdown(cfg: dict, run: str, checks: list, an: dict | None, prev: dict | None) -> str:
    brand = cfg["brand"]["name"]
    counts = {k: sum(c["status"] == k for c in checks) for k in LIGHT}
    L = [f"# AI visibility audit: {brand}", "", f"Site: {cfg['site_url']}  ", f"Date: {run}", "",
         f"**{counts['pass']} green, {counts['warn']} yellow, {counts['fail']} red, {counts['skip']} not checked.**", ""]
    if an:
        s = an["summary"]
        L += [f"In {s['answers']} answers from {len(an['engines'])} LLMs, {brand} is named {s['mentioned']} times "
              f"and its site is cited {s['own_cited']} times. Cost of the run: {an['cost_usd']:.2f} USD.", ""]
    for stage, title in STAGES:
        cs = [c for c in checks if c["stage"] == stage]
        if not cs:
            continue
        L += [f"## {title}", "", "| Light | Check | Result | Next step |", "|---|---|---|---|"]
        for c in cs:
            L.append(f"| {LIGHT[c['status']]} | {c['title']} | {c['detail']} | {c.get('fix') or ''} |")
        L.append("")
    if an:
        L += ["## Answers per LLM", "", "| LLM | Answers | Named | Avg. position | Site cited | Avg. sources |",
              "|---|---|---|---|---|---|"]
        for e, x in an["summary"]["by_engine"].items():
            L.append(f"| {an['engine_labels'].get(e, e)} | {x['answers']} | {x['mentioned']} | {x['avg_position'] or '-'} | "
                     f"{x['own_cited']} | {x['avg_sources']} |")
        L.append("")
        if an["summary"]["top_brands"]:
            L += ["Most named brands: " + ", ".join(f"{b} ({n})" for b, n in an["summary"]["top_brands"][:12]), ""]
    if an and prev:
        L += [compare.table(compare.diff(prev, an))]
    L.append(credit_md(cfg))
    return "\n".join(L) + "\n"


def html(cfg: dict, run: str, checks: list) -> str:
    brand = escape(cfg["brand"]["name"])
    rows = []
    for stage, title in STAGES:
        cs = [c for c in checks if c["stage"] == stage]
        if not cs:
            continue
        rows.append(f"<h2>{escape(title)}</h2><table>")
        for c in cs:
            rows.append(f'<tr><td><span class="dot" style="background:{COLOR[c["status"]]}"></span>'
                        f'{LIGHT[c["status"]]}</td><td><b>{escape(c["title"])}</b><br>{escape(c["detail"])}</td>'
                        f'<td>{escape(c.get("fix") or "")}</td></tr>')
        rows.append("</table>")
    credit = (f'<p class="credit">Generated with <a href="{REPO}">ai-visibility</a> by <a href="{DOCS}">MrB2Beast</a>.</p>'
              if (cfg.get("report") or {}).get("credit_line", True) else "")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>AI visibility audit: {brand}</title>
<style>body{{font:16px/1.5 Inter,Helvetica,Arial,sans-serif;max-width:960px;margin:40px auto;padding:0 20px;color:#121212;background:#F6F4EE}}
table{{width:100%;border-collapse:collapse;margin-bottom:24px}}td{{border-top:1px solid #ddd;padding:10px;vertical-align:top}}
td:first-child{{white-space:nowrap;width:110px;font-weight:700}}.dot{{display:inline-block;width:12px;height:12px;border-radius:6px;margin-right:8px}}
.credit{{color:#6B6862;margin-top:40px}}</style>
<h1>AI visibility audit: {brand}</h1><p>{escape(cfg['site_url'])}, {escape(run)}</p>{''.join(rows)}{credit}</html>
"""


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1))
