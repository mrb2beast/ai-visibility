"""Which AI crawlers really read your site, and which ones only borrow their name.

Reads an access log (combined log format, Caddy JSON, or JSON lines with ip, user_agent and path), finds
requests whose User-Agent names an AI crawler, and checks the IP:

1. Official IP list of the operator (OpenAI, Perplexity, Google, Microsoft, Apple publish JSON lists).
2. Reverse DNS plus forward confirmation where the operator documents a host name (Googlebot, bingbot,
   Applebot, Amazonbot).
3. Neither available: "unverifiable". Logs with anonymised IPs are always unverifiable.

A request that claims to be a known crawler but fails the check is counted as fake. Fakes very often probe
for .env files, keys and admin paths.
"""
from __future__ import annotations

import collections
import ipaddress
import json
import re
import socket
import time
from pathlib import Path

from . import config
from .util import http

# (operator, user agent token, purpose, official lists, reverse DNS suffixes). Specific names before generic ones.
BOTS = [
    ("OpenAI", "OAI-SearchBot", "search index", ["openai-searchbot"], []),
    ("OpenAI", "ChatGPT-User", "fetch for a user", ["openai-chatgpt-user"], []),
    ("OpenAI", "GPTBot", "training", ["openai-gptbot"], []),
    ("Anthropic", "Claude-SearchBot", "search index", ["anthropic"], []),
    ("Anthropic", "Claude-User", "fetch for a user", ["anthropic"], []),
    ("Anthropic", "ClaudeBot", "training", ["anthropic"], []),
    ("Perplexity", "Perplexity-User", "fetch for a user", ["perplexity-user"], []),
    ("Perplexity", "PerplexityBot", "search index", ["perplexitybot"], []),
    ("Google", "Google-CloudVertexBot", "Vertex AI", ["google-special"], ["google.com", "googlebot.com"]),
    ("Google", "GoogleOther", "research and training", ["google-special"], ["google.com", "googlebot.com"]),
    ("Google", "Googlebot", "search and AI Overviews", ["googlebot"], ["googlebot.com", "google.com"]),
    ("Apple", "Applebot", "search, Siri, Apple Intelligence", ["applebot"], ["applebot.apple.com"]),
    ("Microsoft", "bingbot", "search and Copilot", ["bingbot"], ["search.msn.com"]),
    ("Meta", "meta-externalagent", "training", [], []),
    ("Meta", "meta-externalfetcher", "fetch for a user", [], []),
    ("Amazon", "Amazonbot", "Alexa and training", [], ["crawl.amazonbot.amazon"]),
    ("Common Crawl", "CCBot", "open corpus", [], []),
    ("DuckDuckGo", "DuckAssistBot", "answers", [], []),
    ("Mistral", "MistralAI-User", "fetch for a user", [], []),
    ("ByteDance", "Bytespider", "training", [], []),
]
LISTS = {
    "openai-searchbot": "https://openai.com/searchbot.json",
    "openai-chatgpt-user": "https://openai.com/chatgpt-user.json",
    "openai-gptbot": "https://openai.com/gptbot.json",
    "perplexitybot": "https://www.perplexity.com/perplexitybot.json",
    "perplexity-user": "https://www.perplexity.com/perplexity-user.json",
    "googlebot": "https://developers.google.com/static/search/apis/ipranges/googlebot.json",
    "google-special": "https://developers.google.com/static/search/apis/ipranges/special-crawlers.json",
    "bingbot": "https://www.bing.com/toolbox/bingbot.json",
    "applebot": "https://search.developer.apple.com/applebot.json",
    "anthropic": "https://claude.com/crawling/bots.json",
}
PROBE = re.compile(r"(^|/)\.(env|git|aws|ssh)|\.(env|ya?ml|toml|tfstate|sql|bak|ini|htpasswd)$|wp-(admin|login)|"
                   r"phpinfo|credentials|secret|actuator|/cgi-bin/|xmlrpc", re.I)

