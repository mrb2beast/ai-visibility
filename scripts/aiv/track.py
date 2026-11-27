"""Prompt tracking across several LLMs, with a hard cost cap.

A run is one date. Every prompt x engine pair is asked once per run; a second call on the same date only
fetches what is missing. Raw answers: runs/<date>/raw/<engine>/<prompt>.json (git-ignored).
"""
from __future__ import annotations

import collections
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from . import analyze, config, engines as E


def run_dir(run: str) -> Path:
    return config.home() / "runs" / run


def open_pairs(run: str, prompts: list, engines: list) -> list:
    return [(p, e) for p in prompts for e in engines
            if not (run_dir(run) / "raw" / e / f"{p['id']}.json").exists()]


def estimate(run: str, prompts: list, engines: list, cfg: dict) -> dict:
    todo = open_pairs(run, prompts, engines)
    per = collections.Counter(e for _, e in todo)
    lines = {e: {"queries": n, "usd_each": E.estimate(e, cfg), "usd": round(n * E.estimate(e, cfg), 4)}
             for e, n in per.items()}
    total = round(sum(v["usd"] for v in lines.values()), 4)
    b = cfg["budget"]
    return {"run": run, "prompts": len(prompts), "engines": engines, "open": len(todo), "by_engine": lines,
            "estimate_usd": total, "spent_run_usd": config.spent(run=run),
            "spent_month_usd": config.spent(month=run[:7]),
            "max_usd_per_run": b["max_usd_per_run"], "max_usd_per_month": b["max_usd_per_month"]}


def run(run: str, prompts: list, engines: list, cfg: dict, parallel: int = 4, ask=E.ask) -> dict:
    env = config.load_env()
    missing = E.missing_keys(engines, cfg, env)
    if missing:
        raise SystemExit("Missing keys: " + ", ".join(missing) + " (environment or .ai-visibility/.env)")
    est = estimate(run, prompts, engines, cfg)
    b = cfg["budget"]
    if est["estimate_usd"] + est["spent_run_usd"] > b["max_usd_per_run"] or \
            est["estimate_usd"] + est["spent_month_usd"] > b["max_usd_per_month"]:
        raise SystemExit(f"Stopped before the first request: estimate {est['estimate_usd']:.3f} USD would cross the "
                         f"cap (run {b['max_usd_per_run']}, month {b['max_usd_per_month']}, spent this month "
                         f"{est['spent_month_usd']:.3f}). Raise budget in config.json or ask fewer prompts.")
    budget = config.Budget(run, b["max_usd_per_run"], b["max_usd_per_month"])
    errors, skipped, done = [], 0, 0

    def one(p, e):
        reserve = E.estimate(e, cfg)
        if not budget.reserve(reserve):
            return p["id"], e, "budget"
        try:
            ans = ask(e, p, cfg, env)
        except Exception as exc:  # noqa: BLE001 - logged, retried on the next call for this run
            budget.settle(reserve, 0)
            return p["id"], e, str(exc)[:200]
        usd = E.parse(ans, cfg)["usd"]
        budget.settle(reserve, usd)
        config.log_cost({"run": run, "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "engine": e, "provider": ans["provider"], "prompt": p["id"], "usd": usd})
        f = run_dir(run) / "raw" / e / f"{p['id']}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"prompt": p, "answer": ans}, ensure_ascii=False))
        return p["id"], e, None

    todo = open_pairs(run, prompts, engines)
    with ThreadPoolExecutor(max_workers=parallel) as ex:
        for fut in as_completed([ex.submit(one, p, e) for p, e in todo]):
            pid, e, err = fut.result()
            if err == "budget":
                skipped += 1
            elif err:
                errors.append(f"{pid}/{e}: {err}")
            else:
                done += 1
    return {"done": done, "errors": errors, "skipped_for_budget": skipped,
            "spent_run_usd": config.spent(run=run), "spent_month_usd": config.spent(month=run[:7])}


def analyze_run(run: str, cfg: dict) -> dict:
    rows = []
    raw = run_dir(run) / "raw"
    engines = [e for e in cfg["engines"] if (raw / e).exists()]
    for e in engines:
        for f in sorted((raw / e).glob("*.json")):
            d = json.loads(f.read_text())
            rows.append(analyze.analyze_answer(d["prompt"], e, E.parse(d["answer"], cfg), cfg))
    out = {"run": run, "brand": cfg["brand"]["name"], "engines": engines,
           "engine_labels": {e: E.label(e, cfg) for e in engines}, "rows": rows,
           "summary": analyze.summary(rows, engines), "domains": analyze.domain_table(rows, engines, cfg),
           "cost_usd": config.spent(run=run)}
    run_dir(run).mkdir(parents=True, exist_ok=True)
    (run_dir(run) / "analysis.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


def runs() -> list:
    d = config.home() / "runs"
    return sorted(p.name for p in d.iterdir() if (p / "analysis.json").exists()) if d.exists() else []


def load_analysis(run: str) -> dict:
    return json.loads((run_dir(run) / "analysis.json").read_text())
