"""FastAPI service: POST /v1/dedup, GET /v1/demo, GET /health, GET /metrics."""
from __future__ import annotations

import logging
import threading
import time
from collections import Counter
from datetime import timezone

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from . import __version__
from .dedup import DedupConfig, dedupe
from .demo import baseline_exact_headline
from .evaluate import evaluate
from .models import Alert, Event
from .synth import generate

log = logging.getLogger("prism_dedup")
MAX_ALERTS = 5000

app = FastAPI(title="PRISM alert dedup", version=__version__)


class DedupRequest(BaseModel):
    alerts: list[Alert] = Field(min_length=1, max_length=MAX_ALERTS)
    threshold: float = Field(default=0.34, ge=0.1, le=0.9, description="headline similarity needed to merge")


class DedupResponse(BaseModel):
    events: list[Event]
    stats: dict[str, int]


# ---- minimal Prometheus-style metrics (in-process; use prometheus_client in production)
_lock = threading.Lock()
_requests: Counter[tuple[str, int]] = Counter()
_totals: Counter[str] = Counter()
_latency_sum: Counter[str] = Counter()
_latency_count: Counter[str] = Counter()


@app.middleware("http")
async def record(request: Request, call_next):
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        path = request.scope.get("route").path if request.scope.get("route") else "unmatched"
        elapsed = time.perf_counter() - start
        with _lock:
            _requests[(path, status)] += 1
            _latency_sum[path] += elapsed
            _latency_count[path] += 1
        log.info("%s %s -> %s in %.1f ms", request.method, path, status, elapsed * 1000)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.post("/v1/dedup", response_model=DedupResponse)
def dedup(req: DedupRequest) -> DedupResponse:
    ids = [a.alert_id for a in req.alerts]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="alert_id values must be unique")
    # Mixed naive/aware timestamps cannot be compared; treat naive ones as UTC.
    alerts = [
        a.model_copy(update={"published_at": a.published_at.replace(tzinfo=timezone.utc)})
        if a.published_at.tzinfo is None else a
        for a in req.alerts
    ]
    result = dedupe(alerts, DedupConfig(threshold=req.threshold))
    with _lock:
        _totals["alerts_in"] += result.stats["alerts_in"]
        _totals["events_out"] += result.stats["events_out"]
    return DedupResponse(events=result.events, stats=result.stats)


@app.get("/v1/demo")
def demo(seed: int = Query(7, ge=0, le=10_000)) -> dict:
    """Run the service on synthetic alerts and score it against the known truth."""
    alerts, truth = generate(seed)
    result = dedupe(alerts)
    return {
        "seed": seed,
        "alerts_in": len(alerts),
        "events_out": len(result.events),
        "service": evaluate(result.assignment, truth),
        "baseline_exact_headline": evaluate(baseline_exact_headline(alerts), truth),
        "top_events": [e.model_dump(mode="json") for e in result.events[:5]],
    }


@app.get("/metrics")
def metrics() -> PlainTextResponse:
    lines = ["# TYPE prism_dedup_requests_total counter"]
    with _lock:
        for (path, status), n in sorted(_requests.items()):
            lines.append(f'prism_dedup_requests_total{{path="{path}",status="{status}"}} {n}')
        lines.append("# TYPE prism_dedup_alerts_in_total counter")
        lines.append(f"prism_dedup_alerts_in_total {_totals['alerts_in']}")
        lines.append("# TYPE prism_dedup_events_out_total counter")
        lines.append(f"prism_dedup_events_out_total {_totals['events_out']}")
        lines.append("# TYPE prism_dedup_request_seconds summary")
        for path in sorted(_latency_count):
            lines.append(f'prism_dedup_request_seconds_sum{{path="{path}"}} {_latency_sum[path]:.6f}')
            lines.append(f'prism_dedup_request_seconds_count{{path="{path}"}} {_latency_count[path]}')
    return PlainTextResponse("\n".join(lines) + "\n")
