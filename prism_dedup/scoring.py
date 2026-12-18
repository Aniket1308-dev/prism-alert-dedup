"""Transparent importance score: every point has a human-readable reason."""
from __future__ import annotations

from .models import Alert

TYPE_WEIGHT = {
    "earnings": 40,
    "facility": 35,
    "rating_change": 30,
    "bulk_deal": 30,
    "macro_series": 35,
    "dividend": 25,
    "insider_trade": 20,
}
LEVELS = [(70, "critical"), (50, "high"), (30, "notable"), (0, "low")]


def score_event(event_type: str, alerts: list[Alert]) -> tuple[int, str, list[str]]:
    base = TYPE_WEIGHT.get(event_type, 10)
    reasons = [f"event type '{event_type}': base {base}"]

    n_sources = len({a.source for a in alerts})
    src_pts = min(30, 10 * (n_sources - 1))
    if src_pts:
        reasons.append(f"{n_sources} independent sources: +{src_pts}")

    amounts = [a.amount_cr for a in alerts if a.amount_cr is not None]
    size_pts = 0
    if amounts:
        biggest = max(amounts)
        size_pts = 25 if biggest >= 100 else 12 if biggest >= 10 else 0
        if size_pts:
            reasons.append(f"deal size Rs {biggest:.1f} cr: +{size_pts}")

    score = min(100, base + src_pts + size_pts)
    level = next(name for floor, name in LEVELS if score >= floor)
    return score, level, reasons
