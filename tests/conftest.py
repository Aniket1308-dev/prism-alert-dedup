from datetime import datetime, timedelta, timezone

import pytest

from prism_dedup.models import Alert

T0 = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def make():
    n = {"i": 0}

    def _make(headline, *, minutes=0, source="newswire", ticker="ABC", company="ABC Corp",
              event_type="insider_trade", **kw):
        n["i"] += 1
        return Alert(alert_id=f"a{n['i']}", source=source, ticker=ticker, company=company,
                     event_type=event_type, headline=headline,
                     published_at=T0 + timedelta(minutes=minutes), **kw)

    return _make
