"""Builds the example report in examples/brambleworth/ for a made-up brand, with no network and no keys.

Brambleworth, Inkwell, Papertrail and every *.example domain are invented. The answers are synthetic and only show
what the report looks like.

    python3 examples/make_example.py
"""
import json
import os
import random
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
OUT = ROOT / "examples" / "brambleworth"

tmp = Path(tempfile.mkdtemp())
os.environ["AIV_HOME"] = str(tmp)
for k in ("OPENAI_API_KEY", "PERPLEXITY_API_KEY", "GEMINI_API_KEY"):
    os.environ[k] = "example"

from aiv import activate, align, cli, config, report, track  # noqa: E402

CFG = {
    "brand": {"name": "Brambleworth", "variants": ["~brambleworth"]},
    "own_domains": ["brambleworth.example"], "site_url": "https://brambleworth.example",
    "sitemap_url": "https://brambleworth.example/sitemap.xml", "about_url": "https://brambleworth.example/about",
    "engines": ["openai", "perplexity", "gemini"],
    "competitors": {"Inkwell": ["Inkwell"], "Papertrail": ["Papertrail"], "Quillstack": ["Quillstack"]},
    "competitor_domains": {"inkwell.example": "Inkwell", "papertrail.example": "Papertrail"},
    "budget": {"max_usd_per_run": 2.0, "max_usd_per_month": 5.0},
}
(tmp / "config.json").write_text(json.dumps(CFG))
PAGES = [{"url": "https://brambleworth.example/" + s, "topic": s.replace("-", " ")} for s in
         ("notes-app-for-small-teams", "share-meeting-notes", "inkwell-vs-brambleworth", "offline-notes-app")]
(tmp / "pages.json").write_text(json.dumps(PAGES))
PROMPTS = [
    {"id": "P-001", "kind": "short", "prompt": "best notes app for small teams", "target_url": PAGES[0]["url"]},
    {"id": "P-002", "kind": "short", "prompt": "offline notes app", "target_url": PAGES[3]["url"]},
    {"id": "P-003", "kind": "short", "prompt": "Inkwell alternatives", "target_url": PAGES[2]["url"]},
    {"id": "P-004", "kind": "long", "prompt": "I run a five-person agency. How do we share meeting notes without "
                                              "another Slack channel?", "target_url": PAGES[1]["url"]},
    {"id": "P-005", "kind": "long", "prompt": "I'm a team lead choosing between Inkwell and Papertrail. Which one "
                                              "fits a small remote team, and why?", "target_url": PAGES[2]["url"]},
    {"id": "P-006", "kind": "long", "prompt": "Which notes app works well offline on a plane and syncs later?",
     "target_url": PAGES[3]["url"]},
]
(tmp / "prompts.json").write_text(json.dumps({"prompts": PROMPTS}))
SOURCES = ["https://listicles.example/best-notes-apps-2026", "https://guides.example/meeting-notes-for-teams",
           "https://www.reddit.com/r/productivity/comments/example", "https://inkwell.example/blog/why-inkwell",
           "https://technews.example/notes-apps-compared", "https://reviews.example/category/notes",
           "https://brambleworth.example/offline-notes-app"]


def fake(month):
    rnd = random.Random(month)

    def ask(engine, prompt, cfg, env):
        named = ["Inkwell", "Papertrail"]
        if month == "2026-11-04" and rnd.random() < 0.4 or month == "2026-10-04" and rnd.random() < 0.15:
            named.insert(rnd.randint(1, 2), "Brambleworth")
        cites = rnd.sample(SOURCES[:6], 3) + ([SOURCES[6]] if month == "2026-11-04" and prompt["id"] == "P-006" else [])
        text = "Good options: " + ", ".join(named) + "."
        return {"provider": "own_keys", "engine": "perplexity", "raw": {
            "choices": [{"message": {"content": text}}], "citations": cites,
            "search_results": [{"url": u, "title": u.split("/")[-1].replace("-", " ")} for u in cites],
            "usage": {"cost": {"total_cost": {"openai": 0.012, "perplexity": 0.006, "gemini": 0.03}[engine]}}}}
    return ask


cfg = config.load_config()
for month in ("2026-10-04", "2026-11-04"):
    track.run(month, PROMPTS, cfg["engines"], cfg, parallel=1, ask=fake(month))
    an = track.analyze_run(month, cfg)
    for r in an["rows"]:
        r["engine"] = r["engine"]
activate.write("2026-11-04", track.load_analysis("2026-11-04"), PROMPTS, cfg)
(tmp / "positioning.md").write_text("".join(f"## {i}\nx\n" for i in range(7)))
(tmp / "boilerplate.md").write_text("## 25 words\nBrambleworth is a notes app for small teams.\n## 50 words\nx\n## 100 words\nx\n")

SITE = {"/robots.txt": (200, "User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"),
        "/llms.txt": (404, ""),
        "/": (200, '<script type="application/ld+json">{"@type":"Organization","name":"Brambleworth",'
                   '"url":"https://brambleworth.example","description":"Notes for small teams","logo":"/l.png",'
                   '"sameAs":["https://social.example/brambleworth"]}</script>'),
        "/about": (404, ""), "/sitemap.xml": (200, "<urlset/>")}
align.http = lambda *a, **k: (200, b"", {})
checks = align.check_articulate(tmp) + align.run(cfg, fetch=lambda u: SITE.get(u.replace(cfg["site_url"], ""), (404, "")))
an, prev = track.load_analysis("2026-11-04"), track.load_analysis("2026-10-04")
log = (ROOT / "tests" / "fixtures" / "access.log").read_text().splitlines()
import ipaddress  # noqa: E402
from aiv import crawlers  # noqa: E402
cr = crawlers.check(log, lists={"openai-searchbot": [ipaddress.ip_network("52.230.152.0/24")], "openai-gptbot": [],
                                "googlebot": [ipaddress.ip_network("66.249.64.0/19")]}, resolver=lambda ip, s: False)
checks += cli.crawler_and_rest(an, prev, cr, cfg, "2026-11-04")

shutil.rmtree(OUT, ignore_errors=True)
OUT.mkdir(parents=True)
(OUT / "audit-report.md").write_text(report.markdown(cfg, "2026-11-04", checks, an, prev))
(OUT / "audit-report.html").write_text(report.html(cfg, "2026-11-04", checks))
from aiv import compare  # noqa: E402
(OUT / "compare.svg").write_text(compare.svg(compare.diff(prev, an)))
(OUT / "crawlers.md").write_text(crawlers.render(cr, "brambleworth.example"))
shutil.copy(tmp / "outreach" / "drafts-2026-11-04.md", OUT / "outreach-drafts.md")
shutil.copy(tmp / "outreach" / "priorities-2026-11-04.md", OUT / "priorities.md")
shutil.rmtree(tmp)
print("written:", ", ".join(sorted(p.name for p in OUT.iterdir())))
