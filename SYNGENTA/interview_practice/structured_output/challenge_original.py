"""EXERCISE 4 — Structured extraction and schema validation (60–75 minutes).

An LLM extracts invoice fields. It sometimes returns a JSON markdown fence,
duplicate keys, invented currencies, invalid dates, and misleading confidence.
Model output is untrusted. Validation checks structure, not factual grounding.

Preserve parse_extraction(raw, expected_invoice_id) -> dict. Accept either one
JSON object or exactly one ```json fence around it. Require exactly these keys:
invoice_id, amount, currency, date, confidence. IDs must match the application's
expected ID. Amount must be a nonnegative decimal STRING with exactly two
fraction digits and at most 12 integer digits (no exponents); return Decimal.
Currencies: GBP, EUR, USD. Dates: real YYYY-MM-DD dates, returned as date objects.
Confidence: a finite number in [0, 1], excluding bool. Reject duplicate keys,
extra fields, nonstandard JSON constants, trailing prose, and outputs >4096 chars.
Add both test styles. Discuss constrained decoding versus validation, grounded
extraction, safe retries, and confidence calibration. Never execute model text.
"""

import json


def parse_extraction(raw: str, expected_invoice_id: str) -> dict:
    data = json.loads(raw.strip().strip("`json\n"))
    return {
        "invoice_id": data.get("invoice_id", expected_invoice_id),
        "amount": float(data["amount"]),
        "currency": data.get("currency", "USD"),
        "date": data["date"],
        "confidence": float(data.get("confidence", 1.0)),
    }


def demonstrate():
    raw = '{"invoice_id":"OTHER","amount":"0.10","currency":"FAKE","date":"2026-02-30","confidence":true}'
    print("Invalid model output accepted:", parse_extraction(raw, "INV-1"))
    duplicate = (
        '{"amount":"1.00","amount":"999.00","date":"2026-01-01","confidence":NaN}'
    )
    print(
        "Duplicate amount and nonfinite confidence accepted:",
        parse_extraction(duplicate, "INV-1"),
    )


if __name__ == "__main__":
    demonstrate()
