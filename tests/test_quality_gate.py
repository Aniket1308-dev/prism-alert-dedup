"""Regression gate: fails CI if matching quality drops on the synthetic benchmark."""
from prism_dedup.demo import run_one


def test_no_wrong_merges_and_recall_floor():
    for seed in range(1, 6):
        r = run_one(seed)
        assert r["service"]["false_merged_events"] == 0, f"seed {seed}"
        assert r["service"]["precision"] >= 0.99, f"seed {seed}"
        assert r["service_easy_only"]["recall"] >= 0.85, f"seed {seed}"
        assert r["service"]["recall"] > 3 * r["baseline"]["recall"], f"seed {seed}"
