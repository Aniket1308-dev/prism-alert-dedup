"""Two-stage alert de-duplication.

Stage 1: exact match on (source, source_event_id).
Stage 2: same ticker + event_type, inside a time window, similar headline,
         and no structured-field conflict (different actor / amount).
Clusters are merged with union-find; a merge is refused if ANY pair across the
two clusters conflicts, so A~B and B~C can never chain A and C together.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache

from .models import Alert, Event
from .scoring import score_event

STOP = {"a", "an", "the", "of", "in", "at", "to", "on", "for", "by", "from",
        "as", "and", "rs", "per", "is", "gets", "get", "announces", "announced"}
# Tiny hand-written lexicon; an embedding/LLM matcher would replace this.
LEXICON = {
    "sells": "sell", "sold": "sell", "sale": "sell", "offloads": "sell", "dumps": "sell",
    "buys": "buy", "bought": "buy", "acquires": "buy",
    "rises": "rise", "rise": "rise", "jump": "rise", "jumps": "rise",
    "surges": "rise", "climb": "rise", "climbs": "rise",
    "earnings": "profit", "profit": "profit",
    "plant": "facility", "unit": "facility", "facility": "facility",
    "upgrades": "upgrade", "raises": "upgrade", "upgrade": "upgrade",
    "approves": "declare", "declares": "declare", "declared": "declare",
}
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


@dataclass
class DedupConfig:
    threshold: float = 0.34
    window_hours: dict[str, float] = field(default_factory=dict)
    default_window_hours: float = 24.0
    fuzzy: bool = True  # set False to see exact matching on its own
    entity_guard: bool = True  # block merges when each side names an entity the other lacks

    def window(self, event_type: str) -> timedelta:
        return timedelta(hours=self.window_hours.get(event_type, self.default_window_hours))


@dataclass
class DedupResult:
    events: list[Event]
    stats: dict[str, int]
    assignment: dict[str, str]  # alert_id -> event_id


def _stem(t: str) -> str:
    if t in LEXICON:
        return LEXICON[t]
    for suf in ("ing", "ed", "es", "s"):
        if len(t) > 4 and t.endswith(suf):
            t = t[: -len(suf)]
            break
    if len(t) > 3 and t[-1] == t[-2]:
        t = t[:-1]
    return t


def tokens(headline: str, company: str = "") -> frozenset[str]:
    drop = set(_WORD.findall(company.lower()))
    return frozenset(
        _stem(t) for t in _WORD.findall(headline.lower()) if t not in STOP and t not in drop
    )


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _norm(s: str) -> str:
    return " ".join(_WORD.findall(s.lower()))


_NUM = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")


@lru_cache(maxsize=4096)
def _numbers(headline: str) -> frozenset[float]:
    return frozenset(float(t) for t in _WORD.findall(headline.lower()) if _NUM.match(t))


@lru_cache(maxsize=4096)
def _entities(headline: str, company: str) -> frozenset[str]:
    """Capitalised words that are not the first word or the company name: places, ratings, people."""
    drop = set(_WORD.findall(company.lower()))
    out = set()
    for idx, w in enumerate(headline.split()):
        w = w.strip(".,:;()\"'")
        if idx == 0 or not re.match(r"^[A-Z][A-Za-z]*\+?$", w):
            continue
        if w.lower() in drop or w in {"Rs", "YoY"}:
            continue
        out.add(w.lower())
    return frozenset(out)


def conflict(a: Alert, b: Alert, entity_guard: bool = True) -> str | None:
    """Facts that prove two alerts are different events."""
    if a.actor and b.actor and _norm(a.actor) != _norm(b.actor):
        return "actor"
    if a.series_id and b.series_id and a.series_id != b.series_id:
        return "series"
    if a.period and b.period and a.period != b.period:
        return "period"
    if a.amount_cr is not None and b.amount_cr is not None:
        if abs(a.amount_cr - b.amount_cr) > 0.01 * max(a.amount_cr, b.amount_cr):
            return "amount"
    na, nb = _numbers(a.headline), _numbers(b.headline)
    if na and nb and na.isdisjoint(nb):  # e.g. 'Rs 2 dividend' vs 'Rs 16 dividend'
        return "headline_number"
    if entity_guard:
        ea, eb = _entities(a.headline, a.company), _entities(b.headline, b.company)
        if ea - eb and eb - ea:  # e.g. 'Jamshedpur' vs 'Pune', 'AA+' vs 'AAA'
            return "entity"
    return None


def dedupe(alerts: list[Alert], cfg: DedupConfig | None = None) -> DedupResult:
    cfg = cfg or DedupConfig()
    alerts = sorted(alerts, key=lambda a: (a.published_at, a.alert_id))  # deterministic
    n = len(alerts)
    parent = list(range(n))
    members: dict[int, list[int]] = {i: [i] for i in range(n)}
    stats: Counter[str] = Counter()

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(i: int, j: int) -> bool:
        ri, rj = find(i), find(j)
        if ri == rj:
            return False
        lo, hi = min(ri, rj), max(ri, rj)
        parent[hi] = lo
        members[lo].extend(members.pop(hi))
        return True

    # Stage 1: exact source ids
    seen: dict[tuple[str, str], int] = {}
    for i, a in enumerate(alerts):
        if a.source_event_id:
            key = (a.source, a.source_event_id)
            if key in seen:
                if union(seen[key], i):
                    stats["exact_merges"] += 1
            else:
                seen[key] = i

    # Stage 1b: same data series + same period = same event, across channels and tickers
    series_seen: dict[tuple[str, str], int] = {}
    for i, a in enumerate(alerts):
        if a.series_id and a.period:
            key = (a.series_id, a.period)
            if key in series_seen:
                if union(series_seen[key], i):
                    stats["series_merges"] += 1
            else:
                series_seen[key] = i

    # Stage 2: fuzzy, within (ticker, event_type) buckets
    toks = [tokens(a.headline, a.company) for a in alerts]
    buckets: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, a in enumerate(alerts):
        buckets[(a.ticker, a.event_type)].append(i)

    for (_, etype), idxs in (buckets.items() if cfg.fuzzy else []):
        window = cfg.window(etype)
        for y in range(len(idxs)):
            j = idxs[y]
            rj = find(j)
            candidates: set[int] = set()
            for x in range(y):
                i = idxs[x]
                if alerts[j].published_at - alerts[i].published_at > window:
                    continue
                ri = find(i)
                if ri == rj or ri in candidates:
                    continue
                if jaccard(toks[i], toks[j]) < cfg.threshold:
                    continue
                bad = next(
                    (c for p in members[ri] for q in members[rj] if (c := conflict(alerts[p], alerts[q], cfg.entity_guard))),
                    None,
                )
                if bad:
                    stats[f"blocked_by_{bad}"] += 1
                    continue
                candidates.add(ri)
            if len(candidates) == 1:
                if union(j, next(iter(candidates))):
                    stats["fuzzy_merges"] += 1
            elif len(candidates) > 1:
                # Matches several different existing events: any pick would be a guess.
                stats["blocked_ambiguous"] += 1

    clusters: dict[int, list[Alert]] = defaultdict(list)
    for i, a in enumerate(alerts):
        clusters[find(i)].append(a)

    events, assignment = [], {}
    for group in clusters.values():
        ids = sorted(a.alert_id for a in group)
        eid = "EV-" + hashlib.sha1("|".join(ids).encode()).hexdigest()[:10]
        first = group[0]
        score, level, reasons = score_event(first.event_type, group)
        events.append(Event(
            event_id=eid, ticker=first.ticker, event_type=first.event_type,
            headline=first.headline, alert_ids=ids,
            sources=sorted({a.source for a in group}),
            first_seen=first.published_at, last_seen=group[-1].published_at,
            n_alerts=len(group), source_count=len({a.source for a in group}), score=score, level=level, reasons=reasons,
        ))
        for a in group:
            assignment[a.alert_id] = eid
    events.sort(key=lambda e: (-e.score, e.first_seen))
    stats["alerts_in"], stats["events_out"] = n, len(events)
    return DedupResult(events=events, stats=dict(stats), assignment=assignment)