CLF = re.compile(r'^(?P<ip>\S+) \S+ \S+ \[(?P<ts>[^\]]+)\] "(?P<method>\S+) (?P<path>\S+)[^"]*" (?P<status>\d{3}) '
                 r'\S+(?: "[^"]*" "(?P<ua>[^"]*)")?')


def bot_of(ua: str):
    low = (ua or "").lower()
    for b in BOTS:
        if b[1].lower() in low:
            return b
    return None


def parse_line(line: str) -> dict | None:
    line = line.strip()
    if not line:
        return None
    if line.startswith("{"):
        try:
            e = json.loads(line)
        except ValueError:
            return None
        req = e.get("request") if isinstance(e.get("request"), dict) else {}
        hdr = req.get("headers") or {}
        ua = hdr.get("User-Agent") or hdr.get("user-agent") or e.get("user_agent") or e.get("ua") or ""
        if isinstance(ua, list):
            ua = ua[0] if ua else ""
        return {"ip": req.get("client_ip") or req.get("remote_ip") or e.get("ip") or e.get("remote_addr") or "",
                "path": (req.get("uri") or e.get("path") or e.get("uri") or "").split("?")[0],
                "status": int(e.get("status") or 0), "ua": ua, "host": req.get("host") or e.get("host") or ""}
    m = CLF.match(line)
    if not m:
        return None
    return {"ip": m["ip"], "path": m["path"].split("?")[0], "status": int(m["status"]), "ua": m["ua"] or "", "host": ""}


def load_lists(names, cache_hours: int = 24) -> dict:
    """{name: [ip_network]} from the operators' published JSON. Cached in .ai-visibility/cache/."""
    out = {}
    cache = config.home() / "cache" / "ip-lists"
    for n in names:
        f = cache / f"{n}.json"
        data = None
        if f.exists() and time.time() - f.stat().st_mtime < cache_hours * 3600:
            data = json.loads(f.read_text())
        else:
            try:
                st, b, _ = http(LISTS[n], timeout=20, tries=2)
                if st == 200:
                    data = json.loads(b)
                    cache.mkdir(parents=True, exist_ok=True)
                    f.write_text(json.dumps(data))
            except (RuntimeError, ValueError):
                data = json.loads(f.read_text()) if f.exists() else None
        if data:
            nets = []
            for p in data.get("prefixes") or []:
                v = p.get("ipv4Prefix") or p.get("ipv6Prefix")
                if v:
                    try:
                        nets.append(ipaddress.ip_network(v, strict=False))
                    except ValueError:
                        pass
            out[n] = nets
    return out


def rdns_ok(ip: str, suffixes: list) -> bool:
    try:
        host = socket.gethostbyaddr(ip)[0].lower().rstrip(".")
    except (socket.herror, socket.gaierror, OSError):
        return False
    if not any(host == s or host.endswith("." + s) for s in suffixes):
        return False
    try:
        return ip in {a[4][0] for a in socket.getaddrinfo(host, None)}
    except (socket.gaierror, OSError):
        return False


def looks_anonymized(ips: list) -> bool:
    """Logs that cut IPs to /24 or /48 cannot be verified. Heuristic: nearly all v4 addresses end in .0."""
    v4 = [i for i in ips if "." in i]
    return len(v4) >= 5 and sum(i.endswith(".0") for i in v4) / len(v4) > 0.9


def verdict(bot: tuple, ip: str, lists: dict, resolver=rdns_ok, anonymized: bool = False) -> str:
    if anonymized:
        return "unverifiable"
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "unverifiable"
    names = [n for n in bot[3] if n in lists]
    if names:
        if any(addr in net for n in names for net in lists[n]):
            return "verified"
        if bot[4] and resolver(ip, bot[4]):
            return "verified"
        return "fake"
    if bot[4]:
        return "verified" if resolver(ip, bot[4]) else "fake"
    return "unverifiable"


