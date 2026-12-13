"""EXERCISE 3 — ML evaluation, data leakage, and metrics (60–90 minutes).

An offline binary classifier uses a single numeric feature. Row is a record with
keys id (sample ID), x (finite numeric feature), y (integer label 0 or 1).
The model is a toy logistic score on standardized x; no training library needed.

Reported problems: adding test rows changes preprocessing; changing test labels
changes the selected decision threshold; duplicate samples cross dataset splits;
precision and recall look suspicious; unequal input lengths are ignored.

Preserve evaluate(train, validation, test) and binary_metrics(labels, predictions).
Fit mean and population standard deviation on train only. Select a threshold
from (0.25, 0.5, 0.75) using validation F1; break ties by choosing the smallest.
Report test metrics only after selection. Require nonempty disjoint splits,
finite features, unique IDs, and binary labels. Define undefined ratios as 0.
Tests must prove held-out changes cannot influence fitted preprocessing or
threshold selection. Discuss entity/time leakage and imbalanced evaluation.
"""

import math
from statistics import fmean, pstdev


def binary_metrics(labels, predictions):
    pairs = list(zip(labels, predictions))
    tp = sum(y == p == 1 for y, p in pairs)
    fp = sum(y == 0 and p == 1 for y, p in pairs)
    fn = sum(y == 1 and p == 0 for y, p in pairs)
    precision = tp / (tp + fn) if tp + fn else 0.0
    recall = tp / (tp + fp) if tp + fp else 0.0
    return {
        "accuracy": sum(y == p for y, p in pairs) / len(labels),
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0,
    }


def evaluate(train, validation, test):
    values = [row["x"] for row in train + validation + test]
    mean, scale = fmean(values), pstdev(values) or 1.0

    def scores(rows):
        return [1 / (1 + math.exp(-(row["x"] - mean) / scale)) for row in rows]

    labels = [row["y"] for row in test]
    probabilities = scores(test)
    threshold = max(
        (0.25, 0.5, 0.75),
        key=lambda t: binary_metrics(labels, [int(p >= t) for p in probabilities])[
            "f1"
        ],
    )
    return {
        "mean": mean,
        "scale": scale,
        "threshold": threshold,
        "metrics": binary_metrics(labels, [int(p >= threshold) for p in probabilities]),
    }


def demonstrate():
    train = [{"id": "t0", "x": -1.0, "y": 0}, {"id": "t1", "x": 1.0, "y": 1}]
    validation = [{"id": "v0", "x": -2.0, "y": 0}, {"id": "v1", "x": 2.0, "y": 1}]
    test = [{"id": "s0", "x": 0.0, "y": 0}]
    baseline = evaluate(train, validation, test)
    changed = evaluate(train, validation, [{"id": "s0", "x": 100.0, "y": 1}])
    print("Held-out data changed fitted mean:", baseline["mean"] != changed["mean"])
    print("Precision/recall on TP=1, FP=2, FN=0:", binary_metrics([1, 0, 0], [1, 1, 1]))
    print("Mismatched lengths silently accepted:", binary_metrics([1, 0], [1]))


if __name__ == "__main__":
    demonstrate()
