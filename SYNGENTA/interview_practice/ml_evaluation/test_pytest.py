import pytest

from SYNGENTA.interview_practice.ml_evaluation.challenge_answer import (
    binary_metrics,
    evaluate,
)


@pytest.fixture
def splits():
    return (
        [{"id": "t0", "x": -1.0, "y": 0}, {"id": "t1", "x": 1.0, "y": 1}],
        [{"id": "v0", "x": 0.5, "y": 0}, {"id": "v1", "x": 2.0, "y": 1}],
        [{"id": "s0", "x": 0.0, "y": 0}],
    )


def test_metrics():
    """Distinguish precision from recall using an asymmetric confusion matrix."""
    assert binary_metrics([1, 0, 0], [1, 1, 1]) == pytest.approx(
        {"precision": 1 / 3, "recall": 1.0, "f1": 0.5, "accuracy": 1 / 3}
    )


@pytest.mark.parametrize(
    "labels,predictions", [([1, 0], [1]), ([2], [1]), ([True], [1])]
)
def test_invalid_metric_inputs(labels, predictions):
    """Reject unequal lengths and nonbinary labels rather than truncating pairs."""
    with pytest.raises(ValueError):
        binary_metrics(labels, predictions)


def test_empty_metrics():
    """Define empty-input and undefined metric ratios as zero."""
    assert binary_metrics([], []) == dict.fromkeys(
        ("accuracy", "precision", "recall", "f1"), 0.0
    )


@pytest.mark.parametrize(
    "changed", [[{"id": "s0", "x": 1e6, "y": 1}], [{"id": "s0", "x": 0.0, "y": 1}]]
)
def test_test_split_cannot_change_fit(splits, changed):
    """Changing held-out features or labels cannot change fit or threshold."""
    train, validation, test = splits
    baseline = evaluate(train, validation, test)
    result = evaluate(train, validation, changed)
    for field in ("mean", "scale", "threshold"):
        assert result[field] == baseline[field]
    assert (baseline["mean"], baseline["scale"], baseline["threshold"]) == (
        0.0,
        1.0,
        0.75,
    )


def test_validation_controls_threshold(splits):
    """Use validation labels for selection and choose the first threshold on ties."""
    train, validation, test = splits
    validation[0]["y"], validation[1]["y"] = 1, 0
    assert evaluate(train, validation, test)["threshold"] == 0.25


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "t0", "x": 0.0, "y": 0},
        {"id": "s0", "x": float("nan"), "y": 0},
        {"id": "s0", "x": 0.0, "y": True},
    ],
)
def test_invalid_rows(splits, bad):
    """Reject IDs shared across splits and malformed feature/label values."""
    train, validation, _ = splits
    with pytest.raises(ValueError):
        evaluate(train, validation, [bad])


def test_duplicate_and_empty_splits(splits):
    """Reject duplicate IDs within training and empty dataset splits."""
    train, validation, test = splits
    with pytest.raises(ValueError):
        evaluate(train + [train[0]], validation, test)
    with pytest.raises(ValueError):
        evaluate([], validation, test)


def test_constant_train_and_extreme_test(splits):
    """Constant training features and extreme held-out scores remain finite."""
    train, validation, test = splits
    for row in train:
        row["x"] = 0.0
    test[0]["x"] = -1e6
    result = evaluate(train, validation, test)
    assert result["scale"] == 1.0
    assert result["metrics"]["accuracy"] == 1.0
