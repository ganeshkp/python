import unittest

from SYNGENTA.interview_practice.ml_evaluation.challenge_answer import (
    binary_metrics,
    evaluate,
)


def splits():
    return (
        [{"id": "t0", "x": -1.0, "y": 0}, {"id": "t1", "x": 1.0, "y": 1}],
        [{"id": "v0", "x": 0.5, "y": 0}, {"id": "v1", "x": 2.0, "y": 1}],
        [{"id": "s0", "x": 0.0, "y": 0}],
    )


class EvaluationTests(unittest.TestCase):
    def test_metrics(self):
        """Distinguish precision from recall using an asymmetric confusion matrix."""
        metrics = binary_metrics([1, 0, 0], [1, 1, 1])
        self.assertAlmostEqual(metrics["precision"], 1 / 3)
        self.assertEqual(metrics["recall"], 1.0)
        self.assertAlmostEqual(metrics["f1"], 0.5)
        self.assertAlmostEqual(metrics["accuracy"], 1 / 3)

    def test_invalid_metric_inputs(self):
        """Reject unequal lengths and nonbinary labels rather than truncating pairs."""
        for labels, predictions in (([1, 0], [1]), ([2], [1]), ([True], [1])):
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                binary_metrics(labels, predictions)
        self.assertEqual(
            binary_metrics([], []),
            dict.fromkeys(("accuracy", "precision", "recall", "f1"), 0.0),
        )

    def test_test_split_cannot_change_fit(self):
        """Changing held-out features or labels cannot change fit or threshold."""
        train, validation, test = splits()
        baseline = evaluate(train, validation, test)
        for changed in (
            [{"id": "s0", "x": 1e6, "y": 1}],
            [{"id": "s0", "x": 0.0, "y": 1}],
        ):
            with self.subTest(changed=changed):
                result = evaluate(train, validation, changed)
                for field in ("mean", "scale", "threshold"):
                    self.assertEqual(result[field], baseline[field])
        self.assertEqual(baseline["mean"], 0.0)
        self.assertEqual(baseline["scale"], 1.0)
        self.assertEqual(baseline["threshold"], 0.75)

    def test_validation_controls_threshold(self):
        """Use validation labels for selection and choose the first threshold on ties."""
        train, validation, test = splits()
        validation[0]["y"], validation[1]["y"] = 1, 0
        self.assertEqual(evaluate(train, validation, test)["threshold"], 0.25)

    def test_duplicate_ids_and_invalid_rows(self):
        """Reject split leakage, empty splits, and malformed feature/label values."""
        for bad in (
            {"id": "t0", "x": 0.0, "y": 0},
            {"id": "s0", "x": float("nan"), "y": 0},
            {"id": "s0", "x": 0.0, "y": True},
        ):
            train, validation, _ = splits()
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate(train, validation, [bad])
        train, validation, test = splits()
        with self.assertRaises(ValueError):
            evaluate(train + [train[0]], validation, test)
        with self.assertRaises(ValueError):
            evaluate([], validation, test)

    def test_constant_train_and_extreme_test(self):
        """Constant training features and extreme held-out scores remain finite."""
        train, validation, test = splits()
        for row in train:
            row["x"] = 0.0
        test[0]["x"] = -1e6
        result = evaluate(train, validation, test)
        self.assertEqual(result["scale"], 1.0)
        self.assertEqual(result["metrics"]["accuracy"], 1.0)


if __name__ == "__main__":
    unittest.main()
