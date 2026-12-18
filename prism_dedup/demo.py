"""python -m prism_dedup.demo  ->  evaluation over many seeds, written to results/evaluation.json"""
from __future__ import annotations

import json
import statistics as st
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from .dedup import dedupe
from .evaluate import evaluate
from .synth import generate, is_hard


def baseline_exact_headline(alerts):
    """What dedup looks like without this service: identical headline text only."""
    return {a.alert_id: f"{a.ticker}|{a.headline.lower()}" for a in alerts}


def _spread(vals):
    return {"mean": round(st.mean(vals), 3), "min": round(min(vals), 3), "max": round(max(vals), 3)}


def run_one(seed: int) -> dict:
    alerts, truth = generate(seed)
    t0 = time.perf_counter()
    res = dedupe(alerts)
    ms = (time.perf_counter() - t0) * 1000
    easy = {a.alert_id for a in alerts if not is_hard(a.headline)}
    by_type: dict[str, list[str]] = defaultdict(list)
    for a in alerts:
        by_type[a.event_type].append(a.alert_id)
    return {
        "service": evaluate(res.assignment, truth),
        "service_easy_only": evaluate(res.assignment, truth, easy),
        "baseline": evaluate(baseline_exact_headline(alerts), truth),
        "recall_by_type": {t: evaluate(res.assignment, truth, set(ids))["recall"] for t, ids in by_type.items()},
        "levels": Counter(e.level for e in res.events),
        "ms": ms,
    }


def run(seeds=range(1, 11)) -> dict:
    runs = [run_one(s) for s in seeds]
    out = {"seeds": list(seeds)}
    for key in ("baseline", "service", "service_easy_only"):
        out[key] = {m: _spread([r[key][m] for r in runs]) for m in ("precision", "recall", "f1", "false_merged_events", "predicted_events")}
    out["true_events"] = runs[0]["service"]["true_events"]
    out["alerts"] = runs[0]["service"]["alerts"]
    out["recall_by_type"] = {t: _spread([r["recall_by_type"][t] for r in runs]) for t in runs[0]["recall_by_type"]}
    lv = Counter()
    for r in runs:
        lv.update(r["levels"])
    total = sum(lv.values())
    out["level_mix"] = {k: round(v / total, 3) for k, v in lv.most_common()}
    out["latency_ms_222_alerts"] = _spread([r["ms"] for r in runs])
    # scaling check
    scale = {}
    for n in (55, 200, 500):
        a, _ = generate(7, n_events=n)
        t0 = time.perf_counter()
        dedupe(a)
        scale[f"{len(a)} alerts"] = round((time.perf_counter() - t0) * 1000)
    out["latency_ms_by_size"] = scale
    return out


if __name__ == "__main__":
    out = run()
    Path("results").mkdir(exist_ok=True)
    Path("results/evaluation.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))
