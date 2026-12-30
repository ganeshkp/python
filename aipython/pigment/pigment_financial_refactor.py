"""Challenge 2: refactor financial aggregation into an authorised pure calculation.

Python 3.11+, standard library only. Run: python pigment_financial_refactor.py
Use Decimal, reject duplicate grains, filter permissions before aggregation,
and compute actual minus forecast and percentage using aggregate denominators.
All rows represent one period, scenario, currency and immutable snapshot.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN
import unittest

D = Decimal

@dataclass(frozen=True)
class Row:
    tenant: str
    region: str
    product: str
    forecast: Decimal
    actual: Decimal

@dataclass(frozen=True)
class Scope:
    tenant: str
    regions: frozenset[str]

@dataclass(frozen=True)
class Variance:
    forecast: Decimal
    actual: Decimal

    @property
    def delta(self):
        return self.actual - self.forecast

    @property
    def percent(self):
        if self.forecast <= 0:
            return None  # agreed convention; negative baselines need explicit semantics
        return (100 * self.delta / self.forecast).quantize(D(".01"),
                                                        rounding=ROUND_HALF_EVEN)

def analyse(rows: list[Row], scope: Scope) -> tuple[Variance, dict[str, Variance]]:
    buckets: dict[str, Variance] = {}
    seen = set()
    for row in rows:
        if row.tenant != scope.tenant or row.region not in scope.regions:
            continue
        if not all(x.is_finite() for x in (row.forecast, row.actual)):
            raise ValueError("non-finite amount")
        grain = (row.region, row.product)
        if grain in seen:
            raise ValueError("duplicate grain")
        seen.add(grain)
        previous = buckets.get(row.region, Variance(D(0), D(0)))
        buckets[row.region] = Variance(previous.forecast + row.forecast,
                                       previous.actual + row.actual)
    if not buckets:
        raise ValueError("no authorised data")
    total = Variance(sum((v.forecast for v in buckets.values()), D(0)),
                     sum((v.actual for v in buckets.values()), D(0)))
    return total, buckets

def sample():
    return [Row("t1", "UK", "A", D("400"), D("320")),
            Row("t1", "EU", "A", D("350"), D("280")),
            Row("t1", "US", "B", D("250"), D("250")),
            Row("t2", "UK", "A", D("999"), D("1"))]

class Tests(unittest.TestCase):
    def test_totals(self):
        total, groups = analyse(sample(), Scope("t1", frozenset({"UK", "EU", "US"})))
        self.assertEqual(total.delta, D("-150"))
        self.assertEqual(total.percent, D("-15.00"))
        self.assertEqual(groups["UK"].delta, D("-80"))
    def test_scope(self):
        total, _ = analyse(sample(), Scope("t1", frozenset({"UK"})))
        self.assertEqual(total.forecast, D(400))
    def test_no_data(self):
        with self.assertRaises(ValueError):
            analyse(sample(), Scope("t1", frozenset()))
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            analyse(sample() + sample()[:1], Scope("t1", frozenset({"UK"})))
    def test_zero(self):
        self.assertIsNone(Variance(D(0), D(1)).percent)

if __name__ == "__main__":
    unittest.main()
