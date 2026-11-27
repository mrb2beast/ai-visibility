"""Tests for ai-visibility. Standard library only: python3 -m unittest discover tests"""
import ipaddress
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

from aiv import activate, align, analyze, compare, config, crawlers, engines, prompts, report, track  # noqa: E402

FIX = HERE / "fixtures"

CFG = config._merge(config.DEFAULT_CONFIG, {
    "brand": {"name": "Brambleworth", "variants": ["~brambleworth", "~brambleworth.example"]},
    "own_domains": ["brambleworth.example"],
    "site_url": "https://brambleworth.example",
    "engines": ["openai", "perplexity", "gemini", "anthropic"],
    "competitors": {"Inkwell": {"variants": ["Inkwell", "~inkwell.example"]}, "Papertrail": ["Papertrail"]},
    "competitor_domains": {"inkwell.example": "Inkwell"},
    "budget": {"max_usd_per_run": 0.05, "max_usd_per_month": 1.0},
})


def fixture(name):
    return json.loads((FIX / name).read_text())


class TempHome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["AIV_HOME"] = self.tmp.name
        self.home = Path(self.tmp.name).resolve()

    def tearDown(self):
        os.environ.pop("AIV_HOME", None)
        self.tmp.cleanup()


class TestParsing(unittest.TestCase):
    def test_openai(self):
        p = engines.parse({"provider": "own_keys", "engine": "openai", "raw": fixture("openai.json")}, CFG)
        self.assertIn("Brambleworth", p["text"])
        self.assertEqual([q["domain"] for q in p["cited"]], ["listsite.example", "reddit.com"])
        self.assertNotIn("utm_source", p["cited"][0]["url"])
        self.assertEqual(len(p["retrieved"]), 2)
        self.assertAlmostEqual(p["usd"], 4000 / 1e6 * 0.25 + 600 / 1e6 * 2.0 + 0.01, places=6)

    def test_perplexity_uses_reported_cost(self):
        p = engines.parse({"provider": "own_keys", "engine": "perplexity", "raw": fixture("perplexity.json")}, CFG)
        self.assertEqual(p["usd"], 0.0061)
        self.assertEqual(p["cited"][0]["title"], "Notes for teams")

    def test_gemini_resolves_redirects_and_keeps_domain(self):
        p = engines.parse({"provider": "own_keys", "engine": "gemini", "raw": fixture("gemini.json")}, CFG)
        self.assertEqual(p["cited"], [{"url": "https://guides.example/notes-for-teams", "title": "guides.example",
                                       "domain": "guides.example"}])
        self.assertEqual(p["retrieved"][1]["domain"], "brambleworth.example")
        self.assertEqual(p["retrieved"][1]["url"], "")

    def test_anthropic(self):
        p = engines.parse({"provider": "own_keys", "engine": "anthropic", "raw": fixture("anthropic.json")}, CFG)
        self.assertEqual(p["cited"][0]["domain"], "news.example")
        self.assertAlmostEqual(p["usd"], 0.001 + 0.001 + 0.01)

    def test_dataforseo(self):
        p = engines.parse({"provider": "dataforseo", "engine": "openai", "raw": fixture("dfs_chatgpt.json")}, CFG)
        self.assertEqual(p["usd"], 0.004)
        self.assertEqual(p["brands"], ["Inkwell", "Quillstack"])
        self.assertEqual(len(p["cited"]), 2)


