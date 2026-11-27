"""Command line for the ai-visibility plugin. Every command prints a JSON summary and writes files only
inside .ai-visibility/ (or AIV_HOME)."""
from __future__ import annotations

import argparse
import collections
import json
import re
import shutil
import sys
from pathlib import Path

from . import activate, align, compare, config, crawlers, engines, prompts, report, track
from .util import tokens

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"


def out(d):
    print(json.dumps(d, ensure_ascii=False, indent=1))


def cmd_init(a):
    h = config.ensure_home()
    c = h / "config.json"
    if c.exists() and not a.force:
        return out({"exists": str(c)})
    cfg = json.loads((TEMPLATES / "config.example.json").read_text())
    if a.brand:
        cfg["brand"] = {"name": a.brand, "variants": ["~" + a.brand]}
    if a.site:
        site = a.site.rstrip("/")
        dom = re.sub(r"^https?://(www\.)?", "", site).split("/")[0]
        cfg.update(site_url=site, sitemap_url=site + "/sitemap.xml", about_url=site + "/about", own_domains=[dom])
        cfg["brand"]["variants"].append("~" + dom)
    c.write_text(json.dumps(cfg, ensure_ascii=False, indent=1))
    shutil.copy(TEMPLATES / "env.example", h / ".env.example")
    out({"created": str(c), "next": "fill brand, competitors and engines, put keys into .ai-visibility/.env"})


def cmd_scan(a):
    """Material for Articulate: files worth reading and the words the project uses most."""
    root = Path(a.root).resolve()
    pick, words = [], collections.Counter()
    pat = re.compile(r"(readme|about|index|home|pricing|product|features|landing|faq|press|team)", re.I)
    skip = {"node_modules", ".git", "dist", "build", ".next", "vendor", ".ai-visibility", "venv", ".venv"}
    for p in root.rglob("*"):
        if any(s in p.parts for s in skip) or not p.is_file() or p.stat().st_size > 400_000:
            continue
        if p.suffix.lower() not in (".md", ".mdx", ".html", ".tsx", ".jsx", ".astro", ".vue", ".txt", ".json"):
            continue
        if pat.search(p.name) or p.name.lower() == "package.json":
            pick.append(str(p.relative_to(root)))
        if p.suffix.lower() in (".md", ".mdx", ".html"):
            t = p.read_text(errors="replace")
            for h in re.findall(r"(?m)^#{1,3} (.+)$|<h[1-3][^>]*>(.*?)</h[1-3]>", t):
                words.update(tokens(" ".join(h)))
    out({"read_first": sorted(pick)[:40], "frequent_heading_words": words.most_common(40)})


def _cfg_prompts(a):
    cfg = config.load_config()
    ps = config.load_prompts()
    if getattr(a, "prompts", ""):
        ids = set(a.prompts.split(","))
        ps = [p for p in ps if p["id"] in ids]
    eng = [e for e in (a.engines.split(",") if getattr(a, "engines", "") else cfg["engines"]) if e]
    for e in eng:
        if e not in engines.ENGINES:
            raise SystemExit(f"Unknown engine {e}. Known: {', '.join(engines.ENGINES)}")
    return cfg, ps, eng


def cmd_prompts(a):
    cfg = config.load_config()
    out(prompts.generate(cfg, Path(a.gsc) if a.gsc else None, a.max, 0 if a.no_fetch else 40, a.audience))


def cmd_estimate(a):
    cfg, ps, eng = _cfg_prompts(a)
    out(track.estimate(a.run, ps, eng, cfg))


def cmd_track(a):
    cfg, ps, eng = _cfg_prompts(a)
    est = track.estimate(a.run, ps, eng, cfg)
    if not a.yes:
        return out({**est, "note": "Nothing was asked. Re-run with --yes to spend up to the estimate."})
    res = track.run(a.run, ps, eng, cfg, a.parallel)
    an = track.analyze_run(a.run, cfg)
    out({**res, "summary": {k: an["summary"][k] for k in ("answers", "mentioned", "own_cited")},
         "analysis": str(track.run_dir(a.run) / "analysis.json")})


def cmd_analyze(a):
    cfg = config.load_config()
    an = track.analyze_run(a.run, cfg)
    out({"summary": an["summary"], "top_domains": an["domains"][:15]})


def _previous(run):
    earlier = [r for r in track.runs() if r < run]
    return track.load_analysis(earlier[-1]) if earlier else None


def cmd_compare(a):
    cfg = config.load_config()
    rs = track.runs()
    after = a.after or (rs[-1] if rs else None)
    before = a.before or next((r for r in reversed(rs) if r < (after or "")), None)
    if not (before and after):
        raise SystemExit("Need two analysed runs. Found: " + ", ".join(rs or ["none"]))
    d = compare.diff(track.load_analysis(before), track.load_analysis(after))
    rep = config.ensure_home() / "reports"
    rep.mkdir(exist_ok=True)
    (rep / f"compare-{before}-{after}.md").write_text(compare.table(d))
    image = compare.svg(d, (cfg.get("report") or {}).get("credit_line", True))
    (rep / f"compare-{before}-{after}.svg").write_text(image)
    has_png = compare.png(image, rep / f"compare-{before}-{after}.png")
    out({**{k: d[k] for k in ("before", "after", "compared_answers")},
         "per_engine": {e: {k: (len(v) if isinstance(v, list) else v) for k, v in x.items()} for e, x in d["per_engine"].items()},
         "files": [str(rep / f"compare-{before}-{after}.md"), str(rep / f"compare-{before}-{after}.svg")]
         + ([str(rep / f"compare-{before}-{after}.png")] if has_png else [])})


