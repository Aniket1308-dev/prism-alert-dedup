from __future__ import annotations

from collections import defaultdict


def evaluate(pred: dict[str, str], truth: dict[str, str], only: set[str] | None = None) -> dict:
    """Pairwise precision/recall over alert pairs + event-level error counts."""
    ids = sorted(a for a in truth if only is None or a in only)
    tp = fp = fn = 0
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            same_pred = pred[ids[i]] == pred[ids[j]]
            same_true = truth[ids[i]] == truth[ids[j]]
            tp += same_pred and same_true
            fp += same_pred and not same_true
            fn += (not same_pred) and same_true
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    by_pred, by_true = defaultdict(set), defaultdict(set)
    for a in ids:
        by_pred[pred[a]].add(truth[a])
        by_true[truth[a]].add(pred[a])
    return {
        "alerts": len(ids),
        "true_events": len(set(truth.values())),
        "predicted_events": len(set(pred.values())),
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "false_merged_events": sum(len(v) > 1 for v in by_pred.values()),
        "split_events": sum(len(v) > 1 for v in by_true.values()),
    }