class TestAnalysis(unittest.TestCase):
    def row(self, engine, raw, prompt=None):
        prompt = prompt or {"id": "P-001", "kind": "short", "prompt": "best notes app", "target_url": ""}
        return analyze.analyze_answer(prompt, engine, engines.parse({"provider": "own_keys", "engine": engine,
                                                                     "raw": fixture(raw)}, CFG), CFG)

    def test_mention_and_position(self):
        r = self.row("openai", "openai.json")
        self.assertTrue(r["mentioned"])
        self.assertEqual(r["brands"], ["Inkwell", "Brambleworth"])
        self.assertEqual(r["position"], 2)
        self.assertFalse(r["own_cited"])
        self.assertTrue(r["own_retrieved"])

    def test_case_rules(self):
        pat = analyze.brand_pattern(["Papertrail", "~inkwell"])
        self.assertTrue(pat.search("try INKWELL"))
        self.assertFalse(pat.search("a papertrail of receipts"))
        self.assertFalse(pat.search("myinkwell.com"))

    def test_categories(self):
        c = lambda u: analyze.category(u, engines.domain(u), CFG)  # noqa: E731
        self.assertEqual(c("https://brambleworth.example/x"), "Own domain")
        self.assertEqual(c("https://inkwell.example/blog/inkwell-vs-papertrail"), "Competitor: list or comparison")
        self.assertEqual(c("https://www.reddit.com/r/x"), "Forums and communities")
        self.assertEqual(c("https://apps.apple.com/app/x"), "App stores")
        self.assertEqual(c("https://someblog.example/best-note-apps"), "Lists and comparisons (third party)")
        self.assertEqual(c("https://someblog.example/how-i-take-notes"), "Guides and blogs")
        self.assertEqual(c("https://en.wikipedia.org/wiki/Note"), "Research and reference")

    def test_domain_table_and_summary(self):
        rows = [self.row("openai", "openai.json"), self.row("perplexity", "perplexity.json")]
        dt = analyze.domain_table(rows, ["openai", "perplexity"], CFG)
        top = {d["domain"]: d for d in dt}
        self.assertEqual(top["listsite.example"]["citations"], 1)
        self.assertEqual(top["inkwell.example"]["action"], "not influenceable")
        s = analyze.summary(rows, ["openai", "perplexity"])
        self.assertEqual((s["answers"], s["mentioned"]), (2, 1))


class TestBudgetAndRun(TempHome):
    def test_cap_stops_before_first_request(self):
        ps = [{"id": f"P-{i:03d}", "prompt": f"q {i}", "kind": "short"} for i in range(20)]
        cfg = dict(CFG, engines=["openai"])
        os.environ["OPENAI_API_KEY"] = "test"
        try:
            with self.assertRaises(SystemExit):
                track.run("2026-11-27", ps, ["openai"], cfg, ask=lambda *a: self.fail("asked"))
        finally:
            os.environ.pop("OPENAI_API_KEY")

    def test_run_is_idempotent_and_logs_costs(self):
        ps = [{"id": "P-001", "prompt": "best notes app", "kind": "short"},
              {"id": "P-002", "prompt": "notes for teams", "kind": "short"}]
        calls = []

        def fake(e, p, cfg, env):
            calls.append(p["id"])
            return {"provider": "own_keys", "engine": e, "raw": fixture("perplexity.json")}
        os.environ["PERPLEXITY_API_KEY"] = "test"
        try:
            r = track.run("2026-11-27", ps, ["perplexity"], CFG, parallel=1, ask=fake)
            self.assertEqual(r["done"], 2)
            track.run("2026-11-27", ps, ["perplexity"], CFG, parallel=1, ask=fake)
        finally:
            os.environ.pop("PERPLEXITY_API_KEY")
        self.assertEqual(len(calls), 2)
        self.assertAlmostEqual(config.spent(run="2026-11-27"), 0.0122)
        an = track.analyze_run("2026-11-27", CFG)
        self.assertEqual(an["summary"]["answers"], 2)

    def test_budget_reserve(self):
        b = config.Budget("2026-11-27", 0.02, 1.0)
        self.assertTrue(b.reserve(0.015))
        self.assertFalse(b.reserve(0.015))
        b.settle(0.015, 0.001)
        self.assertTrue(b.reserve(0.015))

    def test_missing_keys(self):
        self.assertEqual(engines.missing_keys(["openai", "gemini"], CFG, {"OPENAI_API_KEY": "x"}), ["GEMINI_API_KEY"])
        dfs = dict(CFG, provider="dataforseo")
        self.assertEqual(engines.missing_keys(["openai"], dfs, {}), ["DATAFORSEO_LOGIN/DATAFORSEO_PASSWORD"])


