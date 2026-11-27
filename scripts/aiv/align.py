"""Checks for the technical side: robots.txt, llms.txt, structured data, About page, firewall.

Checks only read your public site. Suggested fixes are written to .ai-visibility/suggestions/, never into
your site. Applying them is a separate step that you confirm.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import config
from .util import get_text, http

SEARCH_BOTS = ["OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Perplexity-User", "Claude-SearchBot", "Claude-User",
               "Googlebot", "bingbot", "Applebot"]
TRAINING_BOTS = ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended", "CCBot", "meta-externalagent"]
# Disallows of these paths are normal housekeeping, not a visibility problem.
PRIVATE = re.compile(r"^/?(admin|wp-admin|api|login|logout|signin|signup|account|cart|checkout|preview|draft|private|"
                     r"tmp|search|_next|cgi-bin|dashboard|user|users|internal|staging)\b", re.I)
BOT_UA = "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; OAI-SearchBot/1.0; +https://openai.com/searchbot"


def check(cid, stage, title, status, detail, fix=""):
    return {"id": cid, "stage": stage, "title": title, "status": status, "detail": detail, "fix": fix}


# ---------------------------------------------------------------- robots.txt

def robots_groups(text: str) -> list:
    """[(agents, [(directive, value)])] in file order."""
    groups, agents, rules, last_was_agent = [], [], [], False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = [x.strip() for x in line.split(":", 1)]
        k = k.lower()
        if k == "user-agent":
            if not last_was_agent and agents:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(v.lower())
            last_was_agent = True
        elif k in ("allow", "disallow"):
            rules.append((k, v))
            last_was_agent = False
    if agents:
        groups.append((agents, rules))
    return groups


def robots_status(text: str, bot: str) -> tuple[str, bool]:
    """('allowed' | 'blocked' | 'partly blocked', named_explicitly) for the site root."""
    groups = robots_groups(text)
    named = [r for a, r in groups if bot.lower() in a]
    rules = [x for r in named for x in r] if named else [x for a, r in groups if "*" in a for x in r]
    full = any(k == "disallow" and v == "/" for k, v in rules)
    allow_root = any(k == "allow" and v in ("/", "/$", "") for k, v in rules)
    if full and not allow_root:
        return "blocked", bool(named)
    if any(k == "disallow" and v and not PRIVATE.search(v) for k, v in rules):
        return "partly blocked", bool(named)
    return "allowed", bool(named)


def check_robots(status: int, text: str) -> list:
    if status != 200:
        return [check("robots", "align", "robots.txt reachable", "fail", f"robots.txt answered HTTP {status or 'no answer'}",
                      "Serve a robots.txt at the site root. Template: suggestions/robots-ai.txt")]
    out = []
    blocked = [b for b in SEARCH_BOTS if robots_status(text, b)[0] == "blocked"]
    partly = [b for b in SEARCH_BOTS if robots_status(text, b)[0] == "partly blocked"]
    if blocked:
        out.append(check("robots-search", "align", "AI search crawlers can read the site", "fail",
                         "Blocked: " + ", ".join(blocked), "Allow these user agents, they decide whether you can be cited."))
    elif partly:
        out.append(check("robots-search", "align", "AI search crawlers can read the site", "warn",
                         "Partly blocked: " + ", ".join(partly), "Check that the blocked paths hold nothing you want cited."))
    else:
        out.append(check("robots-search", "align", "AI search crawlers can read the site", "pass",
                         "All " + str(len(SEARCH_BOTS)) + " search and user-fetch crawlers are allowed."))
    undecided = [b for b in TRAINING_BOTS if not robots_status(text, b)[1]]
    if undecided:
        out.append(check("robots-training", "align", "Training crawlers have an explicit rule", "warn",
                         "No own rule for: " + ", ".join(undecided),
                         "Decide per bot (allow or disallow) and write it down, so the choice is deliberate."))
    else:
        out.append(check("robots-training", "align", "Training crawlers have an explicit rule", "pass",
                         "Every training crawler has its own rule."))
    has_sitemap = bool(re.search(r"(?im)^\s*sitemap\s*:\s*\S+", text))
    out.append(check("robots-sitemap", "align", "robots.txt points to the sitemap", "pass" if has_sitemap else "warn",
                     "Sitemap line found." if has_sitemap else "No Sitemap line.",
                     "" if has_sitemap else "Add: Sitemap: https://<your-domain>/sitemap.xml"))
    return out


# ---------------------------------------------------------------- llms.txt

def check_llms(status: int, text: str) -> dict:
    if status != 200 or not text.strip():
        return check("llms", "align", "llms.txt exists", "warn", "No /llms.txt.",
                     "Optional, but cheap: a markdown map of your best pages. Draft: suggestions/llms.txt. "
                     "Google says its search does not use it, so treat it as a bonus, not a fix.")
    if text.lstrip().lower().startswith("<!doctype") or "<html" in text[:500].lower():
        return check("llms", "align", "llms.txt exists", "fail", "/llms.txt returns HTML (probably your 404 page).",
                     "Serve it as text/plain or text/markdown.")
    problems = []
    if not re.match(r"\s*# \S", text):
        problems.append("no H1 title in the first line")
    if not re.search(r"(?m)^> \S", text):
        problems.append("no one-line summary (> ...)")
    links = re.findall(r"\[[^\]]+\]\((https?://[^)]+)\)", text)
    if len(links) < 3:
        problems.append(f"only {len(links)} links")
    if problems:
        return check("llms", "align", "llms.txt follows the format", "warn", "; ".join(problems),
                     "Start with '# Name', a '> summary' line, then sections of '- [Title](url): note'.")
    return check("llms", "align", "llms.txt follows the format", "pass", f"H1, summary and {len(links)} links.")


# ---------------------------------------------------------------- structured data

def jsonld_items(html: str) -> list:
    out = []
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.I | re.S):
        try:
            d = json.loads(m.group(1).strip())
        except ValueError:
            continue
        stack = d if isinstance(d, list) else [d]
        while stack:
            x = stack.pop()
            if isinstance(x, dict):
                if "@graph" in x:
                    stack.extend(x["@graph"] if isinstance(x["@graph"], list) else [x["@graph"]])
                out.append(x)
            elif isinstance(x, list):
                stack.extend(x)
    return out


def _types(x: dict) -> set:
    t = x.get("@type")
    return set(t if isinstance(t, list) else [t]) if t else set()


def check_schema(html: str, brand: str, variants: list | None = None) -> list:
    items = jsonld_items(html)
    ent = [x for x in items if _types(x) & {"Organization", "Corporation", "LocalBusiness", "Person", "Brand",
                                             "SoftwareApplication", "NewsMediaOrganization"}]
    if not ent:
        return [check("schema-entity", "align", "Home page names the entity in structured data", "fail",
                      f"{len(items)} JSON-LD blocks, none of type Organization or Person.",
                      "Add Organization (or Person) JSON-LD with name, url, logo, description and sameAs. "
                      "Draft: suggestions/organization.jsonld")]
    e = ent[0]
    miss = [k for k in ("name", "url", "description") if not e.get(k)]
    if not (e.get("logo") or e.get("image")):
        miss.append("logo or image")
    same = e.get("sameAs") or []
    same = [same] if isinstance(same, str) else same
    out = []
    names = [brand] + [v.lstrip("~") for v in variants or [] if "." not in v]
    name_ok = any(n.lower() in str(e.get("name", "")).lower() for n in names)
    status = "pass" if not miss and name_ok else "warn"
    detail = f"{sorted(_types(e))[0]} found" + (f", missing: {', '.join(miss)}" if miss else "") + \
             ("" if name_ok else f", name '{e.get('name')}' does not contain '{brand}'")
    out.append(check("schema-entity", "align", "Home page names the entity in structured data", status, detail,
                     "" if status == "pass" else "Complete the fields; use the exact brand name everywhere."))
    out.append(check("schema-sameas", "align", "Entity links to its other profiles (sameAs)",
                     "pass" if len(same) >= 2 else "warn", f"{len(same)} sameAs links.",
                     "" if len(same) >= 2 else "List your profiles (LinkedIn, X, GitHub, YouTube, Crunchbase, Wikidata)."))
    return out


def check_about(status: int, html: str, brand: str) -> dict:
    if status != 200:
        return check("about", "align", "About page exists", "fail", f"About page answered HTTP {status or 'no answer'}.",
                     "Write an About page: who, what, for whom, proof with dates, links to profiles.")
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    words = len(text.split())
    problems = []
    if brand.lower() not in text.lower():
        problems.append("brand name missing")
    if words < 150:
        problems.append(f"only {words} words")
    if not re.search(r"\b(19|20)\d\d\b", text):
        problems.append("no year or date (proof needs dates)")
    if problems:
        return check("about", "align", "About page explains the entity", "warn", "; ".join(problems),
                     "Use the 100-word boilerplate as the opening paragraph.")
    return check("about", "align", "About page explains the entity", "pass", f"{words} words, brand named, dated.")


def check_firewall(normal: int, as_bot: int) -> dict:
    if normal == 200 and as_bot in (401, 403, 429, 503):
        return check("firewall", "align", "Firewall lets AI crawlers through", "fail",
                     f"Home page: HTTP 200 for a browser, HTTP {as_bot} for an AI crawler user agent.",
                     "Check bot protection in your CDN (for example Bot Fight Mode) and allow verified AI crawlers.")
    if normal != 200:
        return check("firewall", "align", "Firewall lets AI crawlers through", "skip", f"Home page HTTP {normal}.")
    return check("firewall", "align", "Firewall lets AI crawlers through", "pass", "Same answer for browser and crawler.")


def check_noindex(html: str) -> dict:
    m = re.search(r'<meta[^>]+name=["\']robots["\'][^>]+content=["\']([^"\']+)', html, re.I)
    if m and "noindex" in m.group(1).lower():
        return check("noindex", "align", "Home page is indexable", "fail", "meta robots noindex on the home page.",
                     "Remove noindex.")
    return check("noindex", "align", "Home page is indexable", "pass", "No noindex.")


# ---------------------------------------------------------------- articulate files

def check_articulate(h: Path) -> list:
    out = []
    p = h / "positioning.md"
    if not p.exists():
        out.append(check("positioning", "articulate", "Positioning written down (7 fields)", "fail", "No positioning.md.",
                         "Run /ai-visibility:articulate"))
    else:
        t = p.read_text()
        filled = len(re.findall(r"(?m)^## ", t))
        todo = len(re.findall(r"TODO|\?\?\?", t))
        st = "pass" if filled >= 7 and not todo else "warn"
        out.append(check("positioning", "articulate", "Positioning written down (7 fields)", st,
                         f"{filled} fields, {todo} open.", "" if st == "pass" else "Fill every field with one clear sentence."))
    b = h / "boilerplate.md"
    if not b.exists():
        out.append(check("boilerplate", "articulate", "Boilerplate in three lengths", "fail", "No boilerplate.md.",
                         "Run /ai-visibility:articulate"))
    else:
        n = len(re.findall(r"(?mi)^## .*(25|50|100)", b.read_text()))
        out.append(check("boilerplate", "articulate", "Boilerplate in three lengths", "pass" if n >= 3 else "warn",
                         f"{n} of 3 lengths."))
    tm = h / "topic-map.md"
    out.append(check("topics", "articulate", "Topic map", "pass" if tm.exists() else "warn",
                     "topic-map.md found." if tm.exists() else "No topic-map.md.",
                     "" if tm.exists() else "Run /ai-visibility:articulate"))
    return out


# ---------------------------------------------------------------- run against a live site

def run(cfg: dict, fetch=get_text) -> list:
    site = cfg["site_url"].rstrip("/")
    brand = cfg["brand"]["name"]
    st, robots = fetch(site + "/robots.txt")
    checks = check_robots(st, robots)
    st, llms = fetch(site + "/llms.txt")
    checks.append(check_llms(st, llms))
    st_home, home_html = fetch(site + "/")
    checks += check_schema(home_html, brand, cfg["brand"].get("variants")) if st_home == 200 else \
        [check("schema-entity", "align", "Home page names the entity in structured data", "skip", f"HTTP {st_home}")]
    checks.append(check_noindex(home_html))
    try:
        st_bot = http(site + "/", headers={"User-Agent": BOT_UA}, timeout=20, tries=1)[0]
    except RuntimeError:
        st_bot = 0
    checks.append(check_firewall(st_home, st_bot))
    about = cfg.get("about_url") or site + "/about"
    st, html = fetch(about)
    checks.append(check_about(st, html, brand))
    st, _ = fetch(cfg.get("sitemap_url") or site + "/sitemap.xml")
    checks.append(check("sitemap", "align", "Sitemap reachable", "pass" if st == 200 else "fail", f"HTTP {st}"))
    return checks


def suggestions(cfg: dict, pages: list | None = None) -> list:
    """Write drafts to .ai-visibility/suggestions/. Returns the paths. Never touches the site."""
    h = config.ensure_home() / "suggestions"
    h.mkdir(exist_ok=True)
    tpl = Path(__file__).resolve().parents[2] / "templates"
    site = cfg["site_url"].rstrip("/")
    robots = (tpl / "robots-ai.txt").read_text().replace("https://example.com", site)
    (h / "robots-ai.txt").write_text(robots)
    boiler = ""
    bp = config.home() / "boilerplate.md"
    if bp.exists():
        m = re.search(r"(?ms)^## .*?25.*?\n+(.+?)(\n## |\Z)", bp.read_text())
        boiler = m.group(1).strip() if m else ""
    lines = [f"# {cfg['brand']['name']}", "", f"> {boiler or 'One sentence: who you are, what you do, for whom.'}", "",
             "## Key pages", ""]
    for p in (pages or [])[:25]:
        lines.append(f"- [{p['topic'] or p['url']}]({p['url']})")
    if not pages:
        lines += [f"- [About]({site}/about): who is behind it", f"- [Home]({site}/): what it is"]
    (h / "llms.txt").write_text("\n".join(lines) + "\n")
    org = {"@context": "https://schema.org", "@type": "Organization", "name": cfg["brand"]["name"], "url": site + "/",
           "logo": site + "/logo.png", "description": boiler or "TODO", "sameAs": ["TODO profile URL", "TODO profile URL"]}
    (h / "organization.jsonld").write_text(json.dumps(org, indent=2) + "\n")
    return [str(h / n) for n in ("robots-ai.txt", "llms.txt", "organization.jsonld")]