def check(lines, host: str = "", lists: dict | None = None, resolver=rdns_ok) -> dict:
    reqs = []
    files = collections.defaultdict(collections.Counter)
    for line in lines:
        r = parse_line(line)
        if not r or (host and r["host"] and r["host"].lower().removeprefix("www.") != host.lower().removeprefix("www.")):
            continue
        b = bot_of(r["ua"])
        if r["path"] in ("/robots.txt", "/llms.txt"):
            files[r["path"]][b[1] if b else "other"] += 1
        if b:
            reqs.append((b, r))
    if lists is None:
        lists = load_lists({n for b, _ in reqs for n in b[3]})
    anon = looks_anonymized([r["ip"] for _, r in reqs])
    cache = {}
    stats = {}
    for b, r in reqs:
        k = (b[1], r["ip"])
        if k not in cache:
            cache[k] = verdict(b, r["ip"], lists, resolver, anon)
        v = cache[k]
        s = stats.setdefault(b[1], {"operator": b[0], "bot": b[1], "purpose": b[2], "requests": 0, "ips": set(),
                                    "verified": 0, "fake": 0, "unverifiable": 0, "probes": 0,
                                    "pages": collections.Counter(), "method": "official list" if b[3] else
                                    ("reverse DNS" if b[4] else "none published")})
        s["requests"] += 1
        s["ips"].add(r["ip"])
        s[v] += 1
        if PROBE.search(r["path"]):
            s["probes"] += 1
        elif v != "fake" and r["status"] == 200:
            s["pages"][r["path"]] += 1
    bots = []
    for s in sorted(stats.values(), key=lambda x: -x["requests"]):
        s["ips"] = len(s["ips"])
        s["top_pages"] = s.pop("pages").most_common(5)
        bots.append(s)
    total = sum(s["requests"] for s in bots)
    fake = sum(s["fake"] for s in bots)
    return {"anonymized_ips": anon, "requests": total, "fake": fake, "verified": sum(s["verified"] for s in bots),
            "unverifiable": sum(s["unverifiable"] for s in bots), "bots": bots,
            "files": {k: dict(v) for k, v in files.items()},
            "lists_loaded": sorted(lists.keys())}


def render(res: dict, site: str) -> str:
    L = [f"# AI crawlers on {site}", ""]
    if res["anonymized_ips"]:
        L += ["Your log anonymises IP addresses, so no request can be verified. Counts below are claims only.", ""]
    if not res["bots"]:
        return "\n".join(L + ["No AI crawler requests in this log.", ""])
    share = f"{100 * res['fake'] / res['requests']:.0f} %" if res["requests"] else "0 %"
    L += [f"{res['requests']} requests claim to come from an AI crawler. Verified: {res['verified']}, "
          f"fake: {res['fake']} ({share}), unverifiable: {res['unverifiable']}.", "",
          "| Operator | Bot | Purpose | Requests | IPs | Verified | Fake | Unverifiable | Probes | Check |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for s in res["bots"]:
        L.append(f"| {s['operator']} | {s['bot']} | {s['purpose']} | {s['requests']} | {s['ips']} | {s['verified']} | "
                 f"{s['fake']} | {s['unverifiable']} | {s['probes']} | {s['method']} |")
    L += ["", "Probes = requests for .env files, keys or admin paths. Real crawlers rarely do this.", "",
          "## Most read pages (verified or unverifiable, status 200)", ""]
    for s in res["bots"]:
        if s["top_pages"]:
            L.append(f"- **{s['bot']}:** " + ", ".join(f"`{p}` ({n})" for p, n in s["top_pages"]))
    L += ["", "## robots.txt and llms.txt", "", "| File | Fetches | By bot |", "|---|---|---|"]
    for f in ("/robots.txt", "/llms.txt"):
        c = res["files"].get(f, {})
        L.append(f"| `{f}` | {sum(c.values())} | " + (", ".join(f"{k}: {v}" for k, v in
                                                          sorted(c.items(), key=lambda x: -x[1])[:8]) or "none") + " |")
    return "\n".join(L + [""])


def read_log(path: Path) -> list:
    import gzip
    if path.suffix == ".gz":
        with gzip.open(path, "rt", errors="replace") as f:
            return f.read().splitlines()
    return path.read_text(errors="replace").splitlines()