def cmd_crawlers(a):
    cfg = config.load_config()
    lines = []
    for f in a.log:
        lines += crawlers.read_log(Path(f))
    host = a.host or (cfg.get("own_domains") or [""])[0]
    res = crawlers.check(lines, host)
    rep = config.ensure_home() / "reports"
    rep.mkdir(exist_ok=True)
    (rep / f"crawlers-{config.today()}.md").write_text(crawlers.render(res, host))
    (rep / f"crawlers-{config.today()}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    out({k: res[k] for k in ("requests", "verified", "fake", "unverifiable", "anonymized_ips")} |
        {"report": str(rep / f"crawlers-{config.today()}.md")})


def cmd_align(a):
    cfg = config.load_config()
    checks = align.check_articulate(config.home()) + align.run(cfg)
    files = align.suggestions(cfg, activate.own_pages())
    rep = config.ensure_home() / "reports"
    rep.mkdir(exist_ok=True)
    (rep / f"align-{config.today()}.json").write_text(json.dumps(checks, ensure_ascii=False, indent=1))
    out({"checks": checks, "suggestions": files,
         "note": "Suggestions are drafts in .ai-visibility/suggestions/. Nothing on the site was changed."})


def cmd_activate(a):
    cfg = config.load_config()
    run = a.run if a.run in track.runs() else (track.runs() or [None])[-1]
    if not run:
        raise SystemExit("No analysed run. Run track first.")
    out(activate.write(run, track.load_analysis(run), config.load_prompts(only_active=False), cfg, a.top))


def cmd_audit(a):
    cfg = config.load_config()
    rs = track.runs()
    run = a.run if a.run in rs else (rs[-1] if rs else None)
    an = track.load_analysis(run) if run else None
    prev = _previous(run) if run else None
    checks = align.check_articulate(config.home()) + align.run(cfg)
    cr = None
    if a.log:
        lines = []
        for f in a.log:
            lines += crawlers.read_log(Path(f))
        cr = crawlers.check(lines, (cfg.get("own_domains") or [""])[0])
    else:
        old = sorted((config.home() / "reports").glob("crawlers-*.json")) if (config.home() / "reports").exists() else []
        cr = json.loads(old[-1].read_text()) if old else None
    checks += crawler_and_rest(an, prev, cr, cfg, run)
    date = config.today()
    rep = config.ensure_home() / "reports"
    rep.mkdir(exist_ok=True)
    md = report.markdown(cfg, date, checks, an, prev)
    (rep / f"audit-{date}.md").write_text(md)
    (rep / f"audit-{date}.html").write_text(report.html(cfg, date, checks))
    counts = collections.Counter(c["status"] for c in checks)
    out({"green": counts["pass"], "yellow": counts["warn"], "red": counts["fail"], "grey": counts["skip"],
         "report": str(rep / f"audit-{date}.md"), "html": str(rep / f"audit-{date}.html")})


def crawler_and_rest(an, prev, cr, cfg, run):
    checks = report.crawler_checks(cr) + report.track_checks(an, prev)
    if an:
        gl = activate.gaps(an, {p["id"]: p for p in config.load_prompts(only_active=False)}, activate.own_pages(), cfg)
        drafts = (config.home() / "outreach" / f"drafts-{run}.md").exists()
        checks += report.activate_checks(len(gl), min(10, len(gl)) if drafts else 0)
    else:
        checks += report.activate_checks(None, None)
    return checks


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aiv.py", description="AI visibility: articulate, align, activate, track.")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("init"); p.add_argument("--brand"); p.add_argument("--site"); p.add_argument("--force", action="store_true")
    p = sp.add_parser("scan"); p.add_argument("--root", default=".")
    p = sp.add_parser("prompts"); p.add_argument("--gsc"); p.add_argument("--max", type=int, default=24)
    p.add_argument("--audience", default=""); p.add_argument("--no-fetch", action="store_true")
    for name in ("estimate", "track"):
        p = sp.add_parser(name); p.add_argument("--run", default=config.today()); p.add_argument("--engines", default="")
        p.add_argument("--prompts", default="")
        if name == "track":
            p.add_argument("--yes", action="store_true"); p.add_argument("--parallel", type=int, default=4)
    p = sp.add_parser("analyze"); p.add_argument("--run", default=config.today())
    p = sp.add_parser("compare"); p.add_argument("--before"); p.add_argument("--after")
    p = sp.add_parser("crawlers"); p.add_argument("--log", nargs="+", required=True); p.add_argument("--host", default="")
    sp.add_parser("align")
    p = sp.add_parser("activate"); p.add_argument("--run", default=config.today()); p.add_argument("--top", type=int, default=10)
    p = sp.add_parser("audit"); p.add_argument("--run", default=config.today()); p.add_argument("--log", nargs="*")
    a = ap.parse_args(argv)
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
