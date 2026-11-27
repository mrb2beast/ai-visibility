"""Month over month: which mentions you won and lost in each LLM, as a table and as a shareable image (SVG)."""
from __future__ import annotations

from html import escape

ENGINE_NAMES = {"openai": "ChatGPT", "perplexity": "Perplexity", "gemini": "Gemini", "anthropic": "Claude"}


def _index(a: dict) -> dict:
    return {(r["prompt"], r["engine"]): r for r in a["rows"]}


def diff(before: dict, after: dict) -> dict:
    b, a = _index(before), _index(after)
    common = sorted(set(b) & set(a))
    engines = [e for e in after["engines"] if e in before["engines"]] or after["engines"]
    per = {}
    for e in engines:
        keys = [k for k in common if k[1] == e]
        per[e] = {
            "before": sum(b[k]["mentioned"] for k in keys), "after": sum(a[k]["mentioned"] for k in keys),
            "answers": len(keys),
            "won": [k[0] for k in keys if a[k]["mentioned"] and not b[k]["mentioned"]],
            "lost": [k[0] for k in keys if b[k]["mentioned"] and not a[k]["mentioned"]],
            "cited_before": sum(b[k]["own_cited"] for k in keys), "cited_after": sum(a[k]["own_cited"] for k in keys),
            "cites_won": [k[0] for k in keys if a[k]["own_cited"] and not b[k]["own_cited"]],
            "cites_lost": [k[0] for k in keys if b[k]["own_cited"] and not a[k]["own_cited"]],
        }
    return {"before": before["run"], "after": after["run"], "brand": after.get("brand", ""), "engines": engines,
            "compared_answers": len(common), "per_engine": per,
            "new_pairs": len(set(a) - set(b)), "dropped_pairs": len(set(b) - set(a))}


def table(d: dict) -> str:
    L = [f"## Mentions {d['before']} vs {d['after']}", "",
         f"Compared {d['compared_answers']} answers that exist in both runs (same prompt, same LLM).", "",
         "| LLM | Mentions before | Mentions now | Won | Lost | Own site cited before | now |", "|---|---|---|---|---|---|---|"]
    for e, x in d["per_engine"].items():
        L.append(f"| {ENGINE_NAMES.get(e, e)} | {x['before']} | {x['after']} | {len(x['won'])} | {len(x['lost'])} | "
                 f"{x['cited_before']} | {x['cited_after']} |")
    L.append("")
    for e, x in d["per_engine"].items():
        if x["won"] or x["lost"]:
            L.append(f"- **{ENGINE_NAMES.get(e, e)}:** won {', '.join(x['won']) or 'none'}; lost {', '.join(x['lost']) or 'none'}")
    if d["new_pairs"] or d["dropped_pairs"]:
        L += ["", f"Not compared: {d['new_pairs']} answers only in the new run, {d['dropped_pairs']} only in the old one."]
    return "\n".join(L) + "\n"


def svg(d: dict, credit: bool = True) -> str:
    W, H = 1200, 675
    ink, paper, muted, accent, grey, red = "#121212", "#F6F4EE", "#6B6862", "#7A45F0", "#C9C5BB", "#C2412D"
    per = d["per_engine"]
    n = max(len(per), 1)
    top = max([max(x["before"], x["after"]) for x in per.values()] + [1])
    left, right, base, height = 110, 80, 520, 300
    slot = (W - left - right) / n
    bw = min(70, slot / 3)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
         f'font-family="Inter, Helvetica, Arial, sans-serif">',
         f'<rect width="{W}" height="{H}" fill="{paper}"/>',
         f'<text x="{left}" y="92" font-size="44" font-weight="800" fill="{ink}">AI mentions of {escape(d["brand"])}</text>',
         f'<text x="{left}" y="136" font-size="24" fill="{muted}">{escape(d["before"])} vs {escape(d["after"])}, '
         f'same prompts, {d["compared_answers"]} answers</text>',
         f'<rect x="{left}" y="160" width="22" height="22" fill="{grey}"/>'
         f'<text x="{left + 32}" y="179" font-size="20" fill="{muted}">before</text>',
         f'<rect x="{left + 130}" y="160" width="22" height="22" fill="{accent}"/>'
         f'<text x="{left + 162}" y="179" font-size="20" fill="{muted}">now</text>',
         f'<line x1="{left - 20}" y1="{base}" x2="{W - right}" y2="{base}" stroke="{ink}" stroke-width="2"/>']
    for i, (e, x) in enumerate(per.items()):
        cx = left + slot * i + slot / 2
        for j, (val, col) in enumerate(((x["before"], grey), (x["after"], accent))):
            h = height * val / top
            bx = cx - bw - 6 + j * (bw + 12)
            o.append(f'<rect x="{bx:.0f}" y="{base - h:.0f}" width="{bw:.0f}" height="{h:.0f}" fill="{col}"/>')
            o.append(f'<text x="{bx + bw / 2:.0f}" y="{base - h - 10:.0f}" font-size="26" font-weight="700" '
                     f'text-anchor="middle" fill="{ink}">{val}</text>')
        o.append(f'<text x="{cx:.0f}" y="{base + 40}" font-size="26" font-weight="700" text-anchor="middle" '
                 f'fill="{ink}">{escape(ENGINE_NAMES.get(e, e))}</text>')
        o.append(f'<text x="{cx:.0f}" y="{base + 74}" font-size="22" text-anchor="middle">'
                 f'<tspan fill="{accent}">+{len(x["won"])} won</tspan><tspan fill="{muted}">  </tspan>'
                 f'<tspan fill="{red}">{"-" if x["lost"] else ""}{len(x["lost"])} lost</tspan></text>')
    if credit:
        o.append(f'<text x="{W - right}" y="{H - 24}" font-size="18" text-anchor="end" fill="{muted}">'
                 f'Made with ai-visibility by MrB2Beast, github.com/mrb2beast/ai-visibility</text>')
    o.append("</svg>")
    return "\n".join(o)


def png(svg_text: str, path) -> bool:
    """Optional PNG next to the SVG, if cairosvg or rsvg-convert is installed. The SVG alone works everywhere."""
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(bytestring=svg_text.encode(), write_to=str(path))
        return True
    except Exception:  # noqa: BLE001 - not installed or its C library is missing: fall through
        pass
    import shutil
    import subprocess
    exe = shutil.which("rsvg-convert")
    if exe:
        r = subprocess.run([exe, "-o", str(path)], input=svg_text.encode(), capture_output=True)
        return r.returncode == 0
    return False

