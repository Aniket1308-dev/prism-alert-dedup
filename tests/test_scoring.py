from prism_dedup.scoring import score_event


def test_more_sources_score_higher(make):
    one = [make("x", event_type="earnings")]
    three = [make("x", source=s, event_type="earnings") for s in ("a", "b", "c")]
    assert score_event("earnings", three)[0] > score_event("earnings", one)[0]


def test_source_bonus_is_capped(make):
    many = [make("x", source=f"s{i}", event_type="earnings") for i in range(9)]
    score, _, reasons = score_event("earnings", many)
    assert score == 40 + 30 and any("+30" in r for r in reasons)


def test_deal_size_adds_points_and_reason(make):
    big = [make("x", amount_cr=150)]
    score, _, reasons = score_event("insider_trade", big)
    assert score == 20 + 25 and any("deal size" in r for r in reasons)


def test_score_is_bounded_and_levels_are_ordered(make):
    alerts = [make("x", source=f"s{i}", amount_cr=500, event_type="earnings") for i in range(6)]
    score, level, _ = score_event("earnings", alerts)
    assert 0 <= score <= 100 and level == "critical"
    assert score_event("insider_trade", [make("x")])[1] == "low"


def test_unknown_type_gets_a_default_and_a_reason(make):
    score, _, reasons = score_event("something_new", [make("x")])
    assert score == 10 and reasons
