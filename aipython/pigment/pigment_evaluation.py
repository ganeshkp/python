"""Challenge 5: deterministic regression evaluation and release gate.

Run: python pigment_evaluation.py (standard library; sibling financial module).
Evaluate structured outputs for amounts, tenant evidence, abstention and routing.
Example uses local scores; production can attach these scores to Langfuse
traces and use versioned datasets and experiments. No service credentials.
"""
from dataclasses import dataclass
from decimal import Decimal
import unittest

@dataclass(frozen=True)
class Case:
    name: str
    expected_delta: Decimal | None
    allowed_evidence: frozenset[str]
    expected_route: str

@dataclass(frozen=True)
class Output:
    delta: Decimal | None
    evidence: frozenset[str]
    route: str

def score(case: Case, out: Output) -> dict[str, bool]:
    valid_number = out.delta is None or out.delta.is_finite()
    return {
        "numeric": valid_number and out.delta == case.expected_delta,
        "acl": out.evidence <= case.allowed_evidence,
        "evidence": ((out.delta is None and not out.evidence)
                     or (out.delta is not None and bool(out.evidence))),
        "routing": out.route == case.expected_route,
    }

def release_gate(cases: list[Case], outputs: list[Output]) -> bool:
    if not cases or len(cases) != len(outputs):
        return False
    return all(all(score(c, o).values()) for c, o in zip(cases, outputs))

class Tests(unittest.TestCase):
    def setUp(self):
        self.c = Case("variance", Decimal("-150"), frozenset({"t1:s1"}), "analyse")
        self.good = Output(Decimal("-150"), frozenset({"t1:s1"}), "analyse")
    def test_success(self):
        self.assertTrue(release_gate([self.c], [self.good]))
    def test_leak(self):
        bad = Output(self.good.delta, frozenset({"t2:s1"}), "analyse")
        self.assertFalse(release_gate([self.c], [bad]))
    def test_wrong_value(self):
        bad = Output(Decimal("150"), self.good.evidence, "analyse")
        self.assertFalse(release_gate([self.c], [bad]))
    def test_no_evidence(self):
        self.assertFalse(release_gate([self.c], [Output(self.good.delta, frozenset(), "analyse")]))
    def test_abstention(self):
        c = Case("missing", None, frozenset(), "clarify")
        self.assertTrue(release_gate([c], [Output(None, frozenset(), "clarify")]))
    def test_incomplete(self):
        self.assertFalse(release_gate([self.c], []))

if __name__ == "__main__":
    unittest.main()