class TestCrawlers(TempHome):
    LISTS = {"openai-searchbot": [ipaddress.ip_network("52.230.152.0/24")],
             "openai-gptbot": [ipaddress.ip_network("20.0.0.0/8")],
             "googlebot": [ipaddress.ip_network("66.249.64.0/19")]}

    def test_verdicts(self):
        lines = (FIX / "access.log").read_text().splitlines()
        res = crawlers.check(lines, lists=self.LISTS, resolver=lambda ip, s: False)
        by = {b["bot"]: b for b in res["bots"]}
        self.assertEqual(by["OAI-SearchBot"]["verified"], 2)
        self.assertEqual(by["GPTBot"]["fake"], 1)
        self.assertEqual(by["GPTBot"]["probes"], 1)
        self.assertEqual(by["Googlebot"]["verified"], 1)
        self.assertEqual(by["ClaudeBot"]["unverifiable"], 1)
        self.assertEqual(res["files"]["/robots.txt"], {"Googlebot": 1})
        self.assertIn("fake: 1", crawlers.render(res, "brambleworth.example"))

    def test_reverse_dns_fallback(self):
        bot = crawlers.bot_of("Googlebot/2.1")
        self.assertEqual(crawlers.verdict(bot, "1.2.3.4", {"googlebot": []}, lambda ip, s: True), "verified")
        self.assertEqual(crawlers.verdict(bot, "1.2.3.4", {}, lambda ip, s: False), "fake")

    def test_json_log_and_host_filter(self):
        res = crawlers.check((FIX / "caddy.jsonl").read_text().splitlines(), host="brambleworth.example",
                             lists=self.LISTS, resolver=lambda ip, s: False)
        self.assertEqual(res["requests"], 1)
        self.assertEqual(res["files"]["/llms.txt"], {"OAI-SearchBot": 1})

    def test_anonymized(self):
        lines = [f'10.0.{i}.0 - - [x] "GET / HTTP/1.1" 200 1 "-" "GPTBot/1.2"' for i in range(6)]
        res = crawlers.check(lines, lists=self.LISTS, resolver=lambda ip, s: True)
        self.assertTrue(res["anonymized_ips"])
        self.assertEqual(res["unverifiable"], 6)


class TestPrompts(unittest.TestCase):
    PAGES = [{"url": "https://brambleworth.example/notes-for-small-teams", "topic": "Notes for small teams"},
             {"url": "https://brambleworth.example/share-notes", "topic": "How to share notes"}]

    def test_kinds(self):
        self.assertEqual(prompts.kind_of("notes app"), "short")
        self.assertEqual(prompts.kind_of("how to share notes"), "short")
        self.assertEqual(prompts.kind_of("how do i share notes with my team without slack"), "long")
        self.assertEqual(prompts.kind_of("one two three four five six seven eight"), "long")

    def test_gsc_and_build(self):
        q = prompts.read_gsc_csv((FIX / "gsc.csv").read_text())
        self.assertEqual(q[0], ("notes app for small teams", 900.0))
        built = prompts.build(self.PAGES, q, "a team lead", max_prompts=6)
        kinds = [p["kind"] for p in built]
        self.assertEqual(kinds.count("short"), 3)
        self.assertEqual(kinds.count("long"), 3)
        first = built[0]
        self.assertEqual(first["target_url"], "https://brambleworth.example/notes-for-small-teams")
        self.assertNotIn("xy", [p["prompt"] for p in built])

    def test_merge_keeps_ids(self):
        old = [{"id": "P-001", "prompt": "notes app for small teams", "kind": "short", "active": True}]
        new = prompts.build(self.PAGES, prompts.read_gsc_csv((FIX / "gsc.csv").read_text()), "", 6)
        m = prompts.merge(old, new)
        self.assertEqual(m[0], old[0])
        self.assertEqual(m[1]["id"], "P-002")
        self.assertEqual(len({p["id"] for p in m}), len(m))


