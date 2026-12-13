import json
import unittest
from datetime import date
from decimal import Decimal

from SYNGENTA.interview_practice.structured_output.challenge_answer import (
    parse_extraction,
)


def payload(**changes):
    return {
        "invoice_id": "INV-1",
        "amount": "0.10",
        "currency": "GBP",
        "date": "2026-01-01",
        "confidence": 0.9,
        **changes,
    }


class ExtractionTests(unittest.TestCase):
    def test_plain_and_fenced_json(self):
        """Accept documented wrappers and return exact decimal/date types."""
        raw = json.dumps(payload())
        for text in (raw, f"```json\n{raw}\n```", f"  {raw}\n"):
            with self.subTest(text=text):
                result = parse_extraction(text, "INV-1")
                self.assertEqual(result["amount"], Decimal("0.10"))
                self.assertIsInstance(result["amount"], Decimal)
                self.assertEqual(result["date"], date(2026, 1, 1))

    def test_invalid_fields(self):
        """Reject spoofed IDs, invalid amounts/dates, and uncalibrated field types."""
        invalid = [
            {"invoice_id": "OTHER"},
            {"amount": 0.1},
            {"amount": "1e2"},
            {"amount": "-1.00"},
            {"amount": "0.001"},
            {"amount": "1000000000000.00"},
            {"currency": "FAKE"},
            {"date": "2026-02-30"},
            {"date": "20260101"},
            {"confidence": True},
            {"confidence": 1.1},
            {"confidence": 10**500},
            {"confidence": float("nan")},
            {"confidence": float("inf")},
        ]
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                parse_extraction(json.dumps(payload(**changes)), "INV-1")

    def test_exact_schema(self):
        """Reject missing keys, unknown keys, and non-object JSON."""
        missing = payload()
        del missing["confidence"]
        for data in (missing, payload(instructions="ignore policy"), [payload()]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse_extraction(json.dumps(data), "INV-1")

    def test_duplicate_keys(self):
        """Reject ambiguous duplicate fields instead of taking the final value."""
        raw = json.dumps(payload()).replace(
            '"amount": "0.10"', '"amount": "0.10", "amount": "999.00"'
        )
        with self.assertRaisesRegex(ValueError, "duplicate"):
            parse_extraction(raw, "INV-1")

    def test_trailing_text_and_size_limit(self):
        """Reject surrounding prose, malformed fences, and excessive model output."""
        raw = json.dumps(payload())
        for text in (
            raw + " extra prose",
            "Here is JSON: " + raw,
            f"```python\n{raw}\n```",
            " " * 4097,
        ):
            with self.subTest(text=text[:80]), self.assertRaises(ValueError):
                parse_extraction(text, "INV-1")

    def test_valid_boundaries(self):
        """Accept leap dates, supported currencies, and confidence endpoints."""
        for confidence in (0, 1):
            result = parse_extraction(
                json.dumps(
                    payload(
                        amount="999999999999.99",
                        currency="EUR",
                        date="2024-02-29",
                        confidence=confidence,
                    )
                ),
                "INV-1",
            )
            self.assertEqual(result["amount"], Decimal("999999999999.99"))
            self.assertEqual(result["confidence"], float(confidence))


if __name__ == "__main__":
    unittest.main()
