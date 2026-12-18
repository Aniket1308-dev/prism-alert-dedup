# PRISM alert dedup and ranking (trial project)

A small backend service that groups alerts about the same real-world event, even when they come
from different sources with different wording, and ranks each event with an importance score
whose reasons are shown.

![before and after](docs/before_after.png)

## 1. The problem

PRISM's News page already groups articles into stories ("3 articles"). The Monitors page offers
starter templates such as Promoter buying, Results day and Rating actions, and Alerts is marked
"Coming soon". Once alerts launch, one real-world event can arrive from several places (an
exchange filing, newswires, a monitor trigger, a digest) with the same severity. This prototype
is the next layer: it groups those into one event across channels, keeps different people,
amounts and ratings apart, and ranks each event with visible reasons. It uses synthetic data, so
it tests the logic only. Three of the six starter templates (insider, results and rating events)
map to event types it covers.

**Who it helps:** users who run monitors and read alert feeds, and the engineers who own the
alerting pipeline (the evaluation tells them how often it merges wrongly or misses).

## 2. Quick start

```bash
pip install -r requirements-dev.txt
pytest -q                          # 31 tests, includes a quality gate
python -m prism_dedup.demo         # evaluation over 10 seeds -> results/evaluation.json
uvicorn prism_dedup.main:app       # API on :8000, docs at /docs
docker build -t prism-alert-dedup . && docker run -p 8000:8000 prism-alert-dedup
```

```bash
curl -s localhost:8000/v1/demo?seed=7          # service vs baseline on synthetic alerts
curl -s -X POST localhost:8000/v1/dedup -H 'content-type: application/json' -d @alerts.json
```

Endpoints: `POST /v1/dedup`, `GET /v1/demo`, `GET /health`, `GET /metrics` (Prometheus text format).

## 3. Approach

1. **Exact match:** same `(source, source_event_id)`, or same `(series_id, period)` for data-series
   alerts. The second rule links a monitor, a digest and a WhatsApp alert about the same data point
   across channels and tickers.
2. **Fuzzy match:** inside the same ticker and event type and a 24 h window, alerts merge when their
   headlines are similar (word overlap after removing the company name, stop words and a small
   synonym list).
3. **Guards that block a merge** (precision first):
   different actor (two insiders), different deal size, different number in the headline
   (Rs 2 vs Rs 16 dividend), different series or period, or each side naming an entity the other
   lacks (Jamshedpur vs Pune, AA+ vs AAA).
   A merge is refused if *any* pair across the two groups conflicts, so A~B and B~C cannot chain
   together two events that really differ. An alert that matches several different events is left
   alone instead of guessed.
4. **Importance score (0-100) with reasons:** event-type base, +10 per extra independent source
   (cap +30), +12 or +25 for deal size. Levels: critical >= 70, high >= 50, notable >= 30, low below.

## 4. Results (synthetic data, 10 seeds, ~205 alerts and 89 true events each)

| | Precision | Recall | Wrong merges / run | Events found |
|---|---|---|---|---|
| Identical-headline baseline | 0.43 | 0.07 | 9.6 | 182 |
| This service | 1.00 | 0.55 | 0 | 132 |
| This service, excluding vague headlines | 1.00 | 0.95 | 0 | 132 |

- Severity mix after scoring: 66% notable, 25% high, 8% low, 1% critical (every synthetic alert starts as notable).
- Recall by type: data-series events 1.00 (thanks to `series_id`/`period`), most others about
  0.5, earnings weakest at 0.33.
- Runtime: tens of milliseconds for hundreds to ~1,300 alerts on a laptop-class machine.

## 5. Assumptions

- Alerts can provide `series_id` and `period` for data-series events, and `actor` and `amount_cr`
  for trades and deals. If PRISM's alerts do not carry these, only the fuzzy rules apply.
- All data is synthetic. The generator imitates patterns I expect once alerts launch (several
  headlines per event, re-sent filings, one severity for everything), not data from PRISM.
- The generator deliberately avoids creating two different events with identical text for the
  same company and type within a day. No matcher could separate those, and real data will
  contain some.
- About a quarter of generated headlines are deliberately vague ("Director dumps stake") and are
  expected to stay unmerged.

## 6. Limitations

- **Written and scored by the same author on synthetic data.** The numbers show the logic works;
  they do not predict accuracy on real alerts. The thresholds and synonym list were tuned
  against this generator.
- Matching is word overlap plus a hand-made lexicon. Vague or heavily reworded headlines are missed,
  and a source that names a different place for the same event will not merge (by design).
- Score weights are rough guesses, not calibrated against what users find important.
- Comparisons inside a ticker/type bucket grow with its square; a real feed needs a sorted
  time-window lookup or an index.
- Metrics are in-process counters; no authentication, rate limiting, persistence or queue.
- The Docker image builds, runs and passes its health check (tested with Docker Desktop on
  Windows). The GitHub Actions workflow has not been run until the repo's first CI run.

## 7. What I would do before production use

1. Label a few hundred real alerts, measure precision and recall, and tune thresholds on a
   separate set.
2. Replace the word-overlap matcher with embeddings or an LLM check for the ambiguous cases, and
   keep the structured guards as hard rules.
3. Run it as a streaming/queue consumer with a persistent event store, and let a late alert
   update an existing event.
4. Replace the counters with the Prometheus client, add structured logs, tracing and alerts on
   merge rate.
5. Add authentication, rate limits and request-size limits; load-test and set autoscaling.
6. Calibrate the score with user feedback (opens, dismissals) and make weights configurable.

## Layout

```
prism_dedup/   models, synth (test data), dedup, scoring, evaluate, demo, main (API)
tests/         31 tests incl. a quality gate used by CI
scripts/       make_chart.py (draws docs/before_after.png)
Dockerfile, .github/workflows/ci.yml, requirements*.txt
```
