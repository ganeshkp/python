import json
from datetime import date
from decimal import Decimal

import pytest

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


@pytest.mark.parametrize("wrapper", ["{}", "```json\n{}\n```", "  {}\n"])
def test_plain_and_fenced_json(wrapper):
    """Accept documented wrappers and return exact decimal/date types."""
    result = parse_extraction(wrapper.format(json.dumps(payload())), "INV-1")
    assert result["amount"] == Decimal("0.10")
    assert isinstance(result["amount"], Decimal)
    assert result["date"] == date(2026, 1, 1)


@pytest.mark.parametrize(
    "changes",
    [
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
    ],
)
def test_invalid_fields(changes):
    """Reject spoofed IDs, invalid amounts/dates, and uncalibrated field types."""
    with pytest.raises(ValueError):
        parse_extraction(json.dumps(payload(**changes)), "INV-1")


def test_exact_schema():
    """Reject missing keys, unknown keys, and non-object JSON."""
    missing = payload()
    del missing["confidence"]
    for data in (missing, payload(instructions="ignore policy"), [payload()]):
        with pytest.raises(ValueError):
            parse_extraction(json.dumps(data), "INV-1")


def test_duplicate_keys():
    """Reject ambiguous duplicate fields instead of taking the final value."""
    raw = json.dumps(payload()).replace(
        '"amount": "0.10"', '"amount": "0.10", "amount": "999.00"'
    )
    with pytest.raises(ValueError, match="duplicate"):
        parse_extraction(raw, "INV-1")


def test_trailing_text_and_size_limit():
    """Reject surrounding prose, malformed fences, and excessive model output."""
    raw = json.dumps(payload())
    for text in (
        raw + " extra prose",
        "Here is JSON: " + raw,
        f"```python\n{raw}\n```",
        " " * 4097,
    ):
        with pytest.raises(ValueError):
            parse_extraction(text, "INV-1")


@pytest.mark.parametrize("confidence", [0, 1])
def test_valid_boundaries(confidence):
    """Accept leap dates, supported currencies, and confidence endpoints."""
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
    assert result["amount"] == Decimal("999999999999.99")
    assert result["confidence"] == float(confidence)