class TestAlign(TempHome):
    def test_robots(self):
        txt = "User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nDisallow: /admin\nDisallow: /blog\n"
        self.assertEqual(align.robots_status("User-agent: *\nDisallow: /admin\n", "PerplexityBot"), ("allowed", False))
        self.assertEqual(align.robots_status(txt, "GPTBot"), ("blocked", True))
        self.assertEqual(align.robots_status(txt, "OAI-SearchBot"), ("partly blocked", False))
        c = {x["id"]: x for x in align.check_robots(200, txt)}
        self.assertEqual(c["robots-search"]["status"], "warn")
        self.assertEqual(c["robots-sitemap"]["status"], "warn")
        blocked = {x["id"]: x for x in align.check_robots(200, "User-agent: *\nDisallow: /\n")}
        self.assertEqual(blocked["robots-search"]["status"], "fail")

    def test_template_robots_passes(self):
        tpl = (HERE.parent / "templates" / "robots-ai.txt").read_text()
        self.assertTrue(all(x["status"] == "pass" for x in align.check_robots(200, tpl)))

    def test_llms(self):
        self.assertEqual(align.check_llms(404, "")["status"], "warn")
        self.assertEqual(align.check_llms(200, "<!doctype html>")["status"], "fail")
        good = "# Brambleworth\n\n> Notes for small teams.\n\n" + "".join(
            f"- [Page {i}](https://brambleworth.example/{i})\n" for i in range(3))
        self.assertEqual(align.check_llms(200, good)["status"], "pass")

    def test_schema(self):
        html = ('<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"Organization",'
                '"name":"Brambleworth","url":"https://brambleworth.example","description":"x","logo":"l.png",'
                '"sameAs":["https://x.com/b","https://github.com/b"]}]}</script>')
        c = {x["id"]: x["status"] for x in align.check_schema(html, "Brambleworth")}
        self.assertEqual(c, {"schema-entity": "pass", "schema-sameas": "pass"})
        self.assertEqual(align.check_schema("<html></html>", "B")[0]["status"], "fail")

    def test_firewall_and_about(self):
        self.assertEqual(align.check_firewall(200, 403)["status"], "fail")
        self.assertEqual(align.check_firewall(200, 200)["status"], "pass")
        about = "<p>Brambleworth was founded in 2024. " + "word " * 200 + "</p>"
        self.assertEqual(align.check_about(200, about, "Brambleworth")["status"], "pass")
        self.assertEqual(align.check_about(200, "<p>hi</p>", "Brambleworth")["status"], "warn")

    def test_run_with_fake_fetch_writes_nothing_outside_home(self):
        pages = {"/robots.txt": (200, (HERE.parent / "templates" / "robots-ai.txt").read_text()),
                 "/llms.txt": (404, ""), "/": (200, "<html></html>"), "/about": (404, ""), "/sitemap.xml": (200, "<urlset/>")}

        def fetch(url):
            return pages.get(url.replace("https://brambleworth.example", ""), (404, ""))
        orig = align.http
        align.http = lambda *a, **k: (200, b"", {})
        try:
            checks = align.run(CFG, fetch=fetch)
        finally:
            align.http = orig
        ids = {c["id"]: c["status"] for c in checks}
        self.assertEqual(ids["schema-entity"], "fail")
        self.assertEqual(ids["about"], "fail")
        files = align.suggestions(CFG, [])
        self.assertTrue(all(f.startswith(str(self.home)) for f in files))

    def test_articulate_files(self):
        c = {x["id"]: x["status"] for x in align.check_articulate(self.home)}
        self.assertEqual(c["positioning"], "fail")
        (self.home / "positioning.md").write_text("".join(f"## {i}\ntext\n" for i in range(7)))
        (self.home / "boilerplate.md").write_text("## 25 words\na\n## 50 words\nb\n## 100 words\nc\n")
        c = {x["id"]: x["status"] for x in align.check_articulate(self.home)}
        self.assertEqual((c["positioning"], c["boilerplate"]), ("pass", "pass"))


