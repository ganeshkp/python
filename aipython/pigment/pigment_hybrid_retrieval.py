"""Challenge 3: permission-aware reciprocal rank fusion (RRF).

Python 3.11+, standard library only. Run: python pigment_hybrid_retrieval.py
The input lists must already be scoped by the server-side search backend.
Final ACL recheck is defence in depth. Deduplicate each list, combine ranks,
and resolve ties consistently. Never cache by query alone.
"""
from dataclasses import dataclass
import unittest

@dataclass(frozen=True)
class Hit:
    doc_id: str
    tenant: str
    roles: frozenset[str]

def fuse(lists: list[list[Hit]], *, tenant: str, roles: frozenset[str],
         k: int = 60, limit: int = 5) -> list[tuple[str, float]]:
    if k < 1 or limit < 0:
        raise ValueError("bad limits")
    scores: dict[str, float] = {}
    for hits in lists:
        seen = set()
        rank = 0
        for hit in hits:
            if hit.tenant != tenant or not (roles & hit.roles):
                continue
            if hit.doc_id in seen:
                continue
            seen.add(hit.doc_id)
            rank += 1
            scores[hit.doc_id] = scores.get(hit.doc_id, 0) + 1 / (k + rank)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:limit]

class Tests(unittest.TestCase):
    def test_fusion_and_acl(self):
        a = Hit("a", "t1", frozenset({"finance"}))
        b = Hit("b", "t1", frozenset({"finance"}))
        secret = Hit("secret", "t1", frozenset({"admin"}))
        foreign = Hit("foreign", "t2", frozenset({"finance"}))
        ranked = fuse([[secret, a, a, b], [foreign, b]], tenant="t1",
                      roles=frozenset({"finance"}))
        self.assertEqual([x[0] for x in ranked], ["b", "a"])
        self.assertAlmostEqual(ranked[1][1], 1/61)
    def test_tie(self):
        a, b = [Hit(i, "t", frozenset({"r"})) for i in ("a", "b")]
        self.assertEqual(fuse([[b], [a]], tenant="t", roles=frozenset({"r"}))[0][0], "a")
    def test_empty(self):
        self.assertEqual(fuse([], tenant="t", roles=frozenset()), [])

if __name__ == "__main__":
    unittest.main()
