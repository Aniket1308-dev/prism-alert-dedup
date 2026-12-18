from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class Alert(BaseModel):
    alert_id: str
    source: str
    ticker: str
    company: str = ""
    event_type: str
    headline: str
    published_at: datetime
    source_event_id: Optional[str] = None  # stable id some sources provide
    actor: Optional[str] = None  # person/fund/agency behind the event, if structured
    amount_cr: Optional[float] = Field(default=None, ge=0)  # deal size, Rs crore
    severity: str = "notable"
    series_id: Optional[str] = None  # data series the alert is about, e.g. "upi_volume"
    period: Optional[str] = None  # data period, e.g. "2026-10"
    channel: Optional[str] = None  # monitor | digest | whatsapp | newswire


class Event(BaseModel):
    event_id: str
    ticker: str
    event_type: str
    headline: str
    alert_ids: list[str]
    sources: list[str]
    first_seen: datetime
    last_seen: datetime
    n_alerts: int
    source_count: int
    score: int
    level: str
    reasons: list[str]
