"""Reference solution: strict parsing before accepting extracted fields.

Valid JSON is not sufficient: validate exact schema, types, ranges, provenance
ID, and domain constraints. This does not prove the extracted facts are true.
"""

import json
import math
import re
from datetime import date
from decimal import Decimal


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"nonstandard JSON constant: {value}")


def parse_extraction(raw: str, expected_invoice_id: str) -> dict:
    """Return validated typed fields or raise ValueError; never repair guessed data."""
    if not isinstance(raw, str) or len(raw) > 4096:
        raise ValueError("output must be text of at most 4096 characters")
    if not isinstance(expected_invoice_id, str) or not expected_invoice_id:
        raise ValueError("expected invoice ID is required")
    text = raw.strip()
    if text.startswith("```"):
        match = re.fullmatch(r"```json\s*\n(.*?)\n```", text, re.DOTALL)
        if match is None:
            raise ValueError("invalid JSON fence")
        text = match.group(1)
    try:
        data = json.loads(
            text, object_pairs_hook=_unique_object, parse_constant=_reject_constant
        )
    except RecursionError as exc:
        raise ValueError("JSON nesting is too deep") from exc
    if not isinstance(data, dict) or set(data) != {
        "invoice_id",
        "amount",
        "currency",
        "date",
        "confidence",
    }:
        raise ValueError("unexpected extraction schema")
    if data["invoice_id"] != expected_invoice_id:
        raise ValueError("invoice ID does not match source")
    amount = data["amount"]
    if (
        not isinstance(amount, str)
        or re.fullmatch(r"(?:0|[1-9][0-9]{0,11})\.[0-9]{2}", amount) is None
    ):
        raise ValueError(
            "amount must be a bounded nonnegative decimal string with two fractional digits"
        )
    if data["currency"] not in ("GBP", "EUR", "USD"):
        raise ValueError("unsupported currency")
    raw_date = data["date"]
    if (
        not isinstance(raw_date, str)
        or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_date) is None
    ):
        raise ValueError("date must use YYYY-MM-DD")
    parsed_date = date.fromisoformat(raw_date)
    confidence = data["confidence"]
    if (
        type(confidence) not in (int, float)
        or not 0 <= confidence <= 1
        or not math.isfinite(confidence)
    ):
        raise ValueError("confidence must be a finite number between zero and one")
    return {
        "invoice_id": expected_invoice_id,
        "amount": Decimal(amount),
        "currency": data["currency"],
        "date": parsed_date,
        "confidence": float(confidence),
    }


def demonstrate():
    raw = '{"invoice_id":"INV-1","amount":"0.10","currency":"GBP","date":"2026-01-01","confidence":0.9}'
    print("Validated typed result:", parse_extraction(raw, "INV-1"))
    try:
        parse_extraction(raw.replace('"INV-1"', '"OTHER"'), "INV-1")
    except ValueError:
        print("Wrong source ID rejected: True")


if __name__ == "__main__":
    demonstrate()
