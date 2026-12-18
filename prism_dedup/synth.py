"""Synthetic alert generator with hand-set ground truth.

Patterns are modelled on what was observed on the live product (several
headlines per real-world event, re-sent alerts, everything 'notable'), but all
data here is invented. Hard negatives are included on purpose: same company +
same day, different insider; same company + same day, different event type.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from .models import Alert

COMPANIES = [
    ("TATAMOTORS", "Tata Motors"), ("INFY", "Infosys"), ("TCS", "TCS"),
    ("RELIANCE", "Reliance Industries"), ("HDFCBANK", "HDFC Bank"),
    ("SBIN", "State Bank of India"), ("ITC", "ITC"), ("LT", "Larsen & Toubro"),
    ("WIPRO", "Wipro"), ("ADANIPORTS", "Adani Ports"),
]
SOURCES = ["exchange_filing", "newswire_a", "newswire_b", "aggregator"]
LOCS = ["Jamshedpur", "Pune", "Sanand", "Chennai"]
ACTORS = ["Ramesh Iyer", "Sunita Rao", "Vikram Shah", "Meera Nair", "Arjun Mehta"]
FUNDS = ["Quantum Fund", "Alpha Capital", "Mirae Asset", "Nippon India MF"]
AGENCIES = ["CRISIL", "ICRA", "CARE"]

# Last variant of each list is a deliberately hard paraphrase (little word overlap).
TEMPLATES = {
    "earnings": [
        "{c} Q2 net profit rises {p}% YoY",
        "{c} posts {p}% jump in Q2 profit",
        "{c} Q2 results: profit up {p}% year-on-year",
        "Quarterly numbers beat Street as {c} earnings climb",
    ],
    "facility": [
        "{c} sets up vehicle scrapping facility at {loc}",
        "{c} scrapping facility at {loc} gets nod",
        "{c} announces {loc} scrapping plant",
        "Auto major expands recycling footprint with new site",
    ],
    "insider_trade": [
        "{c} promoter {actor} sells {q} shares",
        "Insider sale: {actor} sold {q} {c} shares",
        "{actor} offloads {q} shares in {c}",
        "Director dumps stake, filing shows",
    ],
    "bulk_deal": [
        "{c} bulk deal: {actor} buys {q} shares",
        "{actor} bought {q} shares of {c} in bulk deal",
        "{c}: {actor} acquires {q} shares via bulk deal",
        "Large block changes hands in the counter",
    ],
    "rating_change": [
        "{actor} upgrades {c} to {rating}",
        "{c} gets {rating} rating upgrade from {actor}",
        "{actor} raises {c} rating to {rating}",
        "Credit view improves for the lender",
    ],
    "dividend": [
        "{c} declares dividend of Rs {d} per share",
        "{c} board approves Rs {d} per share dividend",
        "{c} dividend: Rs {d} a share declared",
        "Shareholders to get payout",
    ],
}


HARD_PREFIXES = (
    "Quarterly numbers beat Street", "Auto major expands recycling", "Director dumps stake",
    "Large block changes hands", "Credit view improves", "Shareholders to get payout",
)


def is_hard(headline: str) -> bool:
    """True for the deliberately vague paraphrases the matcher is not expected to link."""
    return headline.startswith(HARD_PREFIXES)


def generate(seed: int = 7, n_events: int = 55) -> tuple[list[Alert], dict[str, str]]:
    rnd = random.Random(seed)
    start = datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc)
    alerts: list[Alert] = []
    truth: dict[str, str] = {}
    counter = {"a": 0, "e": 0}

    def make_event(ticker, company, etype, base, actor=None, force_sources=None):
        counter["e"] += 1
        ev = f"T{counter['e']:03d}"
        params = {
            "c": company, "p": rnd.randint(5, 40), "loc": rnd.choice(LOCS),
            "q": f"{rnd.randint(1, 9)}.{rnd.randint(0, 9)} lakh",
            "rating": rnd.choice(["AAA", "AA+"]), "d": rnd.randint(2, 30),
        }
        if etype == "insider_trade":
            actor = actor or rnd.choice(ACTORS)
        elif etype == "bulk_deal":
            actor = actor or rnd.choice(FUNDS)
        elif etype == "rating_change":
            actor = actor or rnd.choice(AGENCIES)
        params["actor"] = actor or ""
        amount = round(rnd.uniform(1, 300), 1) if etype in ("insider_trade", "bulk_deal") else None
        k = force_sources or rnd.choice([1, 1, 2, 2, 3, 4])
        srcs = rnd.sample(SOURCES, k)
        variants = rnd.sample(range(4), k)
        for s, v in zip(srcs, variants):
            counter["a"] += 1
            aid = f"A{counter['a']:04d}"
            sid = f"NSE-{ev}" if s == "exchange_filing" else None
            when = base + timedelta(minutes=rnd.randint(0, 600))
            a = Alert(alert_id=aid, source=s, ticker=ticker, company=company,
                      event_type=etype, headline=TEMPLATES[etype][v].format(**params),
                      published_at=when, source_event_id=sid, actor=actor, amount_cr=amount)
            alerts.append(a)
            truth[aid] = ev
            if sid and rnd.random() < 0.3:  # source re-sends the same filing
                counter["a"] += 1
                rid = f"A{counter['a']:04d}"
                alerts.append(a.model_copy(update={"alert_id": rid, "published_at": when + timedelta(minutes=12)}))
                truth[rid] = ev
        return params

    types = list(TEMPLATES)
    # Same company + same event type within a day would give two events with
    # near-identical text that no matcher could separate, so the generator avoids them.
    used: set[tuple[str, str, int]] = set()

    def free(t, etype, base):
        d = base.toordinal()
        return not any((t, etype, d + k) in used for k in (-1, 0, 1))

    for _ in range(n_events):
        for _try in range(50):
            t, c = rnd.choice(COMPANIES)
            base = start + timedelta(days=rnd.randint(0, 6), hours=rnd.randint(0, 8))
            etype = rnd.choice(types)
            if free(t, etype, base):
                break
        used.add((t, etype, base.toordinal()))
        make_event(t, c, etype, base)

    # Hard negatives 1: two different insiders, same company, same day
    for _ in range(8):
        for _try in range(50):
            t, c = rnd.choice(COMPANIES)
            base = start + timedelta(days=rnd.randint(0, 6), hours=rnd.randint(0, 4))
            if free(t, "insider_trade", base):
                break
        used.add((t, "insider_trade", base.toordinal()))
        a1, a2 = rnd.sample(ACTORS, 2)
        make_event(t, c, "insider_trade", base, actor=a1, force_sources=2)
        make_event(t, c, "insider_trade", base, actor=a2, force_sources=2)

    # Hard negatives 2: same company, same day, different event types
    for _ in range(6):
        for _try in range(50):
            t, c = rnd.choice(COMPANIES)
            base = start + timedelta(days=rnd.randint(0, 6), hours=rnd.randint(0, 4))
            e1, e2 = rnd.sample(types, 2)
            if free(t, e1, base) and free(t, e2, base):
                break
        used.add((t, e1, base.toordinal()))
        used.add((t, e2, base.toordinal()))
        make_event(t, c, e1, base, force_sources=2)
        make_event(t, c, e2, base, force_sources=2)


    # UPI-style multi-channel events: one data point, several channels, different
    # tickers/wording. Same series in another period is a DIFFERENT event.
    series = [("upi_volume", "UPI volume", "mn", (20000, 26000)), ("upi_value", "UPI value", "lakh cr", (22, 30))]
    months = {"2026-08": "August", "2026-09": "September", "2026-10": "October"}
    for period, mname in months.items():
        for sid, label, unit, (lo, hi) in series:
            counter["e"] += 1
            ev = f"T{counter['e']:03d}"
            yoy = round(rnd.uniform(15, 30), 1)
            num = f"{rnd.randint(lo, hi):,}" if unit == "mn" else f"{rnd.uniform(lo, hi):.1f}"
            base = start + timedelta(days=rnd.randint(0, 6), hours=rnd.randint(0, 6))
            channels = [
                ("monitor", "PAYTM", f"{label} Growth Watch triggered: {yoy}% YoY ({mname})"),
                ("digest", "", f"Morning digest: {label} up {yoy}% YoY in {mname}"),
                ("whatsapp", "HDFCBANK", f"{mname} {label} hits {num} {unit}"),
                ("newswire", "", f"NPCI data: {mname} {label} at {num} {unit}"),
            ]
            for ch, tk, hl in rnd.sample(channels, rnd.choice([2, 3, 3, 4])):
                counter["a"] += 1
                aid = f"A{counter['a']:04d}"
                alerts.append(Alert(alert_id=aid, source=ch, ticker=tk, event_type="macro_series",
                                    headline=hl, published_at=base + timedelta(minutes=rnd.randint(0, 480)),
                                    series_id=sid, period=period, channel=ch))
                truth[aid] = ev

    alerts.sort(key=lambda a: (a.published_at, a.alert_id))
    return alerts, truth
