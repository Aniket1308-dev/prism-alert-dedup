import random

from prism_dedup.dedup import DedupConfig, dedupe


def groups(result):
    return {frozenset(e.alert_ids) for e in result.events}


def test_exact_source_event_id_merges(make):
    a = make("ABC Corp files results", source="filing", event_type="earnings", source_event_id="NSE-1")
    b = make("Totally different wording", minutes=500, source="filing", event_type="earnings", source_event_id="NSE-1")
    assert len(dedupe([a, b]).events) == 1


def test_same_series_and_period_merge_across_channels_and_tickers(make):
    a = make("UPI Volume Growth Watch triggered: 23.0% YoY (October)", source="monitor", ticker="PAYTM",
             event_type="macro_series", series_id="upi_volume", period="2026-10")
    b = make("October UPI hits 25,467 mn", minutes=90, source="whatsapp", ticker="HDFCBANK",
             event_type="macro_series", series_id="upi_volume", period="2026-10")
    res = dedupe([a, b])
    assert len(res.events) == 1 and res.stats["series_merges"] == 1


def test_same_series_different_period_stays_separate(make):
    a = make("September UPI hits 23,014 mn", ticker="X", event_type="macro_series", series_id="upi_volume", period="2026-09")
    b = make("October UPI hits 25,467 mn", ticker="X", event_type="macro_series", series_id="upi_volume", period="2026-10")
    assert len(dedupe([a, b]).events) == 2


def test_paraphrase_merges(make):
    a = make("ABC Corp sets up vehicle scrapping facility at Pune", event_type="facility")
    b = make("ABC Corp announces Pune scrapping plant", minutes=90, event_type="facility", source="newswire_b")
    assert len(dedupe([a, b]).events) == 1


def test_different_insiders_same_day_stay_separate(make):
    a = make("ABC Corp promoter Ramesh Iyer sells 1.2 lakh shares", actor="Ramesh Iyer", amount_cr=10)
    b = make("ABC Corp promoter Sunita Rao sells 1.2 lakh shares", minutes=30, actor="Sunita Rao", amount_cr=10)
    res = dedupe([a, b])
    assert len(res.events) == 2 and res.stats["blocked_by_actor"] == 1


def test_same_actor_different_amount_stay_separate(make):
    a = make("ABC Corp promoter Ramesh Iyer sells shares", actor="Ramesh Iyer", amount_cr=10)
    b = make("ABC Corp promoter Ramesh Iyer sells shares", minutes=30, actor="Ramesh Iyer", amount_cr=50)
    assert len(dedupe([a, b]).events) == 2


def test_different_event_types_never_fuzzy_merge(make):
    a = make("ABC Corp board approves Rs 5 per share dividend", event_type="dividend")
    b = make("ABC Corp board approves Rs 5 per share dividend", event_type="earnings")
    assert len(dedupe([a, b]).events) == 2


def test_outside_time_window_stays_separate(make):
    a = make("ABC Corp declares dividend of Rs 5 per share", event_type="dividend")
    b = make("ABC Corp declares dividend of Rs 5 per share", minutes=30 * 60, event_type="dividend")
    assert len(dedupe([a, b]).events) == 2
    assert len(dedupe([a, b], DedupConfig(default_window_hours=48)).events) == 1


def test_headline_number_conflict_blocks_merge(make):
    a = make("ABC Corp declares dividend of Rs 2 per share", event_type="dividend")
    b = make("ABC Corp declares dividend of Rs 16 per share", minutes=30, event_type="dividend", source="x")
    res = dedupe([a, b])
    assert len(res.events) == 2 and res.stats["blocked_by_headline_number"] == 1


def test_entity_guard_blocks_different_places_and_ratings(make):
    a = make("ABC Corp sets up vehicle scrapping facility at Jamshedpur", event_type="facility")
    b = make("ABC Corp sets up vehicle scrapping facility at Pune", minutes=30, event_type="facility", source="x")
    assert len(dedupe([a, b]).events) == 2
    assert len(dedupe([a, b], DedupConfig(entity_guard=False)).events) == 1


def test_chain_cannot_glue_conflicting_events(make):
    # A~B and B~C by text, but A and C name different insiders.
    a = make("Insider sale of shares at ABC Corp", actor="Ramesh Iyer")
    b = make("Insider sale of shares at ABC Corp", minutes=10, source="x")
    c = make("Insider sale of shares at ABC Corp", minutes=20, source="y", actor="Sunita Rao")
    res = dedupe([a, b, c])
    assert len(res.events) == 2
    assert any({a.alert_id, b.alert_id} == set(g) for g in groups(res))


def test_ambiguous_alert_is_not_guessed(make):
    a = make("Insider sale of shares at ABC Corp", actor="Ramesh Iyer")
    b = make("Insider sale of shares at ABC Corp", minutes=10, actor="Sunita Rao", source="x")
    c = make("Insider sale of shares at ABC Corp", minutes=20, source="y")  # could be either
    res = dedupe([a, b, c])
    assert len(res.events) == 3 and res.stats["blocked_ambiguous"] == 1


def test_vague_headline_is_left_alone(make):
    a = make("ABC Corp promoter Ramesh Iyer sells 1.2 lakh shares", actor="Ramesh Iyer")
    b = make("Director dumps stake, filing shows", minutes=30, source="x", actor="Ramesh Iyer")
    assert len(dedupe([a, b]).events) == 2  # precision first: documented recall limit


def test_result_is_independent_of_input_order(make):
    from prism_dedup.synth import generate

    alerts, _ = generate(4)
    base = groups(dedupe(alerts))
    shuffled = alerts[:]
    random.Random(1).shuffle(shuffled)
    assert groups(dedupe(shuffled)) == base


def test_every_alert_lands_in_exactly_one_event():
    from prism_dedup.synth import generate

    alerts, _ = generate(5)
    res = dedupe(alerts)
    ids = [i for e in res.events for i in e.alert_ids]
    assert sorted(ids) == sorted(a.alert_id for a in alerts)


def test_unrelated_headlines_in_same_bucket_stay_separate(make):
    a = make("ABC Corp sets up vehicle scrapping facility at Pune", event_type="facility")
    b = make("ABC Corp wins government contract for rail wagons", minutes=60, event_type="facility", source="x")
    assert len(dedupe([a, b]).events) == 2
