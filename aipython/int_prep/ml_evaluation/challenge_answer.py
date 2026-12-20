"""Reference solution: train-only preprocessing and validation-only selection.

This deliberately simple classifier fixes protocol errors, not model quality.
Unique IDs cannot detect different IDs referring to the same real-world entity.
"""

import math
from statistics import fmean, pstdev


def binary_metrics(labels, predictions):
    """Compute binary metrics; undefined ratios and empty inputs return zero."""
    if len(labels) != len(predictions):
        raise ValueError("labels and predictions must have equal lengths")
    if any(
        type(value) is not int or value not in (0, 1)
        for value in [*labels, *predictions]
    ):
        raise ValueError("labels and predictions must be binary integers")
    pairs = list(zip(labels, predictions))
    tp = sum(y == p == 1 for y, p in pairs)
    fp = sum(y == 0 and p == 1 for y, p in pairs)
    fn = sum(y == 1 and p == 0 for y, p in pairs)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "accuracy": sum(y == p for y, p in pairs) / len(pairs) if pairs else 0.0,
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0,
    }


def _validate_splits(*splits):
    seen = set()
    for rows in splits:
        if not rows:
            raise ValueError("each dataset split must be nonempty")
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"id", "x", "y"}:
                raise ValueError("invalid row schema")
            if not isinstance(row["id"], str) or not row["id"] or row["id"] in seen:
                raise ValueError("sample IDs must be unique across and within splits")
            seen.add(row["id"])
            if type(row["x"]) not in (int, float) or not math.isfinite(row["x"]):
                raise ValueError("feature must be finite and numeric")
            if type(row["y"]) is not int or row["y"] not in (0, 1):
                raise ValueError("label must be a binary integer")


def evaluate(train, validation, test):
    """Fit on train, select on validation, then measure once on held-out test."""
    _validate_splits(train, validation, test)
    values = [row["x"] for row in train]
    mean, scale = fmean(values), pstdev(values) or 1.0

    def scores(rows):
        probabilities = []
        for row in rows:
            z = (row["x"] - mean) / scale
            # Stable sigmoid avoids exp(large positive number).
            if z >= 0:
                probabilities.append(1 / (1 + math.exp(-z)))
            else:
                exp_z = math.exp(z)
                probabilities.append(exp_z / (1 + exp_z))
        return probabilities

    validation_scores = scores(validation)
    validation_labels = [row["y"] for row in validation]
    # max preserves the first candidate on ties: smallest threshold wins.
    threshold = max(
        (0.25, 0.5, 0.75),
        key=lambda t: binary_metrics(
            validation_labels, [int(p >= t) for p in validation_scores]
        )["f1"],
    )
    predictions = [int(p >= threshold) for p in scores(test)]
    return {
        "mean": mean,
        "scale": scale,
        "threshold": threshold,
        "metrics": binary_metrics([row["y"] for row in test], predictions),
    }


def demonstrate():
    train = [{"id": "t0", "x": -1.0, "y": 0}, {"id": "t1", "x": 1.0, "y": 1}]
    validation = [{"id": "v0", "x": -2.0, "y": 0}, {"id": "v1", "x": 2.0, "y": 1}]
    print(
        "Train mean remains zero:",
        evaluate(train, validation, [{"id": "s0", "x": 100.0, "y": 1}])["mean"],
    )
    print("Correct precision and recall:", binary_metrics([1, 0, 0], [1, 1, 1]))


if __name__ == "__main__":
    demonstrate()