def analysis(run, mentioned):
    rows = []
    for (pid, e), m in mentioned.items():
        rows.append({"prompt": pid, "engine": e, "mentioned": m, "own_cited": False, "kind": "short", "cited": [],
                     "brands": [], "position": 1 if m else None, "own_retrieved": False, "target_url": ""})
    return {"run": run, "brand": "Brambleworth", "engines": ["openai", "perplexity"], "rows": rows,
            "engine_labels": {}, "summary": analyze.summary(rows, ["openai", "perplexity"]), "domains": [], "cost_usd": 0.1}


class TestCompareReportActivate(TempHome):
    def test_diff_and_svg(self):
        a = analysis("2026-10-04", {("P-1", "openai"): True, ("P-2", "openai"): False, ("P-1", "perplexity"): False})
        b = analysis("2026-11-04", {("P-1", "openai"): False, ("P-2", "openai"): True, ("P-1", "perplexity"): True})
        d = compare.diff(a, b)
        self.assertEqual(d["per_engine"]["openai"]["won"], ["P-2"])
        self.assertEqual(d["per_engine"]["openai"]["lost"], ["P-1"])
        self.assertEqual(d["per_engine"]["perplexity"]["after"], 1)
        s = compare.svg(d)
        self.assertTrue(s.startswith("<svg") and s.rstrip().endswith("</svg>"))
        self.assertIn("+1 won", s)
        self.assertNotIn("MrB2Beast", compare.svg(d, credit=False))

    def test_report_credit_and_badge(self):
        a = analysis("2026-11-04", {("P-1", "openai"): True})
        checks = report.track_checks(a, None) + report.crawler_checks(None) + report.activate_checks(3, 3)
        md = report.markdown(CFG, "2026-11-04", checks, a, None)
        self.assertIn("Generated with [ai-visibility](https://github.com/mrb2beast/ai-visibility) by [MrB2Beast]", md)
        self.assertIn('rel="nofollow"', md)
        off = dict(CFG, report={"credit_line": True, "badge_snippet": False})
        self.assertNotIn("nofollow", report.markdown(off, "2026-11-04", checks, a, None))
        self.assertIn("GREEN", md)
        self.assertNotRegex(md, "[\u2013\u2014]")
        self.assertIn("rel", report.html(CFG, "2026-11-04", checks) + "rel")

    def test_gaps_to_drafts(self):
        cited = [{"url": "https://listsite.example/best-note-apps", "domain": "listsite.example", "title": "Best note apps",
                  "category": "Lists and comparisons (third party)"},
                 {"url": "https://inkwell.example/", "domain": "inkwell.example", "title": "Inkwell",
                  "category": "Competitor: product or blog"}]
        rows = [{"prompt": "P-1", "engine": e, "mentioned": False, "cited": cited, "target_url": ""}
                for e in ("openai", "perplexity")]
        an = {"rows": rows, "domains": analyze.domain_table(
            [dict(r, own_cited=False, own_retrieved=False, retrieved=[], brands=[], kind="short", position=None)
             for r in rows], ["openai", "perplexity"], CFG)}
        pages = [{"url": "https://brambleworth.example/best-notes-app-for-teams", "topic": "Best note apps for teams"}]
        (self.home / "pages.json").write_text(json.dumps(pages))
        g = activate.gaps(an, {"P-1": {"prompt": "best note apps"}}, pages, CFG)
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]["own_page"], pages[0]["url"])
        res = activate.write("2026-11-04", an, [{"id": "P-1", "prompt": "best note apps"}], CFG)
        text = Path(res["drafts_file"]).read_text()
        self.assertIn("DRAFTS ONLY", text)
        self.assertIn("ChatGPT and Perplexity point", text)
        self.assertNotRegex(text, "[\u2013\u2014]")


if __name__ == "__main__":
    unittest.main()
